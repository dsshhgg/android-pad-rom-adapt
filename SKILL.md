---
name: android-pad-rom-uefi
description: >-
  平板 Android 适配与设备级 UEFI 引导开发。A 线（ROM 适配）：诊断移植到平板的
  HyperOS(澎湃)/MIUI/ColorOS/TWRP/OrangeFox，处理形态开关与 density/横竖屏、离线改
  system/system_ext/product（debugfs + SELinux 标签）、AVB 重签与可复现校验、fastbootd 与
  9008 刷写和救砖、GKI v4 Recovery 与触控背光、跨设备互联取证。B 线（UEFI 引导）：在
  Lenovo Xiaoxin Pad 2024（TB331FC / p255，Snapdragon 685 4G，SM6225-AD / Divar）上做
  Mu-Silicium（Project Mu / EDK2）bringup，含原厂 xbl.elf 提取 41 个 DXE、补丁与编译
  tb331fcPkg、打包未压缩 GKI v4 boot_b.img、Slot B 刷入与实机排坑。当用户提到平板 ROM
  适配、平板布局/density、AVB/vbmeta、9008 救砖、GKI v4 Recovery，或 TB331FC 的 UEFI
  构建/刷写/黑屏白屏/启动菜单问题时使用。
---

# 平板 Android 适配 × 设备级 UEFI 引导

本 skill 由两个来源合并：一份**通用的平板 ROM / Recovery 适配方法论**（A 线），一份在
**联想小新 Pad 2024 `TB331FC` 实机验证过的 Mu-Silicium UEFI bringup 记录**（B 线）。
两条线共用一个纪律层，参考按编号区分：`01`–`06` 与 `troubleshooting.md` 属 A 线，
`07`–`08` 与 `Boot-Manager.patch` 属 B 线（B 线原文为英文，保留原始措辞与偏移量以免失真）。

## 0. 先定验收层级

**构建成功、写入成功、设备启动、目标功能可用，是四个不同的验收结果。** 别把上一层的结果
当成下一层的证明，一次只推进一层。

证据一律标注等级：`【实机】`实际行为与时间戳 · `【源码】`对应版本的文件、分支或反汇编偏移 ·
`【推断】`证据支持但仍有其他解释 · `【未证】`尚无判据。没有同条件对照，不写"已证实根因"。

## 1. 接手一个故障

1. **问清失败点和对照**：机型、ROM/内核版本、槽位、镜像 SHA256、触发步骤、实际结果、
   最近一次正常的配置。只复述用户确认过的症状，不替用户猜结果。
2. **先只读取证**：可并行分析本地镜像、源码、日志；ADB 已通时尽早保存原始输出（Recovery 的
   `/tmp` 可能随重启丢失）。把截图、启动触发、USB 枚举和日志对到同一条时间线；命令输出与
   日志里的 adbd 回显分开看。
3. **定位最早未证实的一层**：引导器与镜像装载 → 内核与 initramfs → init/链接/SELinux →
   HAL/VINTF → UI 与外设。Logo、黑屏、耗时只用来选取证方向，不直接定层。功能故障从对应
   功能链切入，不必重走整条启动链。
4. **优先验证最小改动**：有已授权、可验证回滚的热修路径可先验证再固化；ADB 在线不等于可以
   重载模块或终止服务。改前写清预期、失败判据和撤销方式；源码改动要从最终包确认补丁已进入
   对应二进制。

## 2. 刷写与回滚门禁（两条线都适用）

- 同一台设备上**只允许一个会话**负责写入、切槽和重启；离线子任务各写独立目录。先确认型号、
  目标序列号、槽位与供电；多设备时设备命令必须指定序列号。需要现场按键或看屏时先与用户协调。
- 动手前确认分区名、实际大小、镜像哈希、回滚通道与备份。读镜像时按**对应 boot header 版本**
  解析，分别核对 AVB 描述符/签名、分区大小与 ramdisk 预算，不要把多个限制混成一个上限。
- 保留**已验证可启动**的 Android 槽。另一槽可用于试验，但不等于它是可独立启动的备份；
  不要把自动回落当救援计划。
- `OKAY` 不等于全分区内容正确。按设计核对前缀或全量读回 SHA256，标明校验覆盖范围；不要把
  `dd` 的 stderr 并入哈希输入。回滚后核对槽位、分区读回与 Android 启动状态；无法完成回滚
  时明确报告，不声称已恢复。

## 3. 按症状选参考

| 问题 | 入口 |
|---|---|
| 平板 UI 像手机、控制中心偏窄、旋转与密度 | [平板形态](references/01-formfactor.md)：先核对版本里的形态分支；`短边 dp = 短边像素 × 160 / dpi`，600 dp 是常见门槛，不是所有版本的统一开关 |
| 无 root 离线改 `system` / `system_ext` / `product` | [镜像手术与 AVB](references/02-image-surgery-avb.md)：识别 ext4/EROFS，保留属主、权限与 SELinux 标签，按真实 AVB 描述符链核对与回滚 |
| fastboot / fastbootd / 9008 与救援 | [刷写通道与回滚](references/03-flash-and-unbrick.md)：按设备实际读数和原厂 `rawprogram*.xml` 确认落点，不猜物理扇区 |
| 一键刷机包、产物清单与发布 | [刷机包模板](references/04-flashkit-template.md)：单独校验最终产物；推新 commit 后触发对应 revision 的新 CI run |
| GKI v4、Recovery 卡住、触控/背光没反应 | [Recovery 专项](references/05-agent-playbook-and-v4-recovery.md)：原厂对照、单项与总量预算、压缩链、内核输入事件、UI 状态机 |
| UEFI 只有 Logo、小米互联故障取证 | [证据判读](references/06-evidence-cases.md)：引导入口标记、槽位计数、会话级诊断；**UEFI 分层证明表也在这里** |
| 快速分流、日志假阳性、收尾验证清单 | [排障索引](references/troubleshooting.md) |
| 在 TB331FC 上编译/修改 Mu-Silicium UEFI | [TB331FC 硬件与内存表](references/07-tb331fc-hardware-memory-map.md) + 本文 §4 |
| UEFI 卡 Logo、白屏、菜单不显示、按键无反应、ConnectAll 卡死 | [TB331FC 六个实机坑](references/08-tb331fc-six-pitfalls-and-fixes.md)：症状 → 根因（含反汇编偏移）→ 已验证修复 |

## 4. B 线：TB331FC 上的 Mu-Silicium UEFI

### 4.1 硬安全红线（不可违反）

1. **Slot A 神圣**：绝不刷 `boot_a`、`vendor_boot_a`、`init_boot_a` 或任何 `_a` 分区；Slot A
   只留给原厂 Android / HyperOS 兜底。
2. **只写 Slot B**：UEFI 只进 `boot_b`：
   `fastboot flash boot_b uefi_boot_b.img && fastboot --set-active=b && fastboot reboot`
3. **电量地板**：低于约 10% / 3.7 V 不要做上机启动测试。背光亮着时 Fastboot/UEFI 功耗 5–8 W，
   超过 PC USB 2.0 口 2.5 W 供电能力，低压掉电会被误判成 UEFI 崩溃。
4. **始终留回滚**：`fastboot --set-active=a && fastboot reboot` 随时回原厂 Android / HyperOS。
5. 上机前的静态校验（`verify-v4`）先过；B 线的刷写、切槽、重启同样受 §2 门禁约束。

### 4.2 硬件基线（摘要，完整表见 `07`）

- **SoC**：`DivarPkg`（`SM6225-AD`，`SOC_TYPE = 1`，2.80 GHz）
- **帧缓冲**：`0x5C000000`，`0x01000000`，**`1200×2000`** 32bpp，缓存属性必须是
  **`UNCACHED_UNBUFFERED_XN`**（不要 `WRITE_THROUGH_XN`）
- **UEFI FD**：`0x5F400000`，`0x00300000`；原厂 XBL FD 保留在 `0x5FC00000`（`"FD Reserved"`）
- **DXE Heap**：`0x63900000`，`0x04500000`（避开 `0x53800000` 起的 PIL `no-map` 区）
- **UFS**：LUN 0 = 主存储；LUN 4 只放 Android firmware，必须在 BDS `ConnectAll` 前隐藏
- **boot_b 镜像**：Android Boot Header **v4**、**未压缩** ARM64 `BootShim + SILICIUM_UEFI.fd`、
  `ramdisk_size = 0`、`text_offset = 0x0`、`flags = 0xa`

### 4.3 端到端构建

在 Linux / WSL2 Ubuntu 24.04（`clang`、`lld`、`mono-devel`、`nasm`、`uuid-dev`、
`gcc-aarch64-linux-gnu`、`python3-venv`）里：

```bash
# 1. 从原厂 xbl.elf 提取并打补丁：41 个 DXE + 4 个 RawFile
python3 scripts/tb331fc_uefi_tool.py extract-xbl \
  --xbl /path/to/xbl.elf \
  --work-dir /tmp/xbl_out \
  --out-dir /path/to/Mu-Silicium/Binaries/tb331fc \
  --report /tmp/xbl_report.json

# 2. 应用实机验证过的 quirk（HideUfsLun4 + 电源键 0x0102 作确认键）
python3 scripts/tb331fc_uefi_tool.py apply-quirks \
  --mu-root /path/to/Mu-Silicium \
  --patch references/Boot-Manager.patch

# 3. 编译 RELEASE（DEBUG 会把每条 SEC/DXE/BDS 日志打到屏上）
cd /path/to/Mu-Silicium
export CLANGPDB_AARCH64_PREFIX=aarch64-linux-gnu-
python3 build_uefi.py -d tb331fc -r RELEASE

# 4. 打包未压缩 GKI v4 boot_b.img（text_offset=0x0, flags=0xa, ramdisk=0）
python3 /path/to/skill/scripts/tb331fc_uefi_tool.py pack-v4 \
  --mu-root /path/to/Mu-Silicium \
  --target RELEASE \
  --output /path/to/uefi_boot_b.img

# 5. 上机前离线校验生成的 Slot B 镜像
python3 /path/to/skill/scripts/tb331fc_uefi_tool.py verify-v4 \
  --image /path/to/uefi_boot_b.img \
  --output /tmp/verify_report.json
```

### 4.4 工具脚本 `scripts/tb331fc_uefi_tool.py`

全部子命令都写结构化文件、出错即非零退出：

- `extract-xbl`：在 `xbl.elf` 里定位 `_FVH`（`-0x28`），用 `uefi-firmware-parser` 解包，把 41 个
  必需 DXE + 4 个 RawFile 连同合法 `.inf` 一起封装；自动补 `EnvDxe.efi`（`0x5fbc` `LockLib`
  → `EFI_SUCCESS`）并生成 `ClockDxe.patched.efi`（`0x3244` `b.cc` → `nop`）。
- `apply-quirks`：往 `QcomPkg/Library/PlatformBootManagerLib/PlatformBootManager.c` 注入
  `HideUfsLun4()`（在 BDS `ConnectAll` 前摘掉固件专用 UFS LUN 4
  `D33F1985-F107-4A85-BE38-68DC7AD32CEA` 的 BlockIo），并安装 `references/Boot-Manager.patch`
  （Qualcomm 电源键 `0x0102` → Confirm）。
- `pack-v4`：改写 `BootShim.bin` ARM64 头（`text_offset=0x0`、`flags=0xa`），输出
  `ramdisk_size=0` 的未压缩 Android Boot Header v4 镜像。
- `verify-v4`：校验 `ANDROID!` magic、`header_version==4`、`ramdisk_size==0`、`+0x38` 处 `ARMd`
  magic、`text_offset==0x0`、`flags==0xa`、FD ≥ 3 MiB、总体 < 96 MiB（`boot_b` 上限）。

### 4.5 上机调试回路

1. **先编 `DEBUG`**（`-r DEBUG`）：`SiliciumPkg` 会自动启用 `FrameBufferSerialPortLib`，把每条
   SEC/DXE/BDS 日志直接打到 `1200×2000` 屏上。
2. **抓 3 秒启动窗口**：`14 Si Project Silicium` Logo 一出现就按**音量加**进
   `BootManagerMenuApp`；菜单里**音量加/减**移动、**短按电源键**确认。
3. **驱动在 `ConnectAll()` 卡住**：在 `SiliciumPkg/Library/BootManagerLib/BootManager.c` 里
   `gBS->ConnectController()` 之前打印每个 handle 的 `DevicePath`，按 `08` 的 handle 级定位法查
   （已证实卡点是 `VenHw(D33F1985-…)` 即 UFS LUN 4）。
4. **验证通过后再编 `RELEASE`**：`BaseSerialPortLibNull` 会摘掉调试文字覆盖层，界面才干净。
5. 看到 Logo 却没有任何自有输出时，按 `references/06-evidence-cases.md` 第一节的分层证明表
   记录"能确认 / 不能确认"，不要用一张负结果同时排除封装、跳转、内存映射和显示。

### 4.6 六个实机坑（浓缩，根因与偏移见 `08`）

1. `gzip` + `text_offset=0x5FC00000` + 5 字节假 ramdisk → 卡联想 Logo、零输出。必须走 `pack-v4`。
2. `EnvDxe.efi` 未打补丁 → `ASSERT AutoGen.c +584: !EFI_ERROR (Status)`（`Not Found`），补 `0x5fbc`。
3. `ClockDxe.efi` 未打补丁 → DXE 复位显示时钟时 IPS 屏整屏白，用 `ClockDxe.patched.efi` 补 `0x3244`。
4. `Display Reserved` 用了 `WRITE_THROUGH_XN` → Kryo 265 当 Write-Back 处理，`SimpleFbDxe` 菜单
   文字留在 cache 里看不见，改 `UNCACHED_UNBUFFERED_XN`。
5. 扫到 UFS LUN 4（`D33F1985-…`）→ 挂完 3 个 FAT 分区后 `ConnectAll` 永久卡死，`HideUfsLun4()`。
6. `BootManagerMenu.c` 未打补丁 → 音量键能动、电源键无反应（`ButtonsDxe` 发 `SCAN_SUSPEND`
   `0x0102` 而非 `\r`），应用 `references/Boot-Manager.patch`。

## 5. 两条线怎么配合

- **先把 Android 保住**：要试 UEFI 之前，按 `03` 确认回滚通道、按 `02` 第 1 节做可复现校验，
  再按 §4.1 只动 `boot_b`。
- **v4 头不是同一个预算**：B 线的 `boot_b` 是未压缩 v4（`ramdisk_size=0`），A 线的 GKI v4
  Recovery 有独立 ramdisk 预算与压缩链（见 `05`）。两者的头字段与限额不要互相当依据。
- **证据方法共用**：UEFI 分层证明（`06` 第一节）、槽位计数含义、以及"`OKAY` 只证明命令返回成功"
  对两条线都成立。

## 6. 目录

```text
SKILL.md                                   本文件：验收层级、门禁、症状路由、B 线流程
README.md                                  安装方式、来源与署名、脚本依赖、版本
references/
  01-formfactor.md                         A：平板形态判定（源码级）、density/dp 公式、横竖屏
  02-image-surgery-avb.md                  A：debugfs 注入 + SELinux 标签 + AVB 重签 + 可复现校验
  03-flash-and-unbrick.md                  A：fastbootd vs 9008、物理分区落点、fh_loader、救砖决策树
  04-flashkit-template.md                  A：一键刷机包目录、编码三坑、脚本骨架、发布与文档
  05-agent-playbook-and-v4-recovery.md     A：GKI v4、原厂控制组、板级预算、压缩链与触控
  06-evidence-cases.md                     A：UEFI 分层证明表 + 小米互联取证（TB331FC 样本）
  07-tb331fc-hardware-memory-map.md        B：平台常量、DDR 内存表、UFS LUN 布局
  08-tb331fc-six-pitfalls-and-fixes.md     B：6 个实机坑的症状、根因（反汇编偏移）与修复
  Boot-Manager.patch                       B：电源键 0x0102 映射为确认键的补丁
  troubleshooting.md                       A：症状 → 层级 → 处置 表（含两个日志假阳性）
scripts/
  inject_file_with_selinux.sh              A：往 ext4 镜像写文件并补 SELinux 标签（带 AVB footer 检测）
  avb_rehash_partition.sh                  A：给分区镜像加 hashtree footer，打印 Root Digest
  rebuild_vbmeta.sh                        A：重建 vbmeta；带 --compare 即可复现校验
  tb331fc_uefi_tool.py                     B：extract-xbl / apply-quirks / pack-v4 / verify-v4
```
