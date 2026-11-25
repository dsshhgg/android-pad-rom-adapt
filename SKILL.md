---
name: android-pad-rom-adapt
description: '把手机/平板的 HyperOS(澎湃)、MIUI、ColorOS 类 ROM 或 TWRP/Recovery 移植到别的平板后的「AI 排障方法论 + 形态适配 + 镜像/Ramdisk 手术 + 刷机兜底」全流程 skill。用于：移植后界面还是手机布局/控制中心怪、按 dp 定 density、无 root 下改 system/system_ext/product（debugfs + SELinux 标签 + AVB 重签 + 可复现校验）、GKI/Boot Header v4 双 ramdisk 手术与 TWRP 适配（ABL 32 MiB 合并上限、LZ4 legacy 拼接、ELF 依赖审计、VINTF 跨版本兼容、背光/触控固件加载、活体 ADB 热修）、以及 9008/fastbootd 救砖。'
---

# 平板 ROM 移植 · 形态适配、镜像手术与 AI 排障协议

本 skill 是**方法论 + 判据表 + AI 模型执行协议**，不是某台机器的流水账。所有结论都标了证据等级：

- `【实机】` 在本机真实跑过、有原始输出
- `【源码】` 反编译/反汇编看到的确切实现，给出类名、方法或指令地址
- `【推断】` 由前两者推出来，未单独验证
- `【未证】` 没有证据，别当结论用

配套设备专用知识（TB331FC 的分区表、ABL 白名单、recovery 死路等）在 `tb331fc-flash-porting` skill 里，别在这里重复查。

## §0 AI 模型执行协议（如何思考、取证与动工具）

> **给模型看的硬约束**：在执行任何刷机、改镜像或诊断任务时，严格按以下五条工作，禁止凭经验瞎猜或跳步。

1. **五层漏斗定位，先定层再动手**：遇到开机失败/功能异常，先按「**L0 ABL/Fastboot（2~5s 退回）→ L1 Kernel/Initramfs（卡第一屏）→ L2 Init/ELF/SELinux（重进 Fastboot 或服务静默退出）→ L3 VINTF/HAL/Crypto（卡启动图/解密挂死）→ L4 Framework/UI/外设（布局、背光、触控）**」逐层收窄，严禁跨层盲改。
2. **只读探查并行化，一次拿齐上下文**：查症状时把无副作用的只读命令合并执行（如一次 `adb shell` 同时采集 `ps -A`、`lsmod`、`dmesg`、`logcat -b crash`、`getprop`），避免单步轮询浪费上下文。
3. **活体热修优先于全量重编（Live Hot-Patch First）**：只要 `adb` 已在线（哪怕屏幕还黑着或卡在启动图），**禁止每改一行就重新编译整个 ROM/Recovery**。优先在内存中 `adb push` 缺库/配置、`insmod`/`rmmod` 重载模块、`start/stop` 拉起服务、`killall` 重启守护进程，10 秒内验证全部根因后，再一次性固化到离线镜像与 Git 仓库。
4. **刷前静态预检（Pre-flight Gate）+ 槽位红线**：
   - 任何写入前必须确认 `fastboot getvar current-slot` 与目标分区匹配，**绝不触碰未备份的主槽核心引导分区**，且永远在动手前准备好一条命令的原厂回滚路径；
   - 刷入自制 `boot`/`vendor_boot`/`recovery` 前，必须本地脚本核验：`magic`、`header_version`、`kernel_size`、`ramdisk_size`（及与 `vendor_ramdisk` 合并后的总大小）、`os_version`、`signature_size`、AVB footer，以及 ELF 二进制的 `0755` 可执行位。
5. **用工具拿铁证，绝不把推断写成结论**：能用 `avbtool info_image`、`readelf -d`/`pyelftools`、`objdump` 反汇编、`logcat -b events | grep avc` 拿到确定证据的，绝不口头猜测；证伪的结果必须明确记录并更新禁止清单。

## 什么时候用本 skill

| 你的问题 | 去看 |
|---|---|
| 移植完还是"手机布局"，控制中心是个窄条 | §1 + `references/01-formfactor.md` |
| 该把 density 设成多少才像平板 | §2 + `references/01-formfactor.md` |
| 改了密度桌面纹丝不动 | `references/01-formfactor.md` §3（桌面网格按 px 算且落盘缓存） |
| 想改 system/system_ext/product 里的一个文件（无 root） | §3 + `references/02-image-surgery-avb.md` |
| 注入的文件系统读不到 / 报 `unlabeled` | §3 + `references/02-image-surgery-avb.md` §2 |
| 改完镜像要不要重签 vbmeta、怎么验 | §3 + `references/02-image-surgery-avb.md` §3–§4 |
| 9008 能刷什么、fastbootd 能刷什么 | §4 + `references/03-flash-and-unbrick.md` |
| 要做个一键刷机包发出去 | `references/04-flashkit-template.md` |
| GKI v4 / Recovery / TWRP 手术、ABL 限制、ELF/VINTF 排障与 Agent 工作流 | §0 + §6 + `references/05-agent-playbook-and-v4-recovery.md` |
| 出现某症状不知道是哪一层 | `references/troubleshooting.md` |

## §1 先搞清楚"手机布局"到底是什么

**这一步 90% 的人会诊断错。** 常见误判：以为 `device_features/*.xml` 里 `is_pad` 没生效，或者以为改 density 就能切形态。

【源码】真正决定 MIUI/HyperOS 平板形态的是 `com.miui.utils.configs.MiuiConfigs`：

```java
// MiuiConfigs 静态初始化
IS_PAD = SystemProperties.get("ro.build.characteristics").contains("tablet");
IS_FOLD = SystemProperties.getInt("persist.sys.muiltdisplay_type", 0) == 2;

// isPadOrFoldLargeScreen(Context)
return IS_PAD || (IS_FOLD && config.smallestScreenWidthDp >= 580);  // 0x244 = 580
```

由此得到三条硬结论：

1. **`is_pad` 与 device_features 无关**（`FeatureParser` 那条路另有用途）。`device_features/<机型>.xml` 里的 `is_pad=true` 改不改，都不影响 `MIUI.IS_PAD`。别在这上面耗时间。
2. 只要 `ro.build.characteristics` 里含 `tablet`，`IS_PAD` 就恒为 true —— **形态开关本来就是打开的**。
3. 那"看着像手机"是怎么回事？**因为澎湃平板的形态长这样**，见下。

【实机】HyperOS 4 平板（`ro.build.characteristics=tablet`、横屏 1920×1200@320dpi）真实表现：

| 观测 | 平板形态 | 手机形态（对照） |
|---|---|---|
| `cmd statusbar expand-settings` | **右侧停靠的窄面板**，日期/电池在右上角 | 整屏宽的下拉面板，左侧大时钟 |
| `cmd statusbar expand-notifications` | **左侧停靠的窄面板**，时钟在左上 | 与上者同一张全屏面板，上下滚动 |
| 设置 | **左列表 + 右内容双栏**，出现「平板专区」 | 单列列表，逐级下钻 |
| 桌面 | 小部件优先 + 底部悬浮 dock | 4 列图标 + 全宽 dock |

> 判据一句话：**能不能同时拉出"左边通知面板 + 右边控制面板"**。能，就是平板形态，别再找开关了。
> 上面两条 `cmd statusbar` 命令是最快的验证手段，两秒钟出结果。

真正需要修的，通常是**尺度**：见 §2。

## §2 density 怎么定：按 dp 算，不按"看起来差不多"调

基本换算（`dp = px × 160 / dpi`）。移植包里 `ro.sf.lcd_density` 是**源设备**的值，直接搬到分辨率更低的屏幕上就会把逻辑尺寸压成手机级。

【实机】面板 1200×1920、源 ROM 带 `ro.sf.lcd_density=440`：

| density | 逻辑宽度（竖屏） | 后果 |
|---|---|---|
| 440（ROM 默认） | 436 dp | 手机尺度，控件巨大，一切"像手机" |
| **320** | **600 dp** | 恰好平板门槛 sw600dp，设置变双栏、出现「平板专区」 |
| 240 | 800 dp | 更宽松，但部分 MIUI 平板资源按密度分桶，可能取不到 |

**可复用规则**（不依赖源设备参数）：

```
density_max = 屏幕短边像素 × 160 / 600        # 要 sw≥600dp 就必须 ≤ 这个值
```

1200 px → 上限 320。想要更"平板"就往下调，但**别低于源 ROM 的密度分档**（MIUI 的 `-sw600dp-xxhdpi` 这类资源同时带 `sw` 和**密度桶**限定，密度跑到 xhdpi 以下可能整套平板 drawable 匹配不到）。

横屏校验：1920×1200 @320dpi = 960×600dp，正好等价于常见 12 寸平板（2560×1600 @440dpi ≈ 930×581dp）的逻辑尺度。

**做事顺序**：先把 density 写到"短边×160/600"并重启界面 → 看设置是否双栏、通知/控制是否左右分面板 → 再决定要不要微调。不要一边改 density 一边改别的变量。

## §3 镜像手术：在没有 root 的解锁机上改系统分区

适用前提：BL 已解锁、`vbmeta` 链能自签（见 `references/02-image-surgery-avb.md`）。核心是四步闭环：

```
① 数据镜像提取   head -c <data_size> part.img > part_data.img      # 去掉 AVB footer
② 改内容         debugfs -w -R 'write ...'                          # 或 rm/write 组合
③ 补 SELinux 标签 debugfs -w -R 'ea_set <file> security.selinux u:object_r:system_file:s0'
④ 重算校验链     e2fsck -fy → avbtool add_hashtree_footer → make_vbmeta_image
```

三个必须记住的坑：

1. **debugfs 写进去的文件没有 `security.selinux` xattr**，运行时上下文是 `unlabeled`，被 SELinux 一律拒绝。**判据**：`ls -l` 显示 `-?????????  ? ? ?` 就是没标签（stat 都被拒了）。
2. 表现不是报错而是**功能莫名缺失**：类加载失败 `NoClassDefFoundError`、配置读取抛异常走兜底默认值、AVC 日志里 `avc: denied { getattr } ... tcontext=u:object_r:unlabeled:s0`。查问题先 `logcat -b events | grep avc`。
3. **改任何分区都要同步重签 vbmeta**：哈希树在 `vbmeta_system`（或对应 vbmeta）里，只刷镜像不刷 vbmeta 会因校验不匹配起不来。

**动手前先做"可复现校验"**（这一步能救命）：

```
用「当前已刷入的那套镜像」重建一次 vbmeta，与「当前已刷入的 vbmeta 文件」比 sha256
→ 逐字节一致，说明你掌握的参数（salt/算法/key/padding/flags/rollback_index/描述符顺序）完全正确
→ 这时再改镜像重签，出问题才能归因；不一致就先查参数，别往下走
```

细节（含 avbtool 完整命令、salt/描述符顺序、GKI 与 FEC 注意点）见 `references/02-image-surgery-avb.md`。

## §4 刷入通道：fastbootd 与 9008 各管一段

| 通道 | 能写 | 不能写 | 何时用 |
|---|---|---|---|
| `adb reboot fastboot` → fastbootd | **逻辑分区**（system/system_ext/product/vendor…）与物理分区 | 关键分区（abl/xbl 等，bootloader 层禁刷） | 日常刷 ROM |
| 9008 / EDL（fh_loader） | **物理分区**（按 LUN + start_sector 寻址） | **逻辑分区**（在 super 里，无固定扇区） | 救砖、写 vbmeta / persist / 分区表 |

推论：

- `system`/`system_ext`/`product` 坏了 → 9008 **救不了**，必须先把 vbmeta 修好让设备能进 fastbootd，再走 fastbootd 刷镜像；两条都不行就只能官方整包 9008。
- 物理分区的 LUN/扇区**不要猜**：官方线刷包的 `rawprogram<N>.xml` 里写死了 `physical_partition_number` 与 `start_sector`，直接读它。
- 镜像与 vbmeta **必须成对刷**、成对回滚。

9008 实操坑（Sahara 挂起、programmer 下发顺序、复位不生效）见 `references/03-flash-and-unbrick.md`。
要做一键刷机包见 `references/04-flashkit-template.md`。

## §5 纪律（写给自己和后来人）

1. **一次只改一个变量**。同一轮里既改 density 又改 device_features 又刷镜像，出问题无法归因。
2. **证伪要写下来**。"我以为 X 是原因，实测不是" 比 "X 是原因" 更有价值；本 skill 的禁止清单就是这么来的。
3. **区分三层证据**：行为观测（能开机/能拉到双面板）≠ 反汇编证据（看到 `IS_PAD` 的赋值语句）≠ 推断（"所以是某机制"）。写作时标清楚，别混。
4. **改前必备份、改后必验**：备份到独立目录 + 记录 sha256；改完跑一遍验证清单（`references/troubleshooting.md` 末尾）。
5. **别把"能跑"当"懂了"**：本 skill 里 `【实机】` 的结论都附了可复现路径，复现不了就降级成 `【推断】`。

## §6 常用诊断与手术工具箱

| 场景 | 首选工具 / 命令 | 解决什么问题 |
|---|---|---|
| AVB 校验链核查与重签 | `python3 avbtool.py info_image` / `add_hash_footer` / `make_vbmeta_image` | 核对原厂 footer 算法/分区大小、做逐字节可复现校验 |
| 无 root 离线改 ext4 | `debugfs -w -R 'write ...'` + `ea_set ... security.selinux` + `e2fsck -fy` | 离线注入文件并补 SELinux xattr，避免 `unlabeled` |
| Boot/Recovery v4 镜像解剖 | Python `struct` 解析前 4096B + `cpio -o -H newc -R 0:0` + `lz4 -l -9` | 秒级校验/重打包纯 ramdisk，对齐原厂头字段与压缩格式 |
| ELF 动态依赖全量审计 | `readelf -d` / Python `pyelftools` 递归扫 `DT_NEEDED` | 移植 HAL/加密服务前一次性找齐缺失的 `.so`（含 `/apex` VNDK） |
| ABL / Bootloader 逆向取证 | `aarch64-linux-gnu-objdump` + ADRP/ADD 字符串交叉引用 | 直接读出高通 `LinuxLoader.efi` 的硬编码分支与缓冲区上限 |
| 运行时分层取证 | `logcat -b crash`、`logcat -b events \| grep avc`、`dmesg`、`ps -A` | 区分链接失败、SELinux 拒绝、VINTF 解析报错与硬件驱动未加载 |

> 跨平台实操铁律：Windows PowerShell 调 WSL 时**不要写多层引号嵌套的单行脚本**，复杂逻辑一律落盘 `.py` 再执行；WSL `/tmp` 会随自动休眠清空，持久化工作目录请放 `~/`；在 Windows NTFS 上用 Git 提交 Linux ELF 二进制必须执行 `git update-index --chmod=+x`。

## 禁止清单（已被实证推翻，别再试）

- ❌ 靠改 `device_features/*.xml` 的 `is_pad` 来切平板形态 —— 决定权在 `ro.build.characteristics`。
- ❌ 把 `ro.sf.lcd_density` 按"看着舒服"调 —— 按 §2 的 dp 公式算。
- ❌ 只改 density 就指望 Flutter 桌面重排 —— 桌面网格落盘缓存，改完要么重启进程，要么可能根本不重算。
- ❌ debugfs 写文件后不做 `ea_set` —— 99% 的"文件明明在却读不到/行为不变"都是这个。
- ❌ 只刷镜像不刷 vbmeta（或反过来） —— 校验链断裂。
- ❌ 在未确认参数可复现之前就改镜像 —— 出问题会怀疑到所有变量上。
- ❌ 用 9008 试图写 `system`/`product` 这类逻辑分区 —— 它没有固定扇区。
- ❌ 用软件 RESET_REQ 想让卡在 Sahara 的设备重启 —— 真机上不生效，必须物理断电。
- ❌ 在 `vendor_ramdisk` 为 LZ4 legacy 的 GKI 设备上把 `recovery`/`init_boot` ramdisk 压成 gzip 或 zstd —— 内核只解第一层压缩格式，第二段会被静默丢弃导致卡第一屏。
- ❌ 用普通用户 `cpio -o` 不带 `-R 0:0` 打包 ramdisk，或盲目对 `linker64`/`libc`/`init` 执行 `strip` —— 会导致 `init` 崩溃并触发 `reboot,bootloader`。
- ❌ ADB 已经在线却为改一行 `.rc` 或补一个 `.so` 等 40 分钟全量重编 —— 先内存热修验证完再一次性固化。
- ❌ 在 GitHub Actions 推送新 commit 后点旧记录里的「Re-run all jobs」—— Re-run 会锁定旧 commit，必须点新的「Run workflow」。
