# TB710FU · Native macOS 27.3 on Lenovo Xiaoxin Pad Pro GT

Clean-room [UniXNU](https://github.com/UniXNU/UniXNU) device port bringing native **macOS 27.3 (`26C5035r`, arm64e)** to the **Lenovo Xiaoxin Pad Pro GT (`TB710FU`, Qualcomm Snapdragon 8 Gen 3 / `SM8650Q-AB` 6-core)** — booting directly from internal UFS APFS into a **120 Hz zero-copy 4-pipe DPU + Adreno 750 NativeMetal** desktop with **native macOS System Settings / Control Center Wi-Fi 7 & Bluetooth**, **Novatek NT36532 touchscreen**, **dual SY7758 backlight PM**, and **ADSP GLINK battery telemetry**.

> **Authoritative compact status**: see [`STATUS.md`](STATUS.md).
> **Mainline (`main`) & Active (`dev`)**: synced at hardware-verified **v61** (`47271591537` / `807f408`, full macOS 27.3 120 Hz Desktop + native Wi-Fi 7 + native Bluetooth + Touch + Virtual HID Keyboard).

---

## Hardware Target

| Component | Lenovo TB710FU Specification |
| --- | --- |
| **SoC** | Qualcomm Snapdragon 8 Gen 3 (`SM8650Q-AB`, 6-core: 1× Cortex-X4 + 3× Cortex-A720 + 2× Cortex-A520) |
| **GPU** | Qualcomm Adreno 750v2 (`A750`, GMU + HFI + SMMU, DCVS up to 903 MHz, zero Vulkan / zero Turnip) |
| **Display** | 11.1" 3200 × 2000 120 Hz LCD (`lenovo,nt36532-wqhd`), 4-pipe zero-copy DPU direct scanout (`VIG0..3`), dual Silergy SY7758 I2C backlight (`i2c6`/`i2c2` @ `0x2e`) |
| **Touch & Keys** | Novatek NT36532 over QUP1 SE4 SPI (`spi@a90000`, 108-byte point reports) + PMK8550/PM8550 SPMI keys + COM5 virtual HID keyboard (`type <text>`) |
| **Storage** | Internal UFS (`ufshc@1d84000`, APFS System + persistent writable Data volume) |
| **Battery** | PMK8550 + PM8550 via ADSP PAS/GLINK (`IOPMPowerSource`) |
| **Wi-Fi 7** | Qualcomm WCN7850 (`17cb:1107`, PCIe0 + SM8650 Stage-1 SMMU + MHI/QRTR/QMI/ath12k + native `IO80211Controller` / `Apple80211` UserClient + `unixnu-wpa_supplicant`) |
| **Bluetooth** | Qualcomm WCN7850 Hamilton (QUP2 SE6 3 Mbaud GENI UART + QCA IBS + Apple/Broadcom VSC shim + `/dev/cu.BLTH` + native `bluetoothd` / `BlueTool`) |
| **OS Profile** | `macos-27.3-26C5035r` (`UniXNU/UniXNU@0c1bac3d51a3009dca1708b15a5198f4b43d057a`) |

---

## Hardware Adaptation Status

Every status below reflects **actual on-device hardware verification** on TB710FU (never inferred from a compiler-only or prelink-only build):

| Subsystem | Stage | Verified Details |
| --- | --- | --- |
| **UEFI & XNU Boot** | **Hardware Verified** | Clean-room UEFI + strict prelinked `kernel.macho` (`26C5035r`), `COM5` USB CDC-ACM live console & diagnostic shell (`help`, `ls`, `cat`, `stat`, `ioreg`, `ps`, `disp`, `frame`, `gpu`, `bl`, `input`, `type`, `wifi`, `edl`, `reboot`) |
| **Internal UFS & APFS** | **Hardware Verified** | Boots from internal UFS APFS System volume with persistent writable Data volume (`autoLoginUser`) |
| **CPU EPSS & L3 DVFS** | **Hardware Verified** | `Tb710fuCpuFreq` (`tb710fu-cpufreq=4`) lifts SM8650 boot floor across all 4 domains (`d0=2265`, `d1=2956`, `d2=3302`, `d3=2956`, `L3=2035 MHz`) |
| **120 Hz Display & DPU Scanout** | **Hardware Verified** | Native 3200 × 2000 120 Hz (`vsync=120`, `fb-gamma=2`, `tb710fu-dpu-scanout=1`, `dpu-scanout=2`), 100% zero-copy 4-pipe DPU direct scanout (`VIG0..3`, `copy=0`, `misses=0`), notch-free ADT |
| **Adreno 750 GPU (`NativeMetal`)** | **Hardware Verified** | Zero-Vulkan `NativeMetal@60f4f9f` (`stage=9/9 live=1`, `faults=g:0/gmu:0/gpu:0`, DCVS `903 MHz`, full macOS Desktop, Dock, Control Center, WallpaperAerials) |
| **Wi-Fi 7 (WCN7850)** | **Hardware Verified** | `wifi=5` — Stage 4 READY, 2.4/5 GHz RF scan (30–80 APs), `org.unixnu.wifi.control` + `unixnu-wpa_supplicant`, native `IO80211Controller` (`en1`, `IFNET_SUBFAMILY_WIFI`, `Apple80211` UserClient); **connected via macOS Control Center / System Settings** (>1 GB real traffic, zero drops) |
| **Bluetooth (WCN7850)** | **Hardware Verified** | `bt=4` — 3 Mbaud <1 s firmware load (`hmtbtfw20.tlv` + `hmtnv20.bin`, `BTFW.HAMILTON.2.0.1-00442-PATCHZ-1`), QCA IBS (`0xFE/0xFD/0xFC`), Apple/Broadcom VSC shim (`0xFC79`/`0xFC5A`/`0x0C5A`/`0x0C5B` + LE `oat`), `/dev/cu.BLTH` + native `bluetooth` IOService; **`BlueTool` + `bluetoothd` online and working via macOS Control Center / System Settings** |
| **Touchscreen & Virtual Keyboard** | **Hardware Verified** | NT36532 SPI (`tb710fu-touch=3`) 108-byte multi-touch + SPMI Power/Vol keys (`tb710fu-keys=1`) + `TB710FU Keyboard` virtual USB HID keyboard (`type <text>` over COM5) |
| **Backlight PM & Sleep/Wake** | **Hardware Verified** | Dual SY7758 (`i2c6`/`i2c2` @ `0x2e`, `tb710fu-backlight=1`) with Display PM hooks and short-press Power sleep/wake |
| **Battery (ADSP GLINK)** | **Hardware Verified** | `Tb710fuAdsp` + `Tb710fuBattery` (`IOPMPowerSource`), live battery percentage & voltage in menu bar |
| **Audio / Speakers & Camera** | **Not Yet Enabled** | CoreAudio HAL output and camera sensors planned next on `dev` |

---

## Verified Boot-Args & Runtime Assets

- **Canonical Boot-Args**: pinned in [`board.toml`](board.toml) (`[payload].kernel_args`, 989 B) and enforced by [`tools/tb710fu_bootargs.py`](tools/tb710fu_bootargs.py):
  ```sh
  python3 tools/tb710fu_bootargs.py --check
  ```
  Key runtime flags: `vsync=120 vsync-fixed=1 fb-half=2 fb-gamma=2 gpu-power=9 gpu-metal=1 gpu-addon=1 gpu-bundle-system=1 gpu-stock-dvfs=1 adsp=2 battery=1 tb710fu-cpufreq=4 tb710fu-touch=3 tb710fu-keys=1 tb710fu-backlight=1 tb710fu-dpu-scanout=1 dpu-scanout=2 wifi=5 bt=4`
- **Verified Addon & TrustCache**: tracked in [`assets/verified/`](assets/verified/README.md) with `SHA256SUMS.txt` (`v55-nativemetal-touch-wifi-bt.gpuaddon` + `v55-nativemetal-touch-wifi.trustcache`, containing Adreno 750 `NativeMetal`, ADSP, Touch, WCN7850 Wi-Fi/BT firmware, and arm64e `unixnu-wpa_supplicant`).

---

## Architecture & Repository Layout

| Path | Responsibility |
| --- | --- |
| `board.toml`, `configs/`, `hardware.toml`, `soc/` | Pinned TB710FU board profile, SM8650Q-AB 6-core facts, canonical boot-args, and XNU defconfig |
| `assets/verified/` | Hardware-verified `NGPUADD2` runtime addon (`NativeMetal` + ADSP + Touch + Wi-Fi/BT fw + `unixnu-wpa_supplicant`) and TrustCache |
| `package/Tb710fuWifi/` | WCN7850 PCIe0 + Stage-1 SMMU + ath12k/MHI/QRTR + `kern_control` + native `IO80211Controller` / `Apple80211` bridge (`libTb710fuWifi.a`) |
| `package/Tb710fuBluetooth/` | WCN7850 QUP2 SE6 3 Mbaud GENI UART + QCA loader + IBS framing + Apple/Broadcom VSC shim + `/dev/cu.BLTH` tty (`libTb710fuBt.a`) |
| `package/Tb710fuA750/` | Adreno 750v2 GMU/HFI/SMMU/DCVS kernel driver (`libTb710fuA750.a`) |
| `package/GopDisplayStart.cpp`, `package/GopDisplaySupport.cpp` | macOS 27 `IOMobileFramebufferLegacy` runtime vtable adoption, 120 Hz zero-copy 4-pipe DPU direct scanout, PM hooks, and `frame` capture |
| `package/Tb710fuInput/` | NT36532 GENI SPI touchscreen, SPMI hardware buttons, virtual HID keyboard (`type`), QUP1 clock voter, and dual SY7758 GENI I2C backlight PM |
| `package/Tb710fuAdsp/`, `package/Tb710fuPower/` | ADSP PAS/GLINK transport and `IOPMPowerSource` battery driver |
| `package/Tb710fuCpuFreq.cpp`, `package/Tb710fuEthernet.cpp` | SM8650 EPSS/L3 frequency scaling and synthetic `en0` for `clocksyncd` |
| `package/Tb710fuUsbCdc/` | DWC3 USB CDC-ACM early console, panic loop, and interactive COM5 diagnostic shell |
| `package/Tb710fuSourceStorage/`, `package/Source*.cpp` | Internal UFS + APFS root binding (`libTb710fuSourceStorage.a`) |
| `scripts/build-tb710fu-*.py`, `scripts/check-tb710fu-*.py` | Reproducible per-archive XNU build scripts, ABI/PAC audits, and host unit tests |
| `patches/`, `.github/workflows/` | Scoped XNU/pre-OS patches and GitHub Actions macOS 26 cloud build workflows |

---

## Cloud Build Workflows (GitHub Actions)

All macOS arm64e builds run on GitHub `macos-26` runners (Xcode 26.6, Python 3.13) without committing any Apple binaries, IPSW members, credentials, or signing keys:

1. **`macos-kernel.yml`** defaults to `stage: prelink`. A single macOS job builds the native arm64e XNU kernel, strictly prelinks that kernel, and packages the fileset with `unixnu-wpa_supplicant` and the CoreAudio HAL on branches that include it. Select `native` for a compiler and linker check alone.
2. **`macos-prelink.yml`** can retry strict prelinking with a completed `stage: native` run that still has its artifact.
3. **`macos-gpu-addon.yml`** — Builds the zero-Vulkan L3 `NativeMetal` Metal bundle (`AGXMetalA750.bundle` / `gpuaddon.bin`) and trustcache.
4. **`macos-userdata.yml`** — Builds a clean APFS `data.dbr` seed image with optional local user auto-login provisioning.
5. **`uefi-firmware.yml`** — Builds the reviewed 3 MiB TB710FU UEFI FD image (`firmware/overlay`).

### Local Host Checks (Linux / WSL / macOS)

```sh
python3 tools/tb710fu_bootargs.py --check
python3 scripts/check-tb710fu-input-host.py
python3 scripts/check-gop-display-abi.py
python3 scripts/check-gop-display-layout.py
```

---

## Key Technical Notes

- **4 KiB XNU vs. 16 KiB APFS `decmpfs`**: Never inject single-page `text-fixup` patches into compressed dyld shared cache pages on 4 KiB XNU (triggers `apfs_pagein` `error 94` `EAUTH`). Without `text-fixup`, `WindowServer` natively presents 8-bit `BGRA` surfaces.
- **120 Hz Zero-Copy DPU Scanout**: `vsync=120 tb710fu-dpu-scanout=1 dpu-scanout=2 fb-gamma=2` drives 4-pipe `VIG0..3` direct scanout with zero CPU frame copies.
- **WCN7850 Coexistence**: `Tb710fuBluetoothPower.c` must not pull `WLAN_EN` (GPIO 16) low while Wi-Fi PCIe is active; QUP2 SE6 UART requires `TB_UART_IO_MACRO_CTRL (0x240) = 0x431c`, 3 Mbaud fast switch (`0xFC48`), QCA IBS (`0xFE/0xFD/0xFC`), and the Apple/Broadcom VSC shim for stock `BlueTool` / `bluetoothd`.

---

## Credits & References

- [Same-board peripheral measurements from progt](docs/PROGT_PERIPHERALS.md) — PL93 macOS observations, host tests, and Ubuntu hardware measurements.
- **[UniXNU](https://github.com/UniXNU/UniXNU)** — Core Darwin/XNU ARM64e framework, `GopFramebuffer`, `AppleKeyStoreState`, `SoftwareAES`, `NativeMetal`, and `UniXNU-sheng` Wi-Fi/BT architecture.
- **[breezeczz/UniXNU-caihong](https://github.com/breezeczz/UniXNU-caihong)** — SM8650 reference for WCN7850 Stage-1 SMMU, QUP2 SE6 UART, and Apple/Broadcom Bluetooth HCI VSC shim.
- **[fakerUZI/tb710fu-macos](https://github.com/fakerUZI/tb710fu-macos)** — TB710FU hardware-verified GENI SPI polling, 108-byte Novatek NT36532 point-report decoding, and SY7758 GENI I2C backlight diagnostics.
