# TB331FC Hardware & Memory Map Reference

Verified against **Lenovo Xiaoxin Pad 2024 (`TB331FC` / `p255`)** stock `xbl.elf` (`uefiplat.cfg`) and live Android Device Tree (`CANONICAL_383_dma.dts`).
> 本文属合并 skill `android-pad-rom-uefi` 的 B 线（TB331FC UEFI）。目录与构建流程见 [主入口](../SKILL.md) §4；
> 实机坑与修复详见 [六个实机坑](08-tb331fc-six-pitfalls-and-fixes.md)。

## 1. Platform Constants (`tb331fc.dsc` & `tb331fc.toml`)
| Parameter | Verified Value | Notes |
|---|---|---|
| SoC Package | `Silicon/Qualcomm/DivarPkg` | Qualcomm Snapdragon 685 4G (`SM6225-AD`) |
| `SOC_TYPE` | `1` | `1 = SM6225-AD @ 2.80 GHz` (`0 = SM6225 @ 2.40 GHz`) |
| `PcdSystemMemoryBase` | `0x40000000` | DDR base |
| `PcdCPUCoresStackBase` | `0x5FF90000` | Stack size `0x40000` |
| `PcdFrameBufferWidth` | `1200` | `0x4b0` in live DT |
| `PcdFrameBufferHeight` | `2000` | `0x7d0` in live DT (`1200×2000`, NOT `1920`) |
| `PcdFrameBufferColorDepth` | `32` | BGRA 32bpp (`0x927C00` bytes used inside `0x01000000` region) |
| `FD_BASE` / `FD_SIZE` | `0x5F400000` / `0x300000` | Leaves stock XBL FD at `0x5FC00000` untouched as `"FD Reserved"` |
| MDSS SMMU Stream IDs | `0x420`, `0x421` | Matches `DivarPkg/Library/PlatformSecLib/PlatformSec.c` |
| UFS SMMU Stream ID | `0x100` | `ufshc@4804000` |

## 2. Verified DDR Memory Map (`MemoryMapLib.c`)
Key adjustments vs stock `uefiplat.cfg` (verified against live Android `reserved-memory`):
- **`DXE Heap`**: Moved from stock `0x53F00000 (40 MiB)` to **`0x63900000 (69 MiB)`** because live Android DT marks `0x53800000..0x55600000` as `no-map` PIL reserved memory, while `0x63900000..0x67DFFFFF` is completely free DDR (after TZ `0x60000000..0x63900000`).
- **`Display Reserved`**: `0x5C000000`, `0x01000000` — **MUST** use **`UNCACHED_UNBUFFERED_XN`** (NOT `WRITE_THROUGH_XN`) so `SimpleFbDxe` Blt writes immediately reach DDR on ARMv8 Kryo 265.
- **`UEFI FD`**: `0x5F400000`, `0x00300000` (free DDR between `0x5D000000` and `0x5F800000`).
- **`FD Reserved`**: `0x5FC00000`, `0x00300000` (original XBL FD location).
- **`APSS_GIC500_GICR`**: `0x0F300000`, `0x00100000` (1 MiB in TB331FC `uefiplat.cfg`).

## 3. UFS LUN Layout on TB331FC
| LUN | VenHw GUID | Role | UEFI Status |
|---|---|---|---|
| LUN 0 | `860845C1-BE09-4355-8BC1-30D64FF8E63A` | `userdata`, `super`, `metadata`, Linux/Windows ESP | **Enabled (Primary OS storage)** |
| LUN 1 | `8D901477-59A3-4A38-AB9E-586FF69E0D51` | `xbl_a` | Enabled |
| LUN 2 | `EDF85868-87EC-4F77-9CDA-5F10DF2FE601` | `xbl_b` | Enabled |
| LUN 3 | `01AE9024-8AEB-41F8-BC98-0032DBDF5024` | `cdt`, `ddr` | Enabled |
| **LUN 4** | **`D33F1985-F107-4A85-BE38-68DC7AD32CEA`** | Android firmware (`abl`, `boot`, `modem`, `dsp`, `tz`, `logfs`...) | **Hidden via `HideUfsLun4()`** (prevents `EnhancedFatDxe` hang) |
| LUN 5 | `...` | `fsg`, `fsc`, `modemst1/2` | Protected |

返回 [主入口](../SKILL.md)
