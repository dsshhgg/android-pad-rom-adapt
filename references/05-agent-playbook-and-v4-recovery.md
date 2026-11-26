# 05 · GKI v4 Recovery 排障与验证

## 一、先证明走的是 Recovery 路径

同槽先用原厂镜像和同一触发方法做控制组，记录镜像哈希、启动指令、USB 枚举、首个 Recovery 可识别日志与回原系统结果。`adb devices` 有设备不等于 shell 可用，更不等于自制 UI 已启动。品牌 Logo 和 USB 静默都不能单独区分引导器拒绝、内核挂起、init 失败或没有打包 adbd。

【实机 · TB331FC】从运行中的 Android 用 `adb reboot recovery` 可进原厂 Recovery；此前仅凭 `fastboot reboot-recovery` 的回落结果不能判断镜像成败。这是本机观察，不推广到所有机型。

## 二、分别核对 v4 镜像、压缩链、内存预算

- 按 v4 结构解析：`kernel_size` 在 `+0x08`，`ramdisk_size` 在 `+0x0c`，`header_size` 在 `+0x14`，版本在 `+0x28`，`signature_size` 在 `+0x62c`。不要把 v1 与 v4 同偏移字段混用。v4 `boot_signature` 和 AVB footer 不是一回事；不能把保留旧 footer 当作签名仍有效。
- 【实机/源码 · TB331FC】原厂独立 Recovery 是 `kernel_size=0` 的 v4 镜像，ramdisk 从 `0x1000` 起；仍使用活动槽 boot 中的内核。不能在这种 Recovery 文件里寻找内核入口来加探针。
- 【源码 · TB331FC 已审计配置】Recovery ramdisk 单项上限 `31,707,004 B`；另有总量限制 `89,120,768 − kernel image_size`（一次基线为 `45,408,256 B`），需按实际组成与该固件的检查逻辑核算。不要额外从**单项**配额扣 `vendor_ramdisk` 或 `init_boot`，也不要把本机数字套给其他 ABL。分区容量另算。
- 【实机】已验证的 TB331FC OrangeFox slim 样本：压缩 ramdisk `30,047,584 B`，LZ4 legacy（`02 21 4c 18`），进入 Recovery 约 23.6 秒，启动日志识别 OrangeFox；即使 `ro.orangefox.version` 为空也能通过启动日志和界面确认。该结果不证明解密、触控等功能已修复。
- 【源码】曾在该设备内核配置读到 `CONFIG_RD_GZIP/LZ4/ZSTD=y`。这不证明任意拼接顺序能启动；反过来，失效触发器下的结果也不能证明“zstd 必挂”。要测压缩格式，确保**解压后 cpio 字节相同**、触发方式相同、读回一致，并保留原厂控制组。LZ4 legacy 是该机已验证的基线，而非通用限制。

重打包后重新从最终镜像解出 cpio，核对属主、权限、符号链接、`/init`、adbd 及动态依赖是否实际存在。清理体积时列出功能取舍（例如 FBE 解密、fastbootd、MTP），不要把仅用于确认启动的裁剪镜像称为全功能版。不要盲目 strip `init`、`linker64`、`libc`。

## 三、用户态、触控与背光

- 拿 `/tmp/recovery.log`、`dmesg`、crash buffer 和实际进程输出；先保存，再重启。ELF 缺库同时查 `DT_NEEDED`、链接命名空间、APEX/VNDK 和运行时 `dlopen`；静态依赖清单不覆盖后两者。VINTF 要用该版本实际解析错误定位，不按 Android 大版本盲目降级 manifest。
- 触控分开看 **模块/固件加载 → evdev 节点 → 实际按下与抬手事件 → UI 坐标与动作**。固件找不到的日志和固件不匹配是不同故障。对比同版本原厂模块/固件的哈希及运行时实际加载路径。只在确认是同一会话、同一操作时比较事件流。
- 【实机 · TB331FC】Himax 手指节点只报 `ABS_MT_*`；笔节点另有 `ABS_X/Y`。原厂 Android 的手指节点同样是 MT，OF 已抓到手指的完整事件流；故不能凭缺 `ABS_X/Y` 说驱动坏了。继续核对当前 OF 版本的坐标转换、旋转、slot 状态及松手条件：`mask & 0x03` 接受任一轴，不等于要求两轴同帧；如果松手分支本来在坐标判据前，不要声称重排修了它。用保存的帧回放，覆盖零压力、tracking ID 结束、单轴更新和多触点，再在真机试轻点、横/竖拖、松手后再次点击及笔/鼠标回归。
- 背光先对照真实设备节点与 `max_brightness`，再判定是路径错、驱动未初始化，还是休眠/唤醒状态。两个节点同时存在不能证明其中一个可控制面板。

## 四、构建与回滚

- 先做只读基线；获准变更后，只验证可恢复的最小改动。热修成功只代表本次运行时有效，必须再从最终包复验文件与行为。
- GitHub Actions 推新 commit 后应启动对应 revision 的新 run，不能靠重跑旧 run 更新源码。核对 workflow 实际 checkout 的 commit、关键代码分支、最终产物哈希和尺寸；字符串自检不是功能测试。
- Windows 采集日志时显式指定编码；adb/fastboot 的 stderr 常含正常状态，区分实际退出码与 PowerShell 包装异常。保留原始日志，哈希只覆盖二进制数据流。

返回 [主入口](../SKILL.md) · [证据判读案例](06-evidence-cases.md)
