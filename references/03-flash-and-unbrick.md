# 03 · 刷入通道与救砖：fastbootd / 9008 各能干什么

---

## 1. 两条通道的能力边界（先记表）

| 通道 | 进入方式 | 能写什么 | 典型用途 |
|---|---|---|---|
| `fastbootd`（userspace fastboot） | `adb reboot fastboot`（bootloader 里则 `fastboot reboot fastboot`） | **逻辑分区**（super 内的 system/system_ext/product/vendor…）+ 可刷的物理分区 | 日常刷 ROM、刷 vbmeta |
| bootloader fastboot | 关机 + 音量减 + 电源 | 部分物理分区；**关键分区被禁**（abl/xbl 等） | 刷 boot/vbmeta、`fastboot oem edl` |
| `9008 / EDL` | `adb reboot edl`、`fastboot oem edl`、或 音量± 同时插线 | **只按物理扇区写**：物理分区（vbmeta_a、persist、分区表…） | 救命（黑屏、进不去系统与 bootloader） |

判据：

```bash
fastboot getvar is-userspace      # yes = fastbootd；no/空 = bootloader
```

**关键限制 `【实机】`**：`system`/`system_ext`/`product` 是 super 里的**逻辑分区**，没有固定扇区，9008 **写不了**。所以：

```
逻辑分区坏了  →  先把 vbmeta 修好 → 能进 fastbootd → 用 fastboot flash 刷镜像
              ↘  连 fastbootd 都进不去 → 官方整包 9008 线刷（重写 super）→ 再刷自定义镜像
```

---

## 2. 物理分区的 LUN / 扇区从哪来（不要猜）

官方线刷包里的 `rawprogram<N>.xml` 写死了每个分区的落点。`N` 就是 **LUN 号**（`physical_partition_number` 通常等于文件名里的 N）。

```bash
# 在官方包 image 目录里查某分区的落点
grep -H 'label="vbmeta_a"' rawprogram*.xml
grep -H 'label="vbmeta_system_a"' rawprogram*.xml
grep -H 'label="persist"' rawprogram*.xml
```

`【实机】` 实例（UFS，`SECTOR_SIZE_IN_BYTES=4096`）：

| label | LUN | start_sector | 扇区数 | 大小 |
|---|---|---|---|---|
| `vbmeta_a` | 4 | 90294 | 16 | 64 KB |
| `vbmeta_b` | 4 | 240030 | 16 | 64 KB |
| `vbmeta_system_a` | 0 | 3235720 | 16 | 64 KB |
| `vbmeta_system_b` | 0 | 3235736 | 16 | 64 KB |

换算：`start_byte = start_sector × 4096`（XML 里的 `start_byte_hex` 就是它）。

> ⚠ LUN 号写错、扇区算错 = 覆盖别的分区，可能直接变砖。**写之前必须**先用读回（readback）验证一次落点内容。

### 2.1 一条重要经验：官方 rawprogram 里 `filename=""` 的分区，官方刷机永远不写

`【实机】` 某些分区（如 `persist`）在 rawprogram 里是 `filename=""`，官方 QFIL 会**跳过**。如果它坏了（例如整块全零），反复刷官方包永远修不好 —— 必须自己用 fh_loader 单独写一次。同理，读回对比"全零 vs 有内容"是判断这类分区损坏的**决定性判据**。

---

## 3. 9008 写入流程（fh_loader 路线）

### 3.1 进 9008

```bash
# 优先：设备还能开机且有 adb
adb reboot edl

# 备选：在 bootloader
fastboot oem edl

# 兜底：手动（黑屏/进不去）
#   长按电源 15~20 秒强制关机 → 按住「音量加 + 音量减」同时插 USB
```

Windows 上确认端口：

```powershell
Get-CimInstance Win32_PnPEntity |
  Where-Object { $_.Name -match '9008|QDLoader' } |
  ForEach-Object { $_.Name }        # 形如 Qualcomm HS-USB QDLoader 9008 (COM5)
```

### 3.2 先下发 Firehose programmer，再写

`fh_loader` **不能自己下发 programmer**，必须先由 `QSaharaServer` 送进去：

```bat
QSaharaServer.exe -p \\.\COM5 -s 13:prog_firehose_sm6225_ddr.elf
fh_loader.exe --port=\\.\COM5 --sendxml=rawprogram_vbmeta_a.xml --search_path=.\images ^
              --noprompt --noreset --memoryname=ufs --zlpawarehost=1
```

- `13:` 是 Sahara 的 image id（programmer 固定用它）。
- `--memoryname=ufs`：UFS 设备必带；eMMC 用 `emmc`。
- `--noreset`：写完不自动复位（真机上自动复位常常不生效，见 §4）。
- XML 里 `filename` 相对于 `--search_path`。

单个分区的小文件也可以不用 XML：

```bat
fh_loader.exe --port=\\.\COM5 --sendimage=vbmeta_system.img ^
              --start_sector=3235720 --lun=0 --noreset --noprompt --memoryname=ufs
```

### 3.3 写回读校验（可选但推荐）

```bat
fh_loader.exe --port=\\.\COM5 --sendxml=readback.xml --search_path=.\dump --noprompt --noreset --memoryname=ufs
```

读回来的文件和源文件做 sha256/逐字节比较，一致才算写成功。

---

## 4. 卡在 Sahara / 写不进（实战坑）

| 现象 | 含义 | 处置 |
|---|---|---|
| `QSaharaServer` 报 `sahara_rx_data: Unable to read packet header. Only read 0 bytes` | 设备 Sahara 状态机停住了（常在一次失败的传输之后） | **必须物理断电**：长按电源 15~20 秒 → 重进 9008 |
| 发 `RESET_REQ` 收到 `RESET_RSP` 但设备不重启 | `【实机】` reset 请求在真机上不生效 | 同上，物理断电 |
| `fh_loader` 报 `you forgot to send DeviceProgrammer first` | programmer 没下发成功 | 重跑 `QSaharaServer`，看它是否真的成功 |
| `fh_loader` 报 `Failed to open com port` | 端口被占用 / 端口号错 | 关掉 QFIL 等占用程序；重新枚举 |
| 写入报 `Invalid response` / 中途断开 | 线材/USB 口供电不足、传输中断 | 换 USB 口（直连主板后置口）、换数据线、重进 9008 |

> 结论 `【实机】`：**软件复位在这类设备上不可靠，卡住就物理断电**。这是最快的一条路。

---

## 5. 救砖决策树

```
设备什么表现？
├─ 能开机、能进系统 ────────────────→ fastbootd 刷镜像 + vbmeta（正常流程）
├─ 黑屏/无限重启，但能进 bootloader ──→ fastboot 刷 boot/vbmeta；
│                                      逻辑分区坏 → fastboot reboot fastboot 后刷
├─ 连 bootloader 都进不去，只有 9008 ─┬→ 只是 vbmeta 之类物理分区坏 → 9008 单独写回
│                                    └→ 逻辑分区/super 坏 → 官方整包 9008 线刷
└─ 什么都不认、9008 也没有 ──────────→ 电池耗尽/硬件级问题：充电 30 分钟再试；仍无 → 售后
```

救砖时**先修最小集合**：一个 vbmeta 能解决就不要整包刷。整包刷会覆盖 `/data` 之外的全部内容，代价大、时间长、还可能把已经调好的东西冲掉。

---

## 6. 常用只读/诊断命令（救砖前后都用得上）

```bash
adb shell getprop sys.boot_completed
adb shell getprop ro.boot.verifiedbootstate     # orange = 已解锁（正常）
adb shell getprop ro.boot.slot_suffix           # _a / _b
adb shell getprop ro.boot.vbmeta.digest         # 顶层 vbmeta 摘要，刷完常变
adb shell getprop sys.init.updatable_crashing   # 空 = 没有"系统崩溃"弹窗
adb shell wm size; adb shell wm density
adb shell dumpsys window | grep mCurrentFocus
adb shell logcat -d -b crash | grep -c 'FATAL EXCEPTION'
adb shell logcat -b events -d | grep -c avc     # 看是否有新增 SELinux 拒绝
```

`【实机】` 一个容易误判的点：`logcat -d | grep FATAL` 会把 **adbd 自己打印的命令行**也匹配进来（日志里带 `adbd service requested 'shell,...grep FATAL...'`），导致"看起来有崩溃"。要过滤掉：

```bash
adb shell "logcat -d -b crash | grep -A3 'FATAL EXCEPTION' | grep -v adbd"
```
