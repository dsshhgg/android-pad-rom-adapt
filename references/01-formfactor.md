# 01 · 平板形态判定与尺度适配

本文覆盖：怎么确认一台移植机"到底认不认自己是平板"、density 怎么算、桌面为什么不跟着变、横竖屏怎么处理。

---

## 1. 形态开关在哪里（源码级依据）

对象：HyperOS 4 / MIUI 的 `com.miui.utils.configs.MiuiConfigs`（在 `MiuiSystemUI.apk` 的 dex 里，smali 可见）。

```java
// ==== 静态初始化 ====
// 1) 平板标志：只看 ro.build.characteristics
IS_PAD = SystemProperties.get("ro.build.characteristics").contains("tablet");

// 2) 折叠/大屏标志：只看一个 persist 属性
IS_FOLD = SystemProperties.getInt("persist.sys.muiltdisplay_type", 0) == 2;

// ==== public static boolean isPadOrFoldLargeScreen(Context c) ====
if (IS_PAD) return true;
if (!IS_FOLD) return false;
return c.getResources().getConfiguration().smallestScreenWidthDp >= 580;  // 0x244
```

**结论 `【源码】`**：

| 想改的东西 | 该改哪里 | 改 device_features 有用吗 |
|---|---|---|
| 让 ROM 认为自己是平板 | `ro.build.characteristics=tablet`（build.prop，只读属性，需重打包或重新刷） | ❌ 无关 |
| 让折叠屏走大屏布局 | `persist.sys.muiltdisplay_type=2` + sw≥580dp | ❌ 无关 |
| 让界面"看起来像平板" | density（见 §2） | ❌ 无关 |

检查当前值：

```bash
adb shell getprop ro.build.characteristics      # 期望含 tablet
adb shell getprop persist.sys.muiltdisplay_type # 期望 2 才是 fold 判定
adb shell wm size; adb shell wm density
adb shell dumpsys window displays | grep 'init='   # init=1200x1920 440dpi base=... 320dpi cur=...
```

### 1.1 为什么"改 is_pad 没用"这条要单独写

`device_features/<device>.xml` 里的 `<bool name="is_pad">true</bool>` 确实被 `miui.util.FeatureParser.getBoolean("is_pad", false)` 读到，`MiuiSystemUI` 里也确实存在 `get is_pad from FeatureParser exception:` 这条日志 —— 但这些**不是**形态开关。`MiuiConfigs.IS_PAD` 完全不看它。

`【实机】` 反例验证：某机 `device_features/TB331FC.xml` 因缺 SELinux 标签而**完全读不到**（`avc denied getattr` → `unlabeled`），补齐标签使之可读、内容含 `is_pad=true`，**界面毫无变化**。而 `ro.build.characteristics=tablet` 一直是 true。

> 教训：看到"配置里有 is_pad 但界面是手机样"就以为找到根因，是本类问题最常见的误判。

---

## 2. 平板形态**长什么样**（先确认是不是真的错）

`【实机】` HyperOS 4 平板形态（1920×1200，320dpi，`characteristics=tablet`）：

### 2.1 通知与控制中心是**左右两块独立面板**

```bash
adb shell cmd statusbar expand-settings        # 控制中心：从右侧滑入的窄面板
adb shell cmd statusbar expand-notifications   # 通知：从左侧滑入的窄面板
adb shell cmd statusbar collapse
```

| | 平板 | 手机 |
|---|---|---|
| 控制中心 | 右侧停靠、宽度约屏宽 1/3、日期+电池在**右上**、无大时钟 | 整屏宽面板、左侧大时钟 |
| 通知 | 左侧停靠、卡片列在左半边 | 与控制中心同一张全屏面板 |
| 两者关系 | **两个独立面板**，分别从两端拉 | 一张面板上下滚动 |

判断口诀：**能同时分别拉出左边通知、右边控制** = 平板形态，正常。

### 2.2 设置是双栏

`【实机】` 320dpi（sw600dp）时，设置变为「左列表 + 右内容」双栏，并出现「平板专区 / 我的设备」等平板条目；440dpi（436dp）时退回单列手机布局。

### 2.3 桌面是"小部件优先 + 悬浮 dock"

`【实机】` 4 列图标 + 大尺寸小部件 + 底部居中的**悬浮圆角 dock**（不是手机那种贴底全宽 dock）。

> 如果这三条都符合，就别再找"手机布局"的开关了 —— 剩下的只是尺度问题。

---

## 3. density：按 dp 算，有明确公式

### 3.1 基本换算

```
dp   = px × 160 / dpi
px   = dp × dpi / 160
```

移植包里 `ro.sf.lcd_density`（有时还有 `persist.miui.density_v2`）是**源设备**的值。搬到分辨率更低的屏幕上，逻辑尺寸会被压成手机级。

`【实机】` 面板 1200×1920（竖屏短边 1200px），ROM 自带 440：

| density | 竖屏逻辑宽 | sw dp | 实测表现 |
|---|---|---|---|
| 440 | 436 dp | 436 | 手机尺度：控件巨大、设置单列 |
| **320** | **600 dp** | **600** | 设置双栏、出现「平板专区」、通知/控制左右分面板成立 |
| 240 | 800 dp | 800 | 更宽松；但注意密度分桶（见 §3.3） |

### 3.2 可复用公式（不依赖源机参数）

```
density_max = 短边像素 × 160 / 600
```

例：1200 px → 320；1440 px → 384；1600 px → 426。

想更"平板"就继续下调，但要同时满足：

```
横屏 dp 宽 = 长边像素 × 160 / density  ≥ 960     # 双栏应用比较舒服的宽度
```

例：1920px 长边 → density ≤ 320。

### 3.3 密度分桶的坑 `【推断】`

MIUI 的平板资源常写成 `res/drawable-sw600dp-xxhdpi/`、`values-sw600dp-xxhdpi` 这类**同时带 sw 和密度桶**的限定符。密度桶分档：160/240/320(xhdpi)/480(xxhdpi)/640(xxxhdpi)。

如果源 ROM 的平板资源只提供在 xxhdpi 桶，而你把 density 压到 320（xhdpi），这些资源**可能匹配不到**，表现为个别图标/间距回退成手机版。所以：**优先取"能让 sw 达标的最大密度"**，而不是一味往小调。

### 3.4 改法

```bash
adb shell wm density 320        # 立即生效，写入 display override，重启保留
adb shell wm density reset      # 恢复
```

永久写死（要重打包 build.prop）：改 `ro.sf.lcd_density` 与 `persist.miui.density_v2` 两处。

---

## 4. 为什么改了 density 桌面纹丝不动

`【实机】` HyperOS 4 的桌面 `MiuiHome` 是 **Flutter** 应用（apk 里只有 `lib/*/libapp.so`，**没有 classes.dex**），实测行为：

| 操作 | 结果 |
|---|---|
| `wm density 440 → 320` | 桌面图标/小部件**像素尺寸和列数完全不变**，只有状态栏字号变小 |
| 追加 `am force-stop com.miui.home`（强制重读配置） | 仍然不变 |
| 追加 `pm clear com.miui.home`（清数据重排） | 仍然不变 |

结论 `【实机】`：该版本的桌面网格**不是**由 density/屏幕 dp 决定的（倾向按像素与固定配置计算），改 density 不会让它变成 6 列。

推论 `【推断】`：
1. 想改桌面列数只能改桌面自身的布局设置（部分机型在"设置 → 桌面"里有布局选项），或换一个支持平板的桌面。
2. 排查布局问题时**不要把桌面当唯一判据** —— 用 §2.1 的左右双面板 + §2.2 的设置双栏来判断形态，那两条才是跟随配置实时变化的。

---

## 5. 横竖屏：自然方向 vs 强制方向

| 概念 | 决定因素 | 能否运行时改 |
|---|---|---|
| 自然方向（natural orientation） | 面板/SurfaceFlinger（`ro.sf.hwrotation` 之类，vendor 属性） | ❌ 需改 vendor build.prop 重刷 |
| 当前方向 | `settings get system user_rotation`（0/1/2/3） | ✅ |
| 是否跟随重力 | `settings get system accelerometer_rotation`（1=跟随） | ✅ |

**锁定横屏**（最省事，且 `/data` 持久化、重启保留）：

```bash
adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 1
```

想恢复正常跟随重力：`adb shell settings put system accelerometer_rotation 1`。

**注意**：自然方向仍是竖屏时，开机动画、锁屏、部分系统组件的"基准方向"仍按竖屏处理；想让整台机器"天生是横屏"，必须改 `ro.sf.hwrotation`（90/270）并重刷 vendor —— 代价是需要重签 vendor 的 AVB 与顶层 vbmeta，风险显著高于改设置。`【推断】` 除非有强需求，不要走这条。

---

## 6. 验证清单（改完 density/方向后跑）

```bash
adb shell getprop ro.build.characteristics                  # tablet
adb shell dumpsys window displays | grep init=              # base 密度是你设的值
adb shell cmd statusbar expand-settings                     # 右侧窄面板
adb shell cmd statusbar expand-notifications                # 左侧窄面板
adb shell cmd statusbar collapse
adb shell am start -a android.settings.SETTINGS             # 设置应为双栏 + 平板专区
adb shell settings get system user_rotation                 # 1 = 横屏
```

三条同时成立（左右双面板 / 设置双栏 / dp 达标）即可判定"平板形态已生效"，剩下的都是观感微调。
