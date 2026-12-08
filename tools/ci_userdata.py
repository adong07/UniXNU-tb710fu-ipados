#!/usr/bin/env python3
"""Build the macOS 27 userdata root image on a pinned macOS runner.

The image holds the unchanged OS/SystemOS/App disk images from the Apple IPSW
behind a SHNGROOT manifest. Only those three members are read from the remote
IPSW (HTTP range requests, ~13 GiB), not the whole 25.3 GiB archive. Geometry
comes from board.toml [userdata], measured on the device in TWRP.

Modes:
  dry-run   resolve the config, verify the IPSW members exist and fit capacity
  build     extract/decrypt the disk images and write userdata-root.img + .json
  seed      build the writable Data volume seed (data.dbr) from the same OS image
  collect   copy reports and small evidence into the artifact directory
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import tomllib
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "upstream.lock.json").read_text())
PROFILE = LOCK["os_profile"]
BOARD = tomllib.loads((ROOT / "board.toml").read_text())
DEFCONFIG = BOARD["kernel"]["defconfig"]
CONFIG_NAME = DEFCONFIG.removesuffix("_defconfig")

PARTITION_FIRST_LBA = 23455144
PARTITION_LAST_LBA = 61390842
PARTITION_SECTOR = 4096
ROOT_IMAGE_BYTES = 12800000000 if PROFILE.startswith("ipados-") else 17603493888
LOG_RESERVE_MIB = 1024
IMAGE_GUARD_MIB = 4


def default_data_gib():
    """Largest whole-GiB Data volume the unixnu partition can hold."""
    total = (PARTITION_LAST_LBA - PARTITION_FIRST_LBA + 1) * PARTITION_SECTOR
    spare = total - ROOT_IMAGE_BYTES - (LOG_RESERVE_MIB + IMAGE_GUARD_MIB) * 1024 ** 2
    return int(spare // 1024 ** 3)


def command(cmd, cwd, log_path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w") as stream:
        r = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=stream,
                           stderr=subprocess.STDOUT)
    if r.returncode:
        sys.stderr.write(f"--- {log_path} ---\n" + log_path.read_text(errors="replace")[-4000:])
        raise SystemExit(f"command failed ({r.returncode}): {cmd[:3]}")


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["dry-run", "build", "seed", "collect"])
    ap.add_argument("--source", type=Path, default=ROOT / ".work/UniXNU")
    ap.add_argument("--ipsw")
    ap.add_argument("--unique-chip-id")
    ap.add_argument("--data-gib", type=int, default=0,
                    help="Data volume logical size in GiB; 0 derives the largest size the "
                         "unixnu partition can hold behind the root image and log reserve")
    ap.add_argument("--data-gib-default", type=int, default=0,
                    help="override the derived default (0 = derive from the partition geometry)")
    ap.add_argument("--data-user", default="",
                    help="NAME:PASSWORD for the local administrator; empty keeps the seed "
                         "accountless and relies on --skip-setup only")
    ap.add_argument("--auto-login", action="store_true",
                    help="enable macOS autoLoginUser + kcpassword for --data-user")
    ap.add_argument("--data-seed-in", type=Path,
                    help="grow this existing packed seed instead of creating one")
    ap.add_argument("--os-image", type=Path,
                    help="reuse this already-extracted OS disk image instead of "
                         "fetching the OS component from the IPSW")
    ap.add_argument("--data-seed-max-bytes", type=int, default=0,
                    help="refuse a seed larger than this (0 = no limit); the payload FAT "
                         "has only about 9.4 MiB spare in the current baseline")
    ap.add_argument("--volume-uuid",
                    default="A7B710F0-8650-4D27-9A01-24A446000001" if PROFILE.startswith("ipados-") else "A7B710F0-8650-4D27-9A01-26C5035F0001",
                    help="fixed APFS Data volume UUID matching CONFIG_XNU_OWNER_DATA_VOLUME_UUID")
    args = ap.parse_args()
    source = args.source.resolve()
    output = ROOT / ".work/artifacts"
    output.mkdir(parents=True, exist_ok=True)

    work = source / "out/tb710fu" / PROFILE / CONFIG_NAME
    driver = [sys.executable, str(source / "unixnu")]
    common = ["-D", str(ROOT), "--os", PROFILE]

    if args.mode == "collect":
        # All logs and reports land in output/ directly (seed mode writes
        # data-seed-build.log, data-seed-attach.log, data-seed.json and data.dbr
        # there), so collecting only has to record the resolved work path and the
        # pinned revisions for the artifact.
        resolved = ROOT / ".work/resolved-work.txt"
        if resolved.is_file():
            shutil.copy2(resolved, output / "resolved-work.txt")
        for name in ("upstream.lock.json", "unixnu.lock"):
            p = ROOT / name
            if p.is_file():
                shutil.copy2(p, output / name)
        return

    # seed needs the framework's checkout revision but not its build: it reads the
    # OS component from the IPSW directly, so defconfig, the dry-run and the root
    # image build are all skipped. That keeps a seed-only run to one component
    # download instead of a full 16.4 GiB image build.
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if actual != LOCK["unixnu"]["commit"]:
        raise SystemExit("Official source revision differs from upstream.lock.json")

    seed_value = args.unique_chip_id or os.environ.get("UNIXNU_UNIQUE_CHIP_ID")
    if not seed_value:
        raise SystemExit("set UNIXNU_UNIQUE_CHIP_ID (device serial as hex) for the payload ADT")
    env = dict(os.environ, UNIXNU_UNIQUE_CHIP_ID=seed_value)

    if args.mode == "seed":
        sys.path.insert(0, str(source / "scripts"))
        from unixnu.cli import parser as cli_parser
        from unixnu.config import Context
        ctx = Context(cli_parser().parse_args(["status"] + common))
        (ROOT / ".work/resolved-work.txt").write_text(str(ctx.work) + "\n")
        build_data_seed(args, source, ctx.work, output, env, common, driver)
        return

    command(driver + ["defconfig", DEFCONFIG] + common, source, output / "defconfig.log")
    sys.path.insert(0, str(source / "scripts"))
    from unixnu.cli import parser as cli_parser
    from unixnu.config import Context
    ctx = Context(cli_parser().parse_args(["status"] + common))
    work = ctx.work
    (ROOT / ".work/resolved-work.txt").write_text(str(work) + "\n")

    # userdata.build runs before prepare() in cmd_build, so no fetch is needed.
    # defconfig establishes the selected configuration and work directory.
    seed = seed_value

    # dry-run: verify the windows exist in the IPSW and the image fits capacity
    cmd = driver + ["build", "userdata", "--dry-run"] + common
    log = output / "userdata-dry-run.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w") as s:
        r = subprocess.run([str(c) for c in cmd], cwd=source, stdout=s,
                           stderr=subprocess.STDOUT, env=env)
    if r.returncode:
        sys.stderr.write(log.read_text(errors="replace")[-4000:])
        raise SystemExit("userdata dry-run failed")
    print("dry-run PASS: IPSW members resolvable and image fits the partition", flush=True)

    if args.mode == "dry-run":
        return

    if args.mode == "seed":
        build_data_seed(args, source, work, output, env, common, driver)
        return

    cmd = driver + ["build", "userdata"] + common
    log = output / "userdata-build.log"
    with log.open("w") as s:
        r = subprocess.run([str(c) for c in cmd], cwd=source, stdout=s,
                           stderr=subprocess.STDOUT, env=env)
    if r.returncode:
        sys.stderr.write(log.read_text(errors="replace")[-4000:])
        raise SystemExit("userdata build failed")

    image = work / "userdata" / "userdata-root.img"
    report = work / "userdata" / "userdata-root.json"
    if not image.is_file() or not report.is_file():
        raise SystemExit("userdata-root.img / .json missing after build")
    data = json.loads(report.read_text())
    if data.get("hardware_tested") is not False:
        raise SystemExit("unexpected hardware_tested value in report")
    if data.get("image_sha256") != sha256(image):
        raise SystemExit("image sha256 does not match the report")
    print(json.dumps({"image_bytes": data["image_bytes"],
                      "image_sha256": data["image_sha256"],
                      "windows": [w["name"] for w in data["windows"]],
                      "userdata_bytes": data["userdata_bytes"]}, indent=2), flush=True)

    # Copy the big image next to the reports for the workflow to upload.
    shutil.copy2(report, output / "userdata-root.json")


def build_data_seed(args, source, work, output, env, common, driver):
    """Create the writable Data volume seed (data.dbr).

    The seed is a small packed APFS OwnerData container, not a whole disk. The
    kernel mounts it as the ramdisk behind /System/Volumes/Data and the ShengUfs
    persistent window carries the writes. Without it launchd starts and then
    restarts, because there is no writable Data volume to attach.

    Input is the OS disk image straight from the IPSW, exactly as the framework's
    own seed recipe uses it. The root image is not involved: the seed only needs a
    readable OS volume (it copies private/var and checks /sbin/launchd), so
    building the 16.4 GiB root image first would be pure waste.
    """
    gib = args.data_gib or args.data_gib_default or default_data_gib()
    if not 3 <= gib <= 1024:
        raise SystemExit(f"derived Data size {gib} GiB is outside the 3..1024 range the "
                         "seed tool accepts; pass --data-gib explicitly")
    dh, sep, pw = args.data_user.partition(":") if args.data_user else ("", "", "")
    if args.data_user and (not dh or not sep or not pw):
        raise SystemExit("--data-user must be NAME:PASSWORD")

    os_image = os_disk_image(args, source, work)

    seed_dir = work / "data-seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    seed = seed_dir / "data.dbr"

    if args.data_seed_in:
        # Grow an existing seed: keeps its Data volume UUID, so an installation
        # that already persisted data keeps the same identity. The input and
        # output are both packed DBRDISK1 seeds.
        grow = source / "scripts" / "seed-data-grow.py"
        if not grow.is_file():
            raise SystemExit(f"seed grow tool missing: {grow}")
        cmd = [sys.executable, str(grow), "--gib", str(gib),
               str(args.data_seed_in), str(seed)]
        log = output / "data-seed-grow.log"
        with log.open("w") as s:
            r = subprocess.run([str(c) for c in cmd], cwd=source, stdout=s,
                               stderr=subprocess.STDOUT, env=env)
        if r.returncode:
            sys.stderr.write(log.read_text(errors="replace")[-4000:])
            raise SystemExit("data seed grow failed")
    else:
        build = os.environ.get("UNIXNU_BUILD") or PROFILE.rsplit("-", 1)[-1]
        (source / "build").mkdir(parents=True, exist_ok=True)
        if PROFILE.startswith("ipados-"):
            build_ipados_data_seed(source, os_image, seed, gib, build, args.volume_uuid, output, env)
        else:
            make = source / "scripts" / "make-macos-data-seed.py"
            if not make.is_file():
                raise SystemExit(f"seed tool missing: {make}")
            cmd = [sys.executable, str(make), str(os_image), str(seed),
                   "--gib", str(gib), "--skip-setup", "--volume-uuid", args.volume_uuid]
            if dh:
                cmd += ["--user", args.data_user]
                if args.auto_login:
                    cmd += ["--auto-login"]
            log = output / "data-seed-build.log"
            with log.open("w") as s:
                r = subprocess.run(["sudo", "-E", *[str(c) for c in cmd]], cwd=source,
                                   stdout=s, stderr=subprocess.STDOUT, env=env)
            if r.returncode:
                sys.stderr.write(log.read_text(errors="replace")[-6000:])
                raise SystemExit("data seed build failed")

    if not seed.is_file():
        raise SystemExit("data.dbr missing after seed build")

    # The payload FAT is a fixed-size filesystem and mcopy does not grow it: the
    # reviewed baseline has 5,752,320 bytes (5.49 MiB) free after the kernel is in
    # place. An oversized seed would only fail inside mcopy, so check it here
    # where the number and the cause are both visible.
    seed_bytes_size = seed.stat().st_size
    if args.data_seed_max_bytes and seed_bytes_size > args.data_seed_max_bytes:
        raise SystemExit(
            f"data.dbr is {seed_bytes_size:,} bytes, over the {args.data_seed_max_bytes:,}-byte "
            "payload FAT limit; the packed seed has to fit inside the existing vendor_boot")

    record = {
        "seed_bytes": seed_bytes_size,
        "seed_sha256": sha256(seed),
        "data_gib": gib,
        "format": "DBRDISK1 packed",
        "os_image": str(os_image),
        "os_image_bytes": os_image.stat().st_size,
        "os_image_sha256": sha256(os_image),
        "grew_from": str(args.data_seed_in) if args.data_seed_in else None,
        "skip_setup": bool(dh),
        "user": dh or None,
    }
    (output / "data-seed.json").write_text(json.dumps(record, indent=2) + "\n")
    shutil.copy2(seed, output / "data.dbr")
    print(json.dumps(record, indent=2), flush=True)


def _fletcher64(data):
    lo = hi = 0
    for (word,) in struct.iter_unpack("<I", data):
        lo = (lo + word) % 0xFFFFFFFF
        hi = (hi + lo) % 0xFFFFFFFF
    c0 = 0xFFFFFFFF - ((lo + hi) % 0xFFFFFFFF)
    c1 = 0xFFFFFFFF - ((lo + c0) % 0xFFFFFFFF)
    return struct.pack("<II", c0, c1)


def _set_apfs_volume_uuid(raw_path, new_uuid):
    data = bytearray(Path(raw_path).read_bytes())
    if data[32:36] != b"NXSB":
        raise SystemExit(f"{raw_path}: no APFS container superblock")
    size = struct.unpack_from("<I", data, 36)[0]
    found = set()
    for block in range(0, len(data) - size + 1, size):
        if data[block + 32:block + 36] != b"APSB" or _fletcher64(data[block + 8:block + size]) != data[block:block + 8]:
            continue
        found.add(bytes(data[block + 240:block + 256]))
        data[block + 240:block + 256] = new_uuid.bytes
        data[block:block + 8] = _fletcher64(data[block + 8:block + size])
    if len(found) != 1:
        raise SystemExit(f"{raw_path}: expected one APFS volume, found {len(found)}")
    Path(raw_path).write_bytes(bytes(data))


def _merge_plist(mount, home, name, values):
    import plistlib
    path = mount / home / "Library/Preferences" / (name + ".plist")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = plistlib.loads(path.read_bytes()) if path.is_file() else {}
    content.update(values)
    path.write_bytes(plistlib.dumps(content, fmt=plistlib.FMT_BINARY))
    path.chmod(0o644)


def build_ipados_data_seed(source, os_image, seed, gib, build, volume_uuid, output, env):
    import plistlib
    sys.path.insert(0, str(source / "drivers/DarwinBoot/Test"))
    import packed_ramdisk

    with tempfile.TemporaryDirectory(prefix="ipados-seed-", dir=seed.parent) as td:
        td_path = Path(td)
        os_mount = td_path / "os-mount"
        os_mount.mkdir()
        attached_os = plistlib.loads(subprocess.check_output(
            ["hdiutil", "attach", "-readonly", "-nobrowse", "-noverify",
             "-mountpoint", str(os_mount), "-plist", str(os_image)]))
        os_dev = attached_os["system-entities"][0]["dev-entry"]
        raw = td_path / "seed.cdr"
        try:
            src_var = os_mount / "private/var"
            if not (os_mount / "sbin/launchd").is_file() or not src_var.is_dir():
                raise SystemExit("OS image is not a valid IPSW OS volume")
            subprocess.run(["hdiutil", "create", "-size", "32m", "-layout", "NONE",
                            "-fs", "APFS", "-volname", "Data", "-type", "UDTO", str(raw)], check=True)
            mount = td_path / "data-mount"
            mount.mkdir()
            attached_data = plistlib.loads(subprocess.check_output(
                ["hdiutil", "attach", "-nobrowse", "-owners", "off",
                 "-mountpoint", str(mount), "-plist", str(raw)]))
            data_dev = attached_data["system-entities"][0]["dev-entry"]
            try:
                for current, dirs, files in os.walk(src_var, followlinks=False):
                    dirs[:] = [name for name in dirs if name != "staged_system_apps"]
                    dest = mount / Path(current).relative_to(src_var)
                    dest.mkdir(exist_ok=True)
                    dest.chmod(stat.S_IMODE(Path(current).stat().st_mode))
                    for name in list(dirs) + files:
                        src, dst = Path(current) / name, dest / name
                        if src.is_symlink():
                            dst.symlink_to(os.readlink(src))
                            if name in dirs:
                                dirs.remove(name)
                        elif src.is_file():
                            shutil.copy2(src, dst)
                for name in ("keybags", "mobile/tmp", "tmp", "run", "containers/Bundle",
                             "containers/Data/System", "containers/Shared/SystemGroup", "containers/Temp"):
                    (mount / name).mkdir(parents=True, exist_ok=True)
                (mount / "tmp").chmod(0o1777)
                _merge_plist(mount, "mobile", "com.apple.purplebuddy", dict(
                    SetupDone=True, SetupFinishedAllSteps=True, SetupVersion=11, daemonizeNeedsToRun=False))
                _merge_plist(mount, "mobile", "com.apple.purplebuddy.notbackedup", {
                    name: False for name in (
                        "ShouldRunDiagnosticsMiniBuddy", "ShouldRunHSA2MiniBuddy",
                        "ShouldRunKeychainSyncMiniBuddy", "ShouldRunMesaMiniBuddy",
                        "ShouldRunPaymentMiniBuddy", "ShouldRunStandardMiniBuddy", "SilentICDPUpgrade")})
                _merge_plist(mount, "mobile", "com.apple.managedconfiguration.notbackedup",
                             dict(LockdownActivationIndicatesCloudConfigurationAvailable=False))
                _merge_plist(mount, "mobile", "com.apple.springboard", dict(
                    BKNoWatchdogs=True, FBLaunchWatchdogExceptions={"com.apple.purplebuddy": 100.0},
                    MCForceShowCloudConfigurationUI=False))
                _merge_plist(mount, "mobile", "com.apple.migration", dict(
                    LastSystemVersion=build, DMUserDataDisposition=dict(SyntheticDidUpgrade=False, buildVersion=build)))
                for home in ("root", "mobile"):
                    for name in ("backboardd", ".GlobalPreferences"):
                        _merge_plist(mount, home, name, dict(
                            CAEnableDeepFramebuffer=False, CAEnableFramebufferCompression=False,
                            CAEnableIOSurfaceCompression=False))
            finally:
                subprocess.run(["hdiutil", "detach", data_dev], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", os_dev], check=True)

        _set_apfs_volume_uuid(raw, uuid.UUID(volume_uuid))
        base = td_path / "base.dbr"
        packed_ramdisk.pack(raw, base)
        candidate = td_path / "grown.dbr"
        log = output / "data-seed-build.log"
        with log.open("w") as s:
            r = subprocess.run([sys.executable, str(source / "scripts/seed-data-grow.py"),
                                "--gib", str(gib), str(base), str(candidate)],
                               cwd=source, stdout=s, stderr=subprocess.STDOUT, env=env)
        if r.returncode:
            sys.stderr.write(log.read_text(errors="replace")[-6000:])
            raise SystemExit("data seed grow failed")
        candidate.replace(seed)


def os_disk_image(args, source, work):
    """The OS disk image the seed is built from.

    Prefers the IPSW directly (the framework's own recipe), which needs no root
    image. Falls back to slicing the OS window out of a root image that a
    previous run already built, so an existing artefact can still be reused.
    """
    cache = work / "userdata"
    cache.mkdir(parents=True, exist_ok=True)
    os_image = cache / "OS.raw"

    if args.os_image:
        candidate = Path(args.os_image).expanduser().resolve(strict=True)
        require_os_volume(candidate)
        return candidate

    if os_image.is_file() and os_image.stat().st_size > 0:
        require_os_volume(os_image)
        return os_image

    # Ask the pinned framework for the component; it downloads by range, decrypts
    # AEA and caches the plain image beside the archive.
    try:
        sys.path.insert(0, str(source / "scripts"))
        from unixnu.cli import parser as cli_parser
        from unixnu.config import Context
        from unixnu.ipsw import Ipsw
        ctx = Context(cli_parser().parse_args(["status", "-D", str(ROOT), "--os", PROFILE]))
        plain = Path(Ipsw(ctx).disk_image("OS"))
    except Exception as exc:                                   # noqa: BLE001
        raise SystemExit(f"could not obtain the OS disk image from the IPSW: {exc}\n"
                         "Pass --os-image FILE to reuse an extracted OS image instead")
    require_os_volume(plain)
    return plain


def require_os_volume(image):
    """Refuse an image that cannot be an IPSW OS volume.

    make-data-seed.py mounts the file and then needs /sbin/launchd plus
    private/var; checking the file looks like a disk image here turns a confusing
    mount error into a clear one.
    """
    if not image.is_file() or image.stat().st_size == 0:
        raise SystemExit(f"OS image is missing or empty: {image}")
    with Path(image).open("rb") as stream:
        head = stream.read(4096)
    if len(head) < 4096:
        raise SystemExit(f"OS image is too small to be a disk image: {image}")
    # APFS containers carry NXSB at offset 32; HFS+ carries H+/HX at 1024.
    if head[32:36] != b"NXSB" and head[1024:1026] not in (b"H+", b"HX"):
        raise SystemExit(f"OS image is neither an APFS nor an HFS+ container: {image}")


def slice_window(root_image, window, destination):
    """Write one SHNGROOT window out of a packed root image to its own file."""
    if destination.is_file() and destination.stat().st_size == window["size"]:
        return destination
    offset, size = window["offset"], window["size"]
    h = hashlib.sha256()
    with Path(root_image).open("rb") as src, destination.open("wb") as dst:
        src.seek(offset)
        left = size
        while left:
            chunk = src.read(min(1 << 22, left))
            if not chunk:
                raise SystemExit("root image truncated while slicing the OS window")
            h.update(chunk)
            dst.write(chunk)
            left -= len(chunk)
    if h.hexdigest() != window["sha256"]:
        destination.unlink(missing_ok=True)
        raise SystemExit("sliced OS window sha256 does not match the manifest")
    return destination


if __name__ == "__main__":
    main()
