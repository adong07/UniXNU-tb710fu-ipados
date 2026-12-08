// SPDX-License-Identifier: BSD-2-Clause-Patent
// TB710FU iPadOS 27 (24A446) M1 OS services bootstrap:
// Starts SM8650 CPU EPSS/L3 frequency scaling and exposes the COM5 `ioreg` helper.
#include <IOKit/IOLib.h>
#include <IOKit/IORegistryEntry.h>
#include <IOKit/IOService.h>
#include <libkern/c++/OSMetaClass.h>
#include <pexpert/pexpert.h>

extern "C" void tb710fu_cpufreq_start(void) __attribute__((weak_import));

/* Weak fallback when M1 builds without libTb710fuA750.a; M2 overrides strongly. */
extern "C" __attribute__((weak)) bool native_adreno_fences(uint32_t *submitted, uint32_t *retired)
{
    if (submitted) {
        *submitted = 0;
    }
    if (retired) {
        *retired = 0;
    }
    return false;
}

namespace {
uint32_t gIpadosServicesStarted = 0;
}

extern "C" void native_tb710fu_ipados_services_start(void)
{
    if (__atomic_exchange_n(&gIpadosServicesStarted, 1u, __ATOMIC_ACQ_REL)) {
        return;
    }
    if (tb710fu_cpufreq_start) {
        tb710fu_cpufreq_start();
    }
    printf("TB710FU iPadOS Services: started (cpufreq=%d)\n",
           tb710fu_cpufreq_start ? 1 : 0);
}

/* ---------------------------------------------------------------------------
 * COM5 debug shell: ioreg <text>.
 * ------------------------------------------------------------------------- */
namespace {

bool ioreg_contains(const char *text, const char *needle)
{
    if (!text || !needle || !needle[0]) {
        return false;
    }
    for (const char *start = text; *start; ++start) {
        const char *t = start;
        const char *n = needle;
        while (*t && *n && *t == *n) {
            ++t;
            ++n;
        }
        if (!*n) {
            return true;
        }
    }
    return false;
}

}

extern "C" void tb710fu_ioreg_dump(const char *filter)
{
    const unsigned limit = 64u;
    unsigned visited = 0u, shown = 0u, skipped = 0u;
    auto iterator = IORegistryIterator::iterateOver(gIOServicePlane,
                                                   kIORegistryIterateRecursively);
    if (!iterator) {
        printf("TB710FU IOREG: iterator unavailable\n");
        return;
    }
    printf("TB710FU IOREG: begin plane=IOService filter=%s\n",
           filter && filter[0] ? filter : "*");
    while (IORegistryEntry *entry = iterator->getNextObject()) {
        ++visited;
        const char *name = entry->getName();
        const OSMetaClass *meta = entry->getMetaClass();
        const char *className = meta ? meta->getClassName() : "?";
        if (filter && filter[0] && !ioreg_contains(name, filter) &&
            !ioreg_contains(className, filter)) {
            continue;
        }
        if (shown >= limit) {
            ++skipped;
            continue;
        }
        IOService *service = OSDynamicCast(IOService, entry);
        const IOOptionBits state = service ? service->getState() : 0u;
        printf("TB710FU IOREG: %s class=%s busy=%u registered=%u state=%x\n",
               name ? name : "?", className,
               service ? (unsigned)service->getBusyState() : 0u,
               (unsigned)((state & kIOServiceRegisteredState) != 0), (unsigned)state);
        ++shown;
    }
    printf("TB710FU IOREG: end visited=%u shown=%u skipped=%u\n", visited, shown, skipped);
#if !defined(IOKIT_ENABLE_SHARED_PTR)
    iterator->release();
#endif
}
