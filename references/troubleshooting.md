# 排障：症状 → 层级 → 处置

先定层，再动手。**别把"看起来像"当成"就是"** —— 每一行都给了判据。

---

## A. 形态 / 布局类

| 症状 | 先查（判据） | 结论与处置 |
|---|---|---|
| "还是手机布局" | `cmd statusbar expand-settings` 是否右侧窄面板 + `expand-notifications` 是否左侧面板 | 两边都能分别拉出 = **已是平板形态**，不是 bug；剩下的只是 density 尺度 |
| 控制中心是个窄条、看着空旷 | 同上 + `wm density` | 平板形态下本来就从侧面停靠；若 dp 太小（短边×160/dpi < 600）改 density |
| 设置是单列手机样式 | `dumpsys window displays \| grep init=` 算 dp | dp<600 → `wm density` 调到 `短边px×160/600` 以内 |
| 改了 density，桌面列数不变 | 对比改前改后桌面截图 | 桌面（Flutter）网格不随 density 变，属正常；用设置/双面板判断形态 |
| 想切平板开关，找不到 | `getprop ro.build.characteristics` | 含 `tablet` 即为平板，开关在 build.prop，跟 device_features 无关 |
| 竖屏/横屏不对 | `settings get system user_rotation / accelerometer_rotation` | 锁横屏：`accelerometer_rotation=0`,`user_rotation=1` |

---

## B. 注入文件不生效类（最常见的一类"玄学"）

统一判据：**文件在、内容对、行为不变** → 99% 是 SELinux 标签或类加载/权限。

| 症状 | 判据 | 处置 |
|---|---|---|
| 文件读不到 / `ls -l` 显示 `-?????????` | `logcat -b events \| grep avc` 出现 `tcontext=u:object_r:unlabeled:s0` | 重做镜像：`debugfs -w -R 'ea_set <file> security.selinux u:object_r:system_file:s0'` |
| `NoClassDefFoundError`（jar/dex 明明在） | 同上 avc 拒绝 + `ClassLoaderContext ... size mismatch` | 标签补上 + 检查 `etc/permissions/*.xml` 里的 library 声明齐全 |
| 配置读到默认值 / 日志里有 `... from Parser exception` | 异常被 catch 兜底 | 文件不可读（标签）或格式/编码不对（如 UTF-16 拿给按 UTF-8 解析的解析器） |
| 报 "shared library size mismatch, Expected=N, found=0" | 某 `<library>` 声明的文件不存在/不可读 | 补齐文件 **或** 补权限 xml；否则整个列表被丢弃 |
| 改完被 OTA/重启覆盖 | 分区只读 | 正常现象，需要重刷镜像 |

> 第二个常见根因：**编码**。MIUI/HyperOS 的 `device_features/*.xml` 是 UTF-8；若你塞了一个 UTF-16 的同名文件（例如从别家固件拷来的），解析器读不出内容但不一定报错，行为表现为"配置不生效"。

---

## C. 刷机 / 启动类

| 症状 | 判据 | 处置 |
|---|---|---|
| 刷完卡开机 / 无限重启 | 刷前是否做过"可复现校验" | 成对回滚（镜像 + vbmeta）先恢复；再核对 flags/salt/描述符顺序 |
| `fastboot flash system ...` 报 `unknown partition` | `fastboot getvar is-userspace` | 在 bootloader 而非 fastbootd；`fastboot reboot fastboot` |
| 9008 写不进去 / Sahara 读不到包 | `QSaharaServer` 输出 | 物理断电 15-20 秒重进 9008；先确认 programmer 下发成功 |
| 9008 复位请求没反应 | — | 真机不生效，物理断电 |
| 逻辑分区坏了但 9008 刷不了 | 分区是否在 super | 先修 vbmeta 进 fastbootd；否则官方整包 |
| 开机弹「Android 系统 · 内部出现问题」 | `getprop sys.init.updatable_crashing`（空则是一次性） | 多为某个 updatable 分区服务崩过一次（如 adbd 首连崩）。按确定即可；要彻底不弹：`settings put global hide_error_dialogs 1` |
| 桌面/系统 UI 反复重启 | `logcat -b crash` 有重复 FATAL | 看堆栈定位组件；临时可在 init rc 里 `stop` 掉崩溃服务，但要在文档里标明这是权宜 |
| 刷自制 Recovery 后回 Fastboot | 用可验证的原厂控制组确认触发；读取 v4 头、读回哈希和板级预算 | 启动路径、镜像格式、单项/总量限额都要分别核对，退回时间不能单独定位；见 [Recovery 专项](05-agent-playbook-and-v4-recovery.md) |
| Recovery 卡第一屏（无 ADB/无 Fastboot） | 核对最终镜像的压缩格式、`/init`、adbd 及依赖；对比已验证启动的样本 | LZ4 legacy 是 TB331FC 的实测基线，不代表 gzip/zstd 必挂，也不能凭无 ADB 断言镜像没执行。 |
| UEFI 只有 Logo 或 retry 减少 | 用同次启动的入口标记、USB 时间线与槽位读数交叉分析 | retry 只辅助确认槽位尝试；无色带不证明未交接。见 [证据判读](06-evidence-cases.md)。 |
| 卡 Recovery 启动图（ADB 已通但进不去主菜单） | `logcat -d \| grep -iE 'keystore\|vintf\|CANNOT LINK'` | `【实机】` 多为 `keystore2` 因 `libvintf@4.0` 拒读 `manifest version="5.0"` 崩溃，或 `qseecomd` 缺 `.so`；先 ADB 热修验证再打包 |
| 进了 Recovery 但无触控 / 息屏后按电源键不亮 | `dmesg \| grep -iE 'firmware\|backlight'` + `ls /sys/class/backlight/` | `【实机】` 触控固件放 `/lib/firmware/` 供内核直读；背光路径绑到真实硬件节点（如 `bkl-bl` 而非 `panel0-backlight`） |

---

## D. 日志分析的两个假阳性

| 假象 | 原因 | 正确做法 |
|---|---|---|
| `logcat \| grep FATAL` 显示有崩溃 | adbd 会把它收到的命令原文打进 main 日志，命令里带 "FATAL" 就被匹配 | `logcat -d -b crash \| grep -A3 'FATAL EXCEPTION' \| grep -v adbd` |
| `logcat -d \| grep <filename>` 显示"有记录" | 同上，adbd 回显命令行 | 只在 `-b crash` / 结构化日志里找证据 |

---

## E. 收尾验证清单（每次改动后跑一遍）

```bash
adb shell getprop sys.boot_completed                  # 1
adb shell getprop ro.boot.verifiedbootstate           # orange（解锁机正常）
adb shell getprop sys.init.updatable_crashing         # 空
adb shell "logcat -b crash | grep -A3 'FATAL EXCEPTION' | grep -v adbd | wc -l"   # 0
adb shell "logcat -b events -d | grep -c avc"         # 与改前相比无新增（尤其无 unlabeled）
adb shell dumpsys window | grep mCurrentFocus         # 是桌面/预期界面
adb shell wm size; adb shell wm density               # 与预期一致
```

形态相关再看三条：

```bash
adb shell cmd statusbar expand-settings      # 右侧面板
adb shell cmd statusbar expand-notifications # 左侧面板
adb shell cmd statusbar collapse
```

---

## F. 记录纪律

- 每次实验写清：**改了什么 → 期望什么 → 实际什么 → 结论**。
- 证伪也要落盘。`【实机】我以为是 A，实测不是` 比 `A 是原因` 信息量更大。
- 三层证据分开写：**行为观测** / **源码证据（类名+方法）** / **推断**。不要把推断写成结论。
