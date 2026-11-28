# TB331FC Real-Hardware UEFI Bringup: 6 Pitfalls & Verified Fixes

Every single issue below was hit and solved on a physical **Lenovo Xiaoxin Pad 2024 (`TB331FC`)** tablet.
> 本文属合并 skill `android-pad-rom-uefi` 的 B 线（TB331FC UEFI）。内存表与平台常量见
> [硬件与内存表](07-tb331fc-hardware-memory-map.md)；"看到 Logo 但毫无自有输出"这类负结果该
> 怎么记账，见 [证据判读](06-evidence-cases.md) 第一节。

## Pitfall 1: Frozen on Lenovo Logo (Zero Output, Even in `DEBUG`)
- **Symptom**: Flashing `Mu-Silicium`'s default `Mu-tb331fc.img` freezes on the Lenovo Logo; even `DEBUG` (`FrameBufferSerialPortLib`) does not clear the screen to black.
- **Root Cause**: `Mu-Silicium`'s default `build_uefi.py` packages `BootShim + FD` with `gzip`, a 5-byte dummy `Resources/ramdisk`, and `BootShim.S` sets ARM64 `text_offset = FD_BASE (0x5FC00000)`. TB331FC's GKI v4 ABL expects an **uncompressed** ARM64 Image with `ramdisk_size = 0`, `text_offset = 0x0`, and `flags = 0xa`.
- **Verified Fix**: Use `scripts/tb331fc_uefi_tool.py pack-v4` to patch `BootShim.bin` offsets `+0x08..+0x1F` (`text_offset=0x0`, `flags=0xa`) and pack uncompressed `BootShim + SILICIUM_UEFI.fd` into a v4 boot image with `ramdisk_size=0`.

## Pitfall 2: `EnvDxe.efi` Asserts with `ASSERT AutoGen.c +584: !EFI_ERROR (Status)` (`Not Found`)
- **Symptom**: `DEBUG` screen prints `Loading driver ... EnvDxe.efi` followed by `ASSERT_EFI_ERROR (Status = Not Found)` at `AutoGen.c +584`, then halts/blanks.
- **Root Cause**: Disassembly of TB331FC's 2024 `EnvDxe.efi` shows a `LockLibConstructor` at `0x5f84` calling `GetKernelProtocol` (`0x5200`), which returns `NULL` -> `0x5fbc: mov x0, #0xe; movk x0, #0x8000, lsl #48` (`EFI_NOT_FOUND`). Scanning all 41 DXEs confirmed **only `EnvDxe.efi`** has this assert, and its stored Lock pointer `[0xe800]` is never referenced anywhere else in `EnvDxe.efi`.
- **Verified Fix**: Patch 8 bytes at `EnvDxe.efi` file offset `0x5fbc`:
  - Original: `c0 01 80 d2 00 00 f0 f2` (`mov x0, #0xe; movk x0, #0x8000, lsl #48`)
  - Patched: `e0 03 1f aa 1f 20 03 d5` (`mov x0, xzr; nop` -> returns `EFI_SUCCESS`).

## Pitfall 3: Solid White Screen Right After DXE Init (`ClockDxe.efi`)
- **Symptom**: In `DEBUG` mode, logs scroll cleanly past `EnvDxe`, then the screen suddenly turns **solid white** (backlight on); in `RELEASE` mode, it turns solid white immediately.
- **Root Cause**: TB331FC uses an IPS TFT LCD panel. Disassembly of `ClockDxe.efi` at `0x321c..0x3244` reveals a clock/power-domain reset loop that disables the active DSI display clock; when DSI clocks stop while backlight remains on, an IPS LCD goes solid white.
- **Verified Fix**: Patch 4 bytes at `ClockDxe.efi` offset `0x3244` (`ClockDxe.patched.efi`):
  - Original: `c3 fe ff 54` (`b.cc 0x321c`)
  - Patched: `1f 20 03 d5` (`nop`).

## Pitfall 4: `14 Si` Logo Visible, But `[Volume Up] Boot Manager` Text & Menu Invisible
- **Symptom**: In `RELEASE` mode, the centered `14 Si Project Silicium` logo renders, but the small `[Volume Up] Boot Manager` text at the bottom and `BootManagerMenuApp` UI never appear.
- **Root Cause**: ARMv8 Kryo 265 (Cortex-A73) treats `WRITE_THROUGH_XN` Normal memory as **Write-Back** in hardware. `FrameBufferSerialPortLib` explicitly called `WriteBackInvalidateDataCacheRange()`, so `DEBUG` text appeared; `SimpleFbDxe` (`FrameBufferGopBlt`) does not flush D-cache, so small UI writes remained stuck in CPU L1/L2 cache instead of reaching DDR `0x5C000000`.
- **Verified Fix**: Change `"Display Reserved"` in `MemoryMapLib.c` from `WRITE_THROUGH_XN` to **`UNCACHED_UNBUFFERED_XN`**.

## Pitfall 5: `BootManagerMenuApp` & `Internal Storage` Hang After Mounting 3 FAT Partitions
- **Symptom**: Pressing Volume Up launches `BootManagerMenuApp.efi`, which prints `Installed Fat filesystem on ...` 3 times and freezes forever before drawing the menu.
- **Root Cause**: Per-handle `ConnectController` logging pinpointed the exact hang to handle `VenHw(D33F1985-F107-4A85-BE38-68DC7AD32CEA)` (**UFS LUN 4**, `gEfiUfsLU4Guid`, which holds only Android firmware partitions like `modem`/`dsp`/`tz`/`abl`/`logfs`, NOT user OS storage). Both TB331FC and `tapas` `UFSDxe.efi`, as well as both binary and open-source `DiskIoDxe`/`PartitionDxe`, hang while `EnhancedFatDxe` probes LUN 4.
- **Verified Fix**: Run `HideUfsLun4()` in `DeviceBootManagerBeforeConsole()` (`PlatformBootManager.c`) to uninstall `gEfiBlockIoProtocolGuid` from LUN 4 only. UFS `LUN 0` (user data / ESP / Linux / Windows), SD card, and USB remain 100% functional.

## Pitfall 6: Volume Up / Down Move Cursor, But Power Button Does Nothing
- **Symptom**: Inside `BootManagerMenuApp`, Volume Up and Volume Down highlight menu items cleanly, but short-pressing the Power button does nothing.
- **Root Cause**: `BootManagerMenu.c` only checks `CHAR_CARRIAGE_RETURN` (`\r`, USB keyboard Enter) for selection. Qualcomm's `ButtonsDxe` sends **`SCAN_SUSPEND` (`0x0102`)** on short Power button press.
- **Verified Fix**: Apply `references/Boot-Manager.patch` (adds `case 0x0102:` and `case SCAN_RIGHT:` in `BootManagerMenu.c` to invoke `BootFromSelectOption()`).

补丁文件在本 skill 内的路径是 `references/Boot-Manager.patch`。

返回 [主入口](../SKILL.md)
