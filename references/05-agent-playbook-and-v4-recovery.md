# 05 · AI 排障工作流与 GKI v4 / Recovery 镜像手术

本文沉淀一套面向 AI Agent（也适用于人类开发者）的**底层排障思维模型、实战工具链**，以及在高通 Android 13/14 GKI（Boot Header v4 + 独立 `recovery_a/b`）平板上做 Recovery / TWRP 适配时经实机与反汇编验证的硬判据。

---

## 一、五层漏斗排障法（先定层，再动手）

刷入修改后的镜像若启动异常，按耗时和外在表现**先定层**：

| 层级 | 典型现象 | 首选取证工具 | 常见根因 |
|---|---|---|---|
| **L0 · ABL / Bootloader** | 2~5 秒直接退回 Fastboot（不进内核） | 对比原厂镜像头（Python `struct`）+ `avbtool info_image` + `objdump` 反汇编 `LinuxLoader.efi` | 合并 ramdisk 超上限、v4 `signature_size`/`os_version` 不匹配、AVB footer 异常 |
| **L1 · Kernel / Initramfs** | 卡第一屏品牌 Logo，无 ADB 也无 Fastboot | 查内核 `CONFIG_RD_*`、核对 `vendor_ramdisk` 与第二段 ramdisk 压缩格式 | 双 ramdisk 压缩格式不一致导致内核丢弃第二段、找不到 `/init` |
| **L2 · Init / ELF / SELinux** | 第一屏停留 10s+ 后闪退回 Fastboot，或服务反复退出 | `adb shell dmesg`、`logcat -b crash`、直接命令行手跑目标二进制看 `CANNOT LINK EXECUTABLE` | cpio 文件属主非 `0:0`、二进制丢 `+x`、盲目 strip 核心库、缺 `DT_NEEDED` `.so` |
| **L3 · VINTF / HAL / Crypto** | 已出图形启动图（Splash）但永久卡死 | `tail /tmp/recovery.log` + `logcat -d \| grep -iE 'vintf\|keystore\|keymint\|qsee'` | `libvintf` 版本拒读高版本 `manifest.xml`、缺框架 manifest、`qseecomd` 缺运行时 `dlopen` 库 |
| **L4 · Framework / UI / 外设** | 已进主界面，但无触控、息屏后按电源键不亮、画面倒置 | `dmesg \| grep -iE 'touch\|firmware\|backlight'`、`cat /proc/bus/input/devices`、`ls /sys/class/backlight/` | 触控固件未放 `/lib/firmware/`、绑错假背光节点、缺 180° 旋转配置 |

---

## 二、活体热修优先原则（Live Hot-Patch First）

`【实机】` 只要 `adb devices` 已出现设备（哪怕屏幕黑着或卡在启动图），**不要每改一行配置就重新全量编译 30~45 分钟**：

1. **直接手跑崩溃服务看报错**：
   ```bash
   adb shell "LD_LIBRARY_PATH=/vendor/lib64:/vendor/lib64/hw:/system/lib64 /vendor/bin/qseecomd"
   ```
   缺库会当场打印 `CANNOT LINK EXECUTABLE ... library "xxx.so" not found`，1 秒定位。
2. **就地取材免重启**：在 Recovery 中如果 `super` 动态分区已映射到 `/dev/block/mapper/`，可直接只读挂载 `vendor_a` / `system_a` 把缺的 `.so` 或 `manifest.xml` 拷进内存目录验证，再 `start <service>` + `killall recovery` 实时观察结果。
3. **验证闭环后再一次性固化**：确认界面、触控、背光、服务全部就绪后，把内存里验证过的文件一次性拉回设备树并离线重打包，最后同步推送到 Git 仓库。

---

## 三、GKI Boot Header v4 / 双 Ramdisk 手术铁律

### 3.1 ABL 合并 Ramdisk 硬上限 `【源码】【实机】`

高通 ABL（`LinuxLoader.efi`）引导 Recovery 时，会把 `vendor_boot` 里的 `vendor_ramdisk`、`recovery` 里的 ramdisk 以及 `bootconfig` 拼到同一块固定内存区间再做减法比较：

```text
total = recovery_ramdisk_size + vendor_ramdisk_size + bootconfig_size
必须满足：total <= (TagsAddr - RamdiskLoadAddr)   # SM6225/bengal 实测为 32 MiB
```

超出上限时 ABL 打印 `Error: Ramdisk size is over the limit` 并直接返回 `EFI_BUFFER_TOO_SMALL` 退回 Fastboot。
- **如何确认本机精确上限**：用 `aarch64-linux-gnu-objdump` 反汇编 `LinuxLoader.efi` 中引用 `Error: Ramdisk size is over the limit` 字符串的 `ADRP+ADD` 上下文即可看到确切比较逻辑，不用猜。
- **工程做法**：在打包脚本末尾强制加字节级断言 `assert recovery_ramdisk + vendor_ramdisk + bootconfig < 32 MiB`。

### 3.2 双 Ramdisk 拼接必须保持同为 LZ4 legacy `【实机】`

当 `vendor_boot` 内的 `vendor_ramdisk00` 使用 **LZ4 legacy（魔数 `02 21 4c 18`，对应 `lz4 -l`）** 压缩时：
- 把第二段 `recovery`（或 `init_boot`）ramdisk 压成 `gzip` 或 `zstd` 虽然能过 ABL 体积校验，但高通 5.15 内核在拼接解压时**只解第一层压缩格式**，后续异构压缩段会被丢弃 → 找不到 `/init` → 卡第一屏。
- **正确做法**：第二段 ramdisk 也必须用 **`lz4 -l -9`** 压成纯 LZ4 legacy，并通过精简非必要大文件（如 `update_engine_sideload`、`fastbootd`、多余语言包、UBSan 运行时）把压缩体积压进剩余配额。

### 3.3 对齐原厂 v4 镜像头与 AVB Footer `【实机】`

部分高通 ABL 对 AOSP 默认附加的 v4 `boot_signature`（4096B）或 `os_version` 敏感。最稳妥的打包方式是先用 `avbtool.py info_image` + Python `struct` 读出原厂 `recovery.img` 的头字段，然后逐字段对齐：
- `header_version = 4`、`header_size = 1584`、`kernel_size = 0`、`os_version = 0`、`signature_size = 0`
- 用原厂相同的分区大小与 `Algorithm: NONE` 补回 hash footer：
  ```bash
  python3 avbtool.py add_hash_footer --image recovery.img \
    --partition_size <stock_image_size> --partition_name recovery --algorithm NONE
  ```

### 3.4 离线打包 cpio 的两个隐形炸弹 `【实机】`

1. **文件属主必须是 `root:root`**：在 WSL/Linux 普通用户下解包再重打包时，必须用 `cpio -o -H newc -R 0:0`，否则 `init` / `sepolicy` 归属 uid 1000 极易触发启动异常。
2. **禁止盲目 `strip` 系统核心 ELF**：不要对 `linker64`、`libc.so`、`init` 做批量 `strip --strip-unneeded`，会导致 `init` 崩溃并触发 `reboot,bootloader`。

---

## 四、ELF 依赖、VINTF 跨版本与外设排障

### 4.1 递归审计 ELF 依赖（含 VNDK 与 `dlopen`）`【实机】`

从 `/vendor` 移植加密或硬件服务到 Recovery 时，用 `readelf -d` 或 Python `pyelftools` 递归扫描 `DT_NEEDED`：
- **注意 APEX VNDK**：Android 13/14 的 KeyMint V2 服务依赖 `android.hardware.security.keymint-V2-ndk.so`，它不在 `/vendor/lib64` 也不在 `/system/lib64`，而在 `/apex/com.android.vndk.v33/lib64/`。
- **注意运行时 `dlopen` 库**：`readelf -d` 看不到 `dlopen` 动态加载的库（如 `qseecomd` 运行时按顺序 `dlopen` `librpmb.so`、`libgpt.so`、`libdrmfs.so`），这类缺失要通过手跑二进制或 `logcat` 一次性补齐。

### 4.2 Android 13/14 迁移到 Recovery 12.1 的 VINTF 兼容 `【实机】`

- TWRP 12.1 内置的 `libvintf@4.0` 无法解析 Android 13/14 的 `<manifest version="5.0" target-level="7">`，会导致 `keystore2` 直接 `SIGSEGV`（`Unrecognized manifest.version 5.0`），进而让 TWRP 永久卡在启动图等待 `IKeystoreService/default`。
- **修复**：提供精简的 `version="4.0"` `/vendor/etc/vintf/manifest.xml`（并避免与 `manifest/` 子目录重复声明同一 HAL），同时补上声明 `android.system.keystore2` 的 `/system/etc/vintf/manifest.xml`。

### 4.3 触控固件路径与真假背光节点 `【实机】`

- **触控驱动加载了但无触摸**：查 `dmesg | grep firmware`。若报 `Direct firmware load for <fw>.bin failed with error -2`，是因为内核 `request_firmware` 在 Recovery 无完整 ueventd 时直读 **`/lib/firmware/`** 而非 `/vendor/firmware/`，把固件放入 `/lib/firmware/` 即可。
- **息屏后按电源键无法点亮**：查 `ls -la /sys/class/backlight/`。部分平板存在两个节点（例如假节点 `panel0-backlight` 上限 255，以及真正驱动 KTZ8866 芯片的 `bkl-bl` 上限 4095）。往真节点写亮度立刻能点亮，把 `TW_BRIGHTNESS_PATH` 与 `TW_MAX_BRIGHTNESS` 指向真节点即可恢复电源键息屏/亮屏。

---

## 五、Windows + WSL + 云端编译防踩坑清单

- **PowerShell 嵌套引号**：不要写 `pwsh -> wsl -> bash -c -> python3 -c` 多层转义命令，超过 2 行的逻辑直接写 `.py` 文件再执行。
- **WSL `/tmp` 易失**：WSL 空闲休眠后会重置 `/tmp`，解包和镜像工作目录一律放 `~/` 下。
- **Windows NTFS 丢执行权限**：在 Windows 下用 Git 提交 Linux 可执行文件（如 `qseecomd`、HAL 服务）必须显式执行 `git update-index --chmod=+x <file>`，并在 CI workflow 里再兜底 `chmod +x`。
- **GitHub Actions 重跑陷阱**：推送修复 commit 后必须点左侧 workflow 里的 **「Run workflow」**，不要点旧失败记录里的 **「Re-run all jobs」**（后者会锁定旧 commit）。
