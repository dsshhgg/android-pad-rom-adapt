#!/usr/bin/env python3
"""CLI helper for Lenovo Xiaoxin Pad 2024 (TB331FC) Mu-Silicium UEFI bringup."""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

PAGE = 4096
BOOT_B_LIMIT = 96 * 1024 * 1024

DRIVERS = [
    ("QcomPkg/Drivers/TzDxe", "ScmDxeLA", "ScmDxe"),
    ("QcomPkg/Drivers/TzDxe", "TzDxeLA", "TzDxe"),
    ("QcomPkg/Drivers/EnvDxe", "EnvDxe", "EnvDxe"),
    ("QcomPkg/Drivers/ChipInfoDxe", "ChipInfoDxe", "ChipInfo"),
    ("QcomPkg/Drivers/GLinkDxe", "GLinkDxe", "GlinkDxe"),
    ("QcomPkg/Drivers/SmemDxe", "SmemDxe", "SmemDxe"),
    ("QcomPkg/Drivers/ULogDxe", "ULogDxe", "ULogDxe"),
    ("QcomPkg/Drivers/NpaDxe", "NpaDxe", "NpaDxe"),
    ("MdeModulePkg/Universal/Disk/DiskIoDxe", "DiskIoDxe", "DiskIoDxe"),
    ("MdeModulePkg/Universal/Disk/PartitionDxe", "PartitionDxe", "PartitionDxe"),
    ("QcomPkg/Drivers/DALSYSDxe", "DALSYSDxe", "DALSys"),
    ("QcomPkg/Drivers/VcsDxe", "VcsDxe", "VcsDxe"),
    ("QcomPkg/Drivers/ClockDxe", "ClockDxe", "ClockDxe"),
    ("QcomPkg/Drivers/HALIOMMUDxe", "HALIOMMUDxe", "HALIOMMU"),
    ("QcomPkg/Drivers/HWIODxe", "HWIODxe", "HWIODxeDriver"),
    ("QcomPkg/Drivers/GpiDxe", "GpiDxe", "GpiDxe"),
    ("QcomPkg/Drivers/I2CDxe", "I2CDxe", "I2C"),
    ("QcomPkg/Drivers/SPMIDxe", "SPMIDxe", "SPMI"),
    ("QcomPkg/Drivers/SdccDxe", "SdccDxe", "SdccDxe"),
    ("QcomPkg/Drivers/UFSDxe", "UFSDxe", "UFSDxe"),
    ("QcomPkg/Drivers/TLMMDxe", "TLMMDxe", "DALTLMM"),
    ("QcomPkg/Drivers/DisplayDxe", "DisplayDxe", "DisplayDxe"),
    ("QcomPkg/Drivers/PlatformInfoDxe", "PlatformInfoDxe", "PlatformInfoDxeDriver"),
    ("QcomPkg/Drivers/ButtonsDxe", "ButtonsDxe", "ButtonsDxe"),
    ("QcomPkg/Drivers/PmicDxe", "PmicDxeLa", "PmicDxe"),
    ("QcomPkg/Drivers/ChargerExDxe", "ChargerExDxe", "ChargerExDxe"),
    ("QcomPkg/Drivers/QcomChargerDxe", "QcomChargerDxeLA", "QcomChargerDxeLA"),
    ("QcomPkg/Drivers/UsbPwrCtrlDxe", "UsbPwrCtrlDxe", "UsbPwrCtrlDxe"),
    ("QcomPkg/Drivers/AdcDxe", "AdcDxe", "AdcDxe"),
    ("QcomPkg/Drivers/TsensDxe", "TsensDxe", "TsensDxe"),
    ("QcomPkg/Drivers/DDRInfoDxe", "DDRInfoDxe", "DDRInfoDxe"),
    ("QcomPkg/Drivers/UsbfnDwc3Dxe", "UsbfnDwc3Dxe", "UsbfnDwc3Dxe"),
    ("QcomPkg/Drivers/UsbMsdDxe", "UsbMsdDxe", "UsbMsdDxe"),
    ("QcomPkg/Drivers/UsbDeviceDxe", "UsbDeviceDxe", "UsbDeviceDxe"),
    ("QcomPkg/Drivers/UsbConfigDxe", "UsbConfigDxe", "UsbConfigDxe"),
    ("QcomPkg/Drivers/HashDxe", "HashDxe", "HashDxe"),
    ("QcomPkg/Drivers/CipherDxe", "CipherDxe", "CipherDxe"),
    ("QcomPkg/Drivers/MacDxe", "MacDxe", "MacDxe"),
    ("QcomPkg/SocPkg/DivarPkg/Drivers/RNGDxe", "RngDxe", "RngDxe"),
    ("QcomPkg/Drivers/PILDxe", "PILDxe", "PILDxe"),
    ("QcomPkg/Drivers/ShmBridgeDxe", "ShmBridgeDxeLA", "ShmBridgeDxe"),
]

RAW_FILES = [
    "SecParti.cfg",
    "uefipil.cfg",
    "QcomChargerCfg.cfg",
    "BATTERY.PROVISION",
]


def pad(buf: bytes) -> bytes:
    rem = len(buf) % PAGE
    return buf if rem == 0 else buf + b"\x00" * (PAGE - rem)


def cmd_extract_xbl(args: argparse.Namespace) -> None:
    xbl_path = Path(args.xbl)
    work_dir = Path(args.work_dir)
    out_dir = Path(args.out_dir)
    report_path = Path(args.report)

    data = xbl_path.read_bytes()
    fvh = data.find(b"_FVH")
    if fvh < 0x28:
        sys.exit("ERROR: Could not locate _FVH signature in xbl.elf")
    fv_start = fvh - 0x28

    work_dir.mkdir(parents=True, exist_ok=True)
    fv_path = work_dir / "xbl.fv"
    fv_path.write_bytes(data[fv_start:])

    unpacked = work_dir / "unpacked"
    if unpacked.exists():
        shutil.rmtree(unpacked)
    subprocess.run(
        [args.parser, "-b", "-e", "-o", str(unpacked), str(fv_path)],
        check=True,
    )

    modules = {}
    for root, _, files in os.walk(unpacked):
        base = os.path.basename(root)
        if not base.startswith("file-"):
            continue
        guid = base[5:].upper()
        ui_files = [f for f in files if f.endswith(".ui")]
        if not ui_files:
            continue
        try:
            name = Path(root, ui_files[0]).read_bytes().decode("utf-16-le").rstrip("\x00")
        except Exception:
            continue
        pe_files = [f for f in files if f.endswith(".pe")]
        depex_files = [f for f in files if f.endswith(".dxe.depex")]
        raw_files = [f for f in files if f.endswith(".raw")]
        modules[name] = {
            "guid": guid,
            "pe": Path(root, pe_files[0]) if pe_files else None,
            "depex": Path(root, depex_files[0]) if depex_files else None,
            "raw": Path(root, raw_files[0]) if raw_files else None,
        }

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    patches_applied = []
    for rel_dir, inf_name, ui_name in DRIVERS:
        if ui_name not in modules or not modules[ui_name]["pe"]:
            sys.exit(f"ERROR: Missing required DXE module in xbl.elf: {ui_name}")
        m = modules[ui_name]
        dst = out_dir / rel_dir
        dst.mkdir(parents=True, exist_ok=True)

        pe_bytes = bytearray(m["pe"].read_bytes())
        efi_name = f"{inf_name}.efi"

        # Verified TB331FC EnvDxe LockLibConstructor patch (0x5fbc -> EFI_SUCCESS)
        if ui_name == "EnvDxe" and pe_bytes[0x5FBC:0x5FC4] == bytes.fromhex("c00180d20000f0f2"):
            pe_bytes[0x5FBC:0x5FC4] = bytes.fromhex("e0031faa1f2003d5")
            patches_applied.append("EnvDxe.efi@0x5fbc (LockLib -> EFI_SUCCESS)")

        (dst / efi_name).write_bytes(pe_bytes)

        # Verified TB331FC ClockDxe IPS white-screen patch (0x3244 b.cc -> nop)
        if ui_name == "ClockDxe":
            clk_patched = bytearray(pe_bytes)
            if clk_patched[0x3244:0x3248] == bytes.fromhex("c3feff54"):
                clk_patched[0x3244:0x3248] = bytes.fromhex("1f2003d5")
                (dst / "ClockDxe.patched.efi").write_bytes(clk_patched)
                efi_name = "ClockDxe.patched.efi"
                patches_applied.append("ClockDxe.patched.efi@0x3244 (b.cc -> nop)")

        bin_lines = []
        if m["depex"]:
            depex_name = f"{inf_name}.depex"
            shutil.copy2(m["depex"], dst / depex_name)
            bin_lines.append(f"  DXE_DEPEX|{depex_name}|*")
        bin_lines.append(f"  PE32|{efi_name}|*")

        inf_text = (
            "[Defines]\n"
            "  INF_VERSION                    = 0x0001001B\n"
            f"  BASE_NAME                      = {ui_name}\n"
            f"  FILE_GUID                      = {m['guid']}\n"
            "  MODULE_TYPE                    = DXE_DRIVER\n"
            "  VERSION_STRING                 = 1.0\n"
            "  ENTRY_POINT                    = EfiEntry\n\n"
            "[Binaries.AARCH64]\n"
            + "\n".join(bin_lines)
            + "\n\n[Depex]\n  TRUE\n"
        )
        (dst / f"{inf_name}.inf").write_text(inf_text, encoding="utf-8", newline="\n")

    raw_dst = out_dir / "RawFiles"
    raw_dst.mkdir(parents=True, exist_ok=True)
    for rf in RAW_FILES:
        if rf not in modules or not modules[rf]["raw"]:
            sys.exit(f"ERROR: Missing required raw file in xbl.elf: {rf}")
        shutil.copy2(modules[rf]["raw"], raw_dst / rf)

    report = {
        "xbl": str(xbl_path),
        "fv_offset": hex(fv_start),
        "total_ui_modules": len(modules),
        "packaged_drivers": len(DRIVERS),
        "packaged_raw_files": len(RAW_FILES),
        "patches_applied": patches_applied,
        "out_dir": str(out_dir),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Success! Extracted {len(DRIVERS)} DXEs + {len(RAW_FILES)} RawFiles. Report: {report_path}")


def cmd_apply_quirks(args: argparse.Namespace) -> None:
    mu_root = Path(args.mu_root)
    patch_src = Path(args.patch)

    # 1. HideUfsLun4() in PlatformBootManager.c
    pbm = mu_root / "Silicon/Qualcomm/QcomPkg/Library/PlatformBootManagerLib/PlatformBootManager.c"
    text = pbm.read_text(encoding="utf-8")
    if "HideUfsLun4" not in text:
        text = text.replace(
            "#include <Protocol/EFIScm.h>",
            """#include <Protocol/EFIScm.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DevicePathLib.h>
#include <Library/MemoryAllocationLib.h>

STATIC EFI_GUID gUfsLun4Guid = { 0xD33F1985, 0xF107, 0x4A85, { 0xBE, 0x38, 0x68, 0xDC, 0x7A, 0xD3, 0x2C, 0xEA } };

STATIC VOID
HideUfsLun4 (VOID)
{
  EFI_HANDLE *Handles = NULL;
  UINTN       Count   = 0;
  if (EFI_ERROR (gBS->LocateHandleBuffer (ByProtocol, &gEfiBlockIoProtocolGuid, NULL, &Count, &Handles))) {
    return;
  }
  for (UINTN i = 0; i < Count; i++) {
    EFI_DEVICE_PATH_PROTOCOL *Dp = DevicePathFromHandle (Handles[i]);
    if (Dp != NULL && DevicePathType (Dp) == HARDWARE_DEVICE_PATH && DevicePathSubType (Dp) == HW_VENDOR_DP) {
      VENDOR_DEVICE_PATH *Vdp = (VENDOR_DEVICE_PATH *)Dp;
      if (CompareGuid (&Vdp->Guid, &gUfsLun4Guid)) {
        VOID *BlkIo = NULL;
        if (!EFI_ERROR (gBS->HandleProtocol (Handles[i], &gEfiBlockIoProtocolGuid, &BlkIo))) {
          gBS->UninstallProtocolInterface (Handles[i], &gEfiBlockIoProtocolGuid, BlkIo);
        }
      }
    }
  }
  FreePool (Handles);
}""",
            1,
        )
        text = text.replace(
            "DeviceBootManagerBeforeConsole (\n  OUT EFI_DEVICE_PATH_PROTOCOL  **DevicePath,\n  OUT BDS_CONSOLE_CONNECT_ENTRY **PlatformConsoles)\n{\n  return NULL;\n}",
            "DeviceBootManagerBeforeConsole (\n  OUT EFI_DEVICE_PATH_PROTOCOL  **DevicePath,\n  OUT BDS_CONSOLE_CONNECT_ENTRY **PlatformConsoles)\n{\n  HideUfsLun4 ();\n  return NULL;\n}",
            1,
        )
        if "HideUfsLun4 ();" not in text:
            sys.exit("ERROR: Failed to inject HideUfsLun4() into PlatformBootManager.c")
        pbm.write_text(text, encoding="utf-8")

    # 2. Boot-Manager.patch (Power Button 0x0102 confirm)
    shutil.copy2(patch_src, mu_root / "Resources/MuPatches/Boot-Manager.patch")
    print(f"Success! Applied HideUfsLun4() and Boot-Manager.patch to {mu_root}")


def cmd_pack_v4(args: argparse.Namespace) -> None:
    mu_root = Path(args.mu_root)
    out_path = Path(args.output)
    shim = bytearray((mu_root / "BootShim/BootShim.bin").read_bytes())
    fd = (mu_root / f"Build/tb331fcPkg/{args.target}_CLANGPDB/FV/SILICIUM_UEFI.fd").read_bytes()

    img_size = ((len(shim) + len(fd) + 0xFFFF) // 0x10000) * 0x10000
    struct.pack_into("<QQQ", shim, 0x08, 0x0, img_size, 0xA)
    if shim[0x38:0x3C] != b"ARMd":
        sys.exit(f"ERROR: Invalid BootShim ARM64 magic: {shim[0x38:0x3C]!r}")

    kernel = bytes(shim) + fd
    hdr = bytearray(1584)
    hdr[0:8] = b"ANDROID!"
    struct.pack_into("<I", hdr, 0x008, len(kernel))
    struct.pack_into("<I", hdr, 0x00C, 0)
    struct.pack_into("<I", hdr, 0x010, 0)
    struct.pack_into("<I", hdr, 0x014, 1584)
    struct.pack_into("<I", hdr, 0x028, 4)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(pad(bytes(hdr)) + pad(kernel))
    print(f"Success! Packed uncompressed GKI v4 boot_b image: {out_path} ({out_path.stat().st_size} bytes)")


def cmd_verify_v4(args: argparse.Namespace) -> None:
    img_path = Path(args.image)
    out_path = Path(args.output)
    data = img_path.read_bytes()

    magic = data[0:8]
    kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from("<4I", data, 8)
    header_version = struct.unpack_from("<I", data, 40)[0]
    k = data[PAGE : PAGE + 64]
    text_offset, image_size, flags = struct.unpack_from("<3Q", k, 8)
    arm64_magic = k[0x38:0x3C]

    checks = {
        "file_under_96mib": len(data) < BOOT_B_LIMIT,
        "android_magic": magic == b"ANDROID!",
        "header_version_4": header_version == 4,
        "ramdisk_size_zero": ramdisk_size == 0,
        "uncompressed_arm64_magic": arm64_magic == b"ARMd",
        "text_offset_zero": text_offset == 0,
        "flags_0xa": flags == 0xA,
        "kernel_ge_3mib": kernel_size >= 0x300000,
    }
    report = {
        "image": str(img_path),
        "size_bytes": len(data),
        "header_version": header_version,
        "header_size": header_size,
        "kernel_size": kernel_size,
        "ramdisk_size": ramdisk_size,
        "text_offset": hex(text_offset),
        "image_size": hex(image_size),
        "flags": hex(flags),
        "arm64_magic": arm64_magic.decode("ascii", errors="replace"),
        "checks": checks,
        "passed": all(checks.values()),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if not report["passed"]:
        sys.exit(f"ERROR: Verification failed! See {out_path}")
    print(f"Success! Valid TB331FC Slot B UEFI image. Report: {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="TB331FC Mu-Silicium UEFI bringup helper")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("extract-xbl", help="Extract and patch TB331FC DXEs + RawFiles from stock xbl.elf")
    p1.add_argument("--xbl", required=True, help="Path to stock TB331FC xbl.elf")
    p1.add_argument("--work-dir", required=True, help="Temporary unpack directory")
    p1.add_argument("--out-dir", required=True, help="Output Binaries/tb331fc directory")
    p1.add_argument("--report", required=True, help="Output JSON report file")
    p1.add_argument("--parser", default="uefi-firmware-parser", help="Path to uefi-firmware-parser binary")
    p1.set_defaults(func=cmd_extract_xbl)

    p2 = sub.add_parser("apply-quirks", help="Apply HideUfsLun4() and Boot-Manager.patch to Mu-Silicium")
    p2.add_argument("--mu-root", required=True, help="Path to Mu-Silicium checkout")
    p2.add_argument("--patch", required=True, help="Path to references/Boot-Manager.patch")
    p2.set_defaults(func=cmd_apply_quirks)

    p3 = sub.add_parser("pack-v4", help="Package uncompressed GKI v4 boot_b.img with text_offset=0")
    p3.add_argument("--mu-root", required=True, help="Path to Mu-Silicium checkout")
    p3.add_argument("--target", required=True, choices=["RELEASE", "DEBUG"], help="EDK2 build target")
    p3.add_argument("--output", required=True, help="Output boot_b.img path")
    p3.set_defaults(func=cmd_pack_v4)

    p4 = sub.add_parser("verify-v4", help="Verify GKI v4 TB331FC UEFI boot_b.img")
    p4.add_argument("--image", required=True, help="Path to boot_b.img")
    p4.add_argument("--output", required=True, help="Output JSON verification report")
    p4.set_defaults(func=cmd_verify_v4)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
