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

/* iPadOS 27 (24A446) swap request layout from scripts/legacy-display-24A446.json. */
extern "C" __attribute__((weak)) const unsigned native_legacy_request_layout[6] = {
    17u, 81u, 984u, 996u, 1008u, 2944u,
};

/* Weak M1 fallbacks for optional arm64e weak_import symbols when drivers/patches
 * are not linked in iPadOS 27 M1. Stronger definitions in M2 archives override. */
extern "C" {

__attribute__((weak)) bool ml_static_mfree_prepare(vm_offset_t vaddr, vm_size_t size)
{
    (void)vaddr;
    (void)size;
    return false;
}

__attribute__((weak)) bool native_adreno_fences_detail(uint32_t *a, uint32_t *b, uint32_t *c)
{
    if (a) {
        *a = 0;
    }
    if (b) {
        *b = 0;
    }
    if (c) {
        *c = 0;
    }
    return false;
}

__attribute__((weak)) int native_gpu_trace_enabled(void)
{
    return 0;
}

__attribute__((weak)) void native_gpu_trace_record(uint32_t event, uint32_t pid,
                                                   const uint64_t *values, uint32_t count)
{
    (void)event;
    (void)pid;
    (void)values;
    (void)count;
}

/* Optional SoftwareAES telemetry counters referenced by BootWatchdogPolicy.c. */
__attribute__((weak)) volatile uint32_t native_aes_kat_status = 0;
__attribute__((weak)) volatile uint32_t native_aes_registered = 0;
__attribute__((weak)) volatile uint32_t native_aes_completed = 0;
__attribute__((weak)) volatile uint32_t native_aes_nonce_key_uses = 0;

/* Optional macOS CDC display/driver/shell hooks referenced by CdcXnu.c.
 * On iPadOS 27, display bring-up runs via native_legacy_display_probe(). */
__attribute__((weak)) void native_tb710fu_gop_display_start(void) {}
__attribute__((weak)) void tb710fu_a750_start(void) {}

__attribute__((weak)) void tb710fu_a750_report(void)
{
    printf("TB710FU SHELL: gpu not linked in iPadOS 27 M1\n");
}

__attribute__((weak)) bool tb710fu_backlight_power(bool on)
{
    (void)on;
    printf("TB710FU SHELL: bl not linked in iPadOS 27 M1\n");
    return false;
}

__attribute__((weak)) void tb710fu_backlight_report(void)
{
    printf("TB710FU SHELL: bl not linked in iPadOS 27 M1\n");
}

__attribute__((weak)) int tb710fu_backlight_set_level(uint32_t level)
{
    (void)level;
    return -1;
}

__attribute__((weak)) void tb710fu_gop_display_report(void)
{
    printf("TB710FU SHELL: disp uses NativeLegacyDisplay in iPadOS 27 M1\n");
}

__attribute__((weak)) void tb710fu_gop_frame_command(const char *arg,
                                                     void (*emit)(const char *, size_t))
{
    (void)arg;
    (void)emit;
    printf("TB710FU FRAME error reason=unavailable\n");
}

__attribute__((weak)) void tb710fu_input_report(void)
{
    printf("TB710FU SHELL: input not linked in iPadOS 27 M1\n");
}

__attribute__((weak)) void tb710fu_input_type(const char *text)
{
    (void)text;
    printf("TB710FU SHELL: type not linked in iPadOS 27 M1\n");
}

__attribute__((weak)) void tb710fu_wifi_cdc_command(const char *arg)
{
    (void)arg;
    printf("TB710FU SHELL: wifi not linked in iPadOS 27 M1\n");
}

}  // extern "C"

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
