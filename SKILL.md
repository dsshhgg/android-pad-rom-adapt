---
name: android-pad-rom-adapt
description: '诊断和适配移植到平板的 HyperOS、MIUI、ColorOS、TWRP 与 OrangeFox：平板布局、density、GKI v4 Recovery、触控、背光、HAL/SELinux、跨设备互联、动态分区与 AVB；也用于 Android 引导链交接与 UEFI 启动探针的离线校验和证据判读。'
---

# 平板 ROM / Recovery 适配

先拿到能区分两个假设的证据，再改一处、验一处。**构建成功、写入成功、设备启动、目标功能可用，是四个不同的验收结果。**

## 接手一个故障

1. **问清失败点和对照**：机型、ROM/内核版本、槽位、镜像 SHA256、触发步骤、实际结果、最近一次正常的配置。只复述用户确认过的症状，不替用户猜结果。
2. **先只读取证**：可并行分析本地镜像、源码、日志；ADB 已通时尽早保存原始输出（Recovery 的 `/tmp` 可能随重启丢失）。把截图、启动触发、USB 枚举和日志对到同一条时间线。命令输出与日志中的 adbd 命令回显分开看。
3. **定位最早未证实的一层**：引导器与镜像装载 → 内核与 initramfs → init/链接/SELinux → HAL/VINTF → UI 与外设。Logo、黑屏、耗时都只用于选取证方向，不直接定层。功能故障从对应功能链切入，不必重走整条启动链。
4. **区分证据等级**：`【实机】` 实际行为与时间戳；`【源码】` 对应版本的文件、分支或反汇编偏移；`【推断】` 证据支持但仍有其他解释；`【未证】` 尚无判据。对上旧报告里的实际镜像哈希再引用；没有同条件对照，不写“已证实根因”。
5. **优先验证最小改动**：若有已授权、可验证回滚的热修路径，可先验证再固化；ADB 在线不等于可以重载模块或终止服务。改前写清预期、失败判据和撤销方式。源码改动先验证能通过实际构建，并从最终包确认补丁已进入对应二进制。

## 刷写与回滚门禁

- 该设备上只允许一个会话负责写入、切槽和重启。离线子任务各自写到独立目录。先确认设备型号、目标序列号、槽位及供电；有多个设备时，设备命令必须指定序列号。
- 动手前确认分区名、实际大小、镜像哈希、可用的回滚通道和备份。读取镜像时按对应 boot header 版本解析；分别检查 AVB 描述符/签名、分区大小与 ramdisk 预算。不要把所有限制混成一个上限。
- 保留已验证的 Android 启动槽。另一槽可用于试验，不等于它是可独立启动的备份；不要把自动回落当救援计划。需要现场按键或看屏时，先与用户协调。
- `OKAY` 不等于全分区内容正确。按设计核对前缀或全量读回 SHA256，标明校验覆盖范围；不要把 `dd` 的 stderr 并入哈希输入。回滚后核对槽位、分区读回和 Android 启动状态。无法完成回滚时明确报告，不声称已恢复。

## 根据症状读对应参考

| 问题 | 入口 |
|---|---|
| 平板 UI 像手机、控制中心偏窄、旋转和密度 | [平板形态](references/01-formfactor.md)：先核对版本里的形态分支；`短边 dp = 短边像素 × 160 / dpi`，600 dp 是常见布局门槛，不是所有版本的统一开关。 |
| 离线修改 `system` / `system_ext` / `product` | [镜像手术与 AVB](references/02-image-surgery-avb.md)：识别 ext4/EROFS，保留属主、权限及标签，按真实 AVB 描述符链核对与回滚。 |
| fastboot、fastbootd、9008 和救援 | [刷写通道与回滚](references/03-flash-and-unbrick.md)：按设备实际读数和原厂分区表确认落点。 |
| 一键包、发布与产物清单 | [刷机包模板](references/04-flashkit-template.md)：单独校验最终产物，推新 commit 后触发对应 revision 的新 CI run。 |
| GKI v4、Recovery 卡住、触控没反应 | [Recovery 专项](references/05-agent-playbook-and-v4-recovery.md)：原厂对照、预算、压缩链、内核输入事件、UI 状态机。 |
| UEFI 只有 Logo、小米互联移植故障 | [证据判读与 TB331FC 案例](references/06-evidence-cases.md)：引导入口标记、槽位计数、跨设备会话级诊断。 |
| 快速分流、收尾验证 | [排障索引](references/troubleshooting.md) |


---
name: lenovo-tb331fc-uefi-bringup
description: >-
  End-to-end Mu-Silicium (Project Mu / EDK2) UEFI bringup, build, patching,
  debugging, and Slot B flashing workflow specifically verified on real hardware
  for Lenovo Xiaoxin Pad 2024 (TB331FC / p255, Qualcomm Snapdragon 685 4G
  SM6225-AD / Divar). Use when extracting TB331FC stock xbl.elf DXEs, building
  or modifying tb331fcPkg, packaging uncompressed GKI v4 boot_b.img, diagnosing
  on-device UEFI screen/display/UFS/button issues, or extending TB331FC UEFI
  (e.g. UEFI Shell, GRUB, Linux/Windows PE boot, ACPI DSDT).
---

# Lenovo Xiaoxin Pad 2024 (`TB331FC`) — Mu-Silicium UEFI Bringup Skill

## Overview
This skill packages the **hardware-verified** workflow for building, debugging, and extending **Project Mu / Mu-Silicium UEFI** on **Lenovo Xiaoxin Pad 2024 (`TB331FC` / `p255`)** powered by Qualcomm Snapdragon 685 4G (`SM6225-AD` / `Divar`).

Everything in this skill has been verified on a real `TB331FC` tablet:
- `1200×2000` 32bpp display via `SimpleFbDxe` at `0x5C000000` (`UNCACHED_UNBUFFERED_XN`)
- All 41 stock Qualcomm DXE drivers + 4 RawFiles extracted from `xbl.elf`
- `BootManagerMenuApp` graphical menu + physical Volume Up / Volume Down / Power (Confirm) buttons
- UFS `LUN 0` internal storage + SD card + USB Host (`XhciDxe`) + Mass Storage mode

## Hard Safety Rules (NEVER VIOLATE)
1. **Slot A is sacred**: NEVER flash `boot_a`, `vendor_boot_a`, `init_boot_a`, or any `_a` partition. Keep Slot A strictly for stock Android / HyperOS fallback.
2. **Slot B only**: Always flash UEFI to **`boot_b` only** (`fastboot flash boot_b uefi_boot_b.img && fastboot --set-active=b && fastboot reboot`).
3. **Battery floor**: Do not run on-device UEFI boot tests below ~10% battery / 3.7V. Fastboot/UEFI draws 5–8W with backlight on, exceeding a PC USB 2.0 port's 2.5W supply; low-voltage brownouts mimic UEFI crashes.
4. **Always keep a rollback path**: Return to stock Android / HyperOS at any time via:
   ```bash
   fastboot --set-active=a
   fastboot reboot
   ```

## Hardware Baseline
See [references/01-hardware-memory-map.md](references/01-hardware-memory-map.md) for the full verified memory map, register map, and configuration table. Key constants:
- **SoC**: `DivarPkg` (`SM6225-AD`, `SOC_TYPE = 1`)
- **Framebuffer**: `0x5C000000`, size `0x01000000`, resolution **`1200×2000`** (`0x4b0 × 0x7d0`, 32bpp), cache attribute **`UNCACHED_UNBUFFERED_XN`**
- **UEFI FD**: `0x5F400000` (`0x00300000` = 3 MiB), leaving stock XBL FD at `0x5FC00000` as `"FD Reserved"`
- **DXE Heap**: `0x63900000` (`0x04500000` = 69 MiB, avoiding `0x53800000` PIL `no-map` region)
- **GKI Boot Image**: Android Boot Header **v4**, **uncompressed** ARM64 `BootShim + SILICIUM_UEFI.fd`, `ramdisk_size = 0`, `text_offset = 0x0`, `flags = 0xa`

## Quick Start (End-to-End Build)
Run inside Linux / WSL2 Ubuntu 24.04 (with `clang`, `lld`, `mono-devel`, `nasm`, `uuid-dev`, `gcc-aarch64-linux-gnu`, `python3-venv`):

```bash
# 1. Extract & patch all 41 DXEs + 4 RawFiles from TB331FC stock xbl.elf
python3 scripts/tb331fc_uefi_tool.py extract-xbl \
  --xbl /path/to/xbl.elf \
  --work-dir /tmp/xbl_out \
  --out-dir /path/to/Mu-Silicium/Binaries/tb331fc \
  --report /tmp/xbl_report.json

# 2. Apply verified TB331FC quirks (HideUfsLun4 + Power Button 0x0102 confirm)
python3 scripts/tb331fc_uefi_tool.py apply-quirks \
  --mu-root /path/to/Mu-Silicium \
  --patch references/Boot-Manager.patch

# 3. Build RELEASE (or DEBUG for on-screen FrameBufferSerialPortLib logs)
cd /path/to/Mu-Silicium
export CLANGPDB_AARCH64_PREFIX=aarch64-linux-gnu-
python3 build_uefi.py -d tb331fc -r RELEASE

# 4. Package uncompressed GKI v4 boot_b.img (text_offset=0x0, flags=0xa, ramdisk=0)
python3 scripts/tb331fc_uefi_tool.py pack-v4 \
  --mu-root /path/to/Mu-Silicium \
  --target RELEASE \
  --output /path/to/uefi_boot_b.img

# 5. Offline-verify the generated Slot B boot image
python3 scripts/tb331fc_uefi_tool.py verify-v4 \
  --image /path/to/uefi_boot_b.img \
  --output /tmp/verify_report.json
```

## Utility Script (`scripts/tb331fc_uefi_tool.py`)
All subcommands write structured outputs to files and exit non-zero on error:
- `extract-xbl`: Locates `_FVH` (`-0x28`) in stock `xbl.elf`, unpacks with `uefi-firmware-parser`, packages all 41 required DXEs + 4 RawFiles with valid `.inf` wrappers, automatically patches `EnvDxe.efi` (`0x5fbc` `LockLib` -> `EFI_SUCCESS`), and generates `ClockDxe.patched.efi` (`0x3244` `b.cc` -> `nop`).
- `apply-quirks`: Injects `HideUfsLun4()` into `QcomPkg/Library/PlatformBootManagerLib/PlatformBootManager.c` (hiding firmware-only UFS LUN 4 `D33F1985-F107-4A85-BE38-68DC7AD32CEA` before BDS `ConnectAll`) and installs `references/Boot-Manager.patch` (mapping Qualcomm Power Key `0x0102` to Confirm).
- `pack-v4`: Patches `BootShim.bin` ARM64 header (`text_offset=0x0`, `flags=0xa`) and writes an uncompressed Android Boot Header v4 image with `ramdisk_size=0`.
- `verify-v4`: Validates `ANDROID!` magic, `header_version==4`, `ramdisk_size==0`, `ARMd` magic at `+0x38`, `text_offset==0x0`, `flags==0xa`, FD size >= 3 MiB, and total size < 96 MiB (`boot_b` limit).

## On-Device Bringup & Debugging Protocol
When making changes (e.g., adding `UEFI Shell`, `GRUB`, `DisplayDxe`, or custom ACPI `DSDT`), always follow this loop:
1. **Build `DEBUG` first** (`-r DEBUG`): `SiliciumPkg` automatically enables `FrameBufferSerialPortLib`, printing every SEC/DXE/BDS log line directly onto the 1200×2000 screen.
2. **Watch for the 3-second boot window**: Press **Volume Up** as soon as the `14 Si Project Silicium` logo appears to enter `BootManagerMenuApp`. Inside the menu: **Volume Up/Down** = move, **Power** = confirm.
3. **If a driver hangs in `ConnectAll()`**: Log every handle's `DevicePath` right before `gBS->ConnectController()` in `SiliciumPkg/Library/BootManagerLib/BootManager.c` (see [references/02-six-hardware-pitfalls-and-fixes.md](references/02-six-hardware-pitfalls-and-fixes.md)).
4. **Build `RELEASE` once verified** so `BaseSerialPortLibNull` removes debug text overlay and gives a clean graphical UI.

## Common Mistakes (The 6 Verified TB331FC Pitfalls)
Detailed root causes and disassembly evidence are in [references/02-six-hardware-pitfalls-and-fixes.md](references/02-six-hardware-pitfalls-and-fixes.md):
1. **Using `gzip` + `text_offset=0x5FC00000` + 5-byte dummy ramdisk** -> Tablet freezes on Lenovo Logo with zero output. Must use `pack-v4` (uncompressed, `text_offset=0x0`, `flags=0xa`, `ramdisk_size=0`).
2. **Unpatched `EnvDxe.efi`** -> `ASSERT AutoGen.c +584: !EFI_ERROR (Status)` (`Not Found`). Must patch `0x5fbc` (`c00180d20000f0f2` -> `e0031faa1f2003d5`).
3. **Unpatched `ClockDxe.efi`** -> IPS LCD turns solid white right when `ClockDxe` resets display clocks. Must use `ClockDxe.patched.efi` (`0x3244` `c3feff54` -> `1f2003d5`).
4. **`Display Reserved` set to `WRITE_THROUGH_XN`** -> ARMv8 Kryo 265 treats Write-Through as Write-Back, trapping `SimpleFbDxe` menu text in L1/L2 cache. Must use `UNCACHED_UNBUFFERED_XN`.
5. **Scanning UFS LUN 4 (`D33F1985-...`)** -> `ConnectAll` hangs permanently after mounting 3 FAT partitions. Must run `HideUfsLun4()` before BDS `ConnectAll` (keeps UFS LUN 0 user storage intact).
6. **Unpatched `BootManagerMenu.c`** -> Volume Up/Down work, but Power button does nothing because Qualcomm `ButtonsDxe` sends `SCAN_SUSPEND` (`0x0102`) instead of `\r`. Must apply `references/Boot-Manager.patch`.
