#!/usr/bin/env python3
"""Verify by disassembly and bind the two 24A446 thread.c KPI anchors for XnuPrelink."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
KERNELCACHE_SHA256 = '38e6d9fa5f789b8228f4617ef4c6d2a3fd8ab564abdc9b62920f1db53fc1780a'
TARGET_TID = 0xfffffe000ad94128
TARGET_ALLOC_NAME = 0xfffffe000ad94e9c


def find_llvm_mc():
    found = shutil.which('llvm-mc')
    if found:
        return found
    prefix = subprocess.check_output(['brew', '--prefix', 'llvm'], text=True).strip()
    candidate = Path(prefix) / 'bin/llvm-mc'
    if not candidate.is_file():
        raise SystemExit(f'llvm-mc not found at {candidate}')
    return str(candidate)


def disassemble(llvm_mc, code):
    lines = []
    for offset in range(0, len(code), 4):
        chunk = code[offset:offset + 4]
        if len(chunk) < 4:
            break
        lines.append(' '.join(f'0x{b:02x}' for b in chunk))
    result = subprocess.run(
        [llvm_mc, '-disassemble', '-triple=arm64e-apple-darwin'],
        input='\n'.join(lines) + '\n',
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout


def main():
    source = (ROOT / '.work/UniXNU').resolve()
    scripts_dir = source / 'scripts'
    prelink_dir = source / 'kits/XnuPrelink'
    if not scripts_dir.is_dir() or not prelink_dir.is_dir():
        raise SystemExit(f'Missing pinned UniXNU checkout or XnuPrelink at {source}')

    sys.path.insert(0, str(scripts_dir))
    from unixnu.cli import parser as cli_parser
    from unixnu.config import Context
    from unixnu import ipsw

    ctx = Context(cli_parser().parse_args(['status', '-D', str(ROOT), '--os', 'ipados-27.0.1-24A446']))
    cache_path = ipsw.kernelcache(ctx, ipsw.Ipsw(ctx))
    raw = cache_path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    if actual_sha != KERNELCACHE_SHA256:
        raise SystemExit(f'Kernelcache SHA-256 mismatch: expected {KERNELCACHE_SHA256}, got {actual_sha}')

    sys.path.insert(0, str(prelink_dir))
    import kc_image
    import fileset_match

    cache = kc_image.Image(raw)
    _, at = cache.entries['com.apple.kernel']
    entry = kc_image.Image(raw, at)
    original = fileset_match.Side(entry, cache.fixups(), entry.mapped())

    if TARGET_TID not in original.functions or TARGET_ALLOC_NAME not in original.functions:
        raise SystemExit('Target thread functions missing from original com.apple.kernel function table')

    fn_tid = original.functions[TARGET_TID]
    fn_alloc = original.functions[TARGET_ALLOC_NAME]
    code_tid = entry.read(TARGET_TID, fn_tid['end'] - TARGET_TID)
    code_alloc = entry.read(TARGET_ALLOC_NAME, fn_alloc['end'] - TARGET_ALLOC_NAME)

    llvm_mc = find_llvm_mc()
    dis_tid = disassemble(llvm_mc, code_tid)
    dis_alloc = disassemble(llvm_mc, code_alloc)

    print(f'=== {TARGET_TID:#x} (_thread_tid, {len(code_tid)} bytes) ===\n{dis_tid}', flush=True)
    print(f'=== {TARGET_ALLOC_NAME:#x} (_thread_set_allocation_name, {len(code_alloc)} bytes) ===\n{dis_alloc}', flush=True)

    if not (0 < len(code_tid) <= 48):
        raise SystemExit(f'Unexpected _thread_tid size: {len(code_tid)}')
    if not re.search(r'\bret(?:aa|ab)?\b', dis_tid):
        raise SystemExit('Structural check failed for _thread_tid: missing ret')
    if re.search(r'\bbl\b', dis_tid):
        raise SystemExit('Structural check failed for _thread_tid: unexpected bl instruction')
    if not re.search(r'\bldr\b.*\[x0', dis_tid):
        raise SystemExit('Structural check failed for _thread_tid: missing ldr from [x0')

    if not (0 < len(code_alloc) <= 96):
        raise SystemExit(f'Unexpected _thread_set_allocation_name size: {len(code_alloc)}')
    if 'tpidr_el1' not in dis_alloc.lower():
        raise SystemExit('Structural check failed for _thread_set_allocation_name: missing tpidr_el1')
    if not re.search(r'\bldr\b', dis_alloc) or not re.search(r'\bstr\b', dis_alloc):
        raise SystemExit('Structural check failed for _thread_set_allocation_name: missing ldr/str')
    if not re.search(r'\bret(?:aa|ab)?\b', dis_alloc):
        raise SystemExit('Structural check failed for _thread_set_allocation_name: missing ret')

    fixture = {
        'inputs': {
            'kernelcache_sha256': KERNELCACHE_SHA256,
            'entry': 'com.apple.kernel',
        },
        'functions': [
            {
                'original': f'{TARGET_TID:#x}',
                'original_size': len(code_tid),
                'original_sha256': hashlib.sha256(code_tid).hexdigest(),
                'native_symbol': '_thread_tid',
                'evidence': 'Between thread_set_cpulimit and thread_rettokern_addr in osfmk/kern/thread.c; Mach.exports KPI imported by apfs/sandbox/IOAVFamily/IOHDCPFamily/AppleM2ScalerCSCDriver; verified leaf load from x0.',
            },
            {
                'original': f'{TARGET_ALLOC_NAME:#x}',
                'original_size': len(code_alloc),
                'original_sha256': hashlib.sha256(code_alloc).hexdigest(),
                'native_symbol': '_thread_set_allocation_name',
                'evidence': 'Between thread_get_ipc_propagate_attr and ctid_get_thread_unsafe in osfmk/kern/thread.c; Private.exports KPI imported by IOGPUFamily; verified tpidr_el1 current_thread allocation_name load/store.',
            },
        ],
        'data': [],
        'sites': [],
    }

    out_path = prelink_dir / 'fixtures/fileset-24A446-tb710fu-symbols.json'
    out_path.write_text(json.dumps(fixture, indent=2) + '\n')
    print(f'Wrote verified thread KPI fixture: {out_path}', flush=True)


if __name__ == '__main__':
    main()
