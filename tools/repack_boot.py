#!/usr/bin/env python3
"""Repack and verify RMX3269 boot.img with stock Android 11 layout + AVB.

The AOSP/OrangeFox bootimage target can pick up different OS version, cmdline,
AVB args or partition layout depending on inherited makefiles. This script
takes the freshly built recovery ramdisk and rebuilds boot.img using the exact
stock boot header/offsets/cmdline/OS values, then signs it with AVB using the
stock algorithm (SHA256_RSA4096) and rollback index, and verifies the result
before it is uploaded as an artifact.
"""

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

PAGE_SIZE = 0x800
HEADER_VERSION = 2
HEADER_SIZE = 1660
PARTITION_SIZE = 67108864

KERNEL_ADDR = 0x00008000
RAMDISK_ADDR = 0x05400000
SECOND_ADDR = 0x00000000
TAGS_ADDR = 0x00000100
DTB_ADDR = 0x01F00000

OS_VERSION = 0x16000176  # 11.0.0, 2023-06
CMDLINE = b"console=ttyS1,115200n8 video=HDMI-A-1:1280x800@60 buildvariant=user"

STOCK_KERNEL_SHA256 = "4163d498691a35fe888415e3a2732fb49aebf44c12275e3c4fc8c2ea0251bcca"
STOCK_DTB_SHA256 = "2d7de5103b2ba1ec5856df612b7ced2b1dae1e1a4203d2e31c922edc63d077ba"

AVB_ALGORITHM_TYPE = 2  # SHA256_RSA4096
AVB_HASH_ALGORITHM = 0  # SHA256
AVB_ROLLBACK_INDEX = 5
AVB_VBMETA_SIZE = 2112  # header 256 + auth 576 + aux 1280 for RSA4096/SHA256


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def align(x, a):
    return (x + a - 1) // a * a


def parse_boot(data):
    if len(data) < PAGE_SIZE or data[:8] != b"ANDROID!":
        raise ValueError("not a bootimage (bad ANDROID! magic)")
    fields = struct.unpack_from("<10I", data, 8)
    hdr = {
        "kernel_size": fields[0],
        "kernel_addr": fields[1],
        "ramdisk_size": fields[2],
        "ramdisk_addr": fields[3],
        "second_size": fields[4],
        "second_addr": fields[5],
        "tags_addr": fields[6],
        "page_size": fields[7],
        "header_version": fields[8],
        "os_version": fields[9],
        "name": data[48:64].split(b"\0", 1)[0],
        "cmdline": data[64:576].split(b"\0", 1)[0],
        "id": data[576:608].hex(),
        "extra_cmdline": data[608:1632].split(b"\0", 1)[0],
    }
    (
        rec_dtbo_size,
        rec_dtbo_offset,
        header_size,
        dtb_size,
        dtb_addr,
    ) = struct.unpack_from("<IQIIQ", data, 1632)
    hdr.update(
        {
            "recovery_dtbo_size": rec_dtbo_size,
            "recovery_dtbo_offset": rec_dtbo_offset,
            "header_size": header_size,
            "dtb_size": dtb_size,
            "dtb_addr": dtb_addr,
        }
    )
    if hdr["page_size"] == 0:
        raise ValueError("zero page size in boot header")
    page = hdr["page_size"]
    hdr["kernel_off"] = page
    off = page + align(hdr["kernel_size"], page)
    hdr["ramdisk_off"] = off
    off += align(hdr["ramdisk_size"], page)
    hdr["second_off"] = off
    off += align(hdr["second_size"], page)
    hdr["recovery_dtbo_off"] = off
    off += align(hdr["recovery_dtbo_size"], page)
    hdr["dtb_off"] = off
    off += align(hdr["dtb_size"], page)
    hdr["payload_end"] = off
    return hdr


def parse_avb_footer(data, image_name="boot.img"):
    if len(data) != PARTITION_SIZE:
        raise ValueError(
            f"{image_name}: size {len(data)} != stock partition size {PARTITION_SIZE}"
        )
    footer = data[-64:]
    if footer[:4] != b"AVBf":
        raise ValueError(f"{image_name}: missing AVBf footer")
    version_major, version_minor = struct.unpack_from(">II", footer, 4)
    original_size, vbmeta_offset, vbmeta_size = struct.unpack_from(">QQQ", footer, 12)
    if (version_major, version_minor) != (1, 0):
        raise ValueError(
            f"{image_name}: AVB footer version {version_major}.{version_minor} != 1.0"
        )
    if vbmeta_offset + vbmeta_size > PARTITION_SIZE - 64:
        raise ValueError(f"{image_name}: AVB vbmeta overlaps footer")
    if original_size > vbmeta_offset:
        raise ValueError(f"{image_name}: AVB original image overlaps vbmeta")
    vbmeta = data[vbmeta_offset : vbmeta_offset + vbmeta_size]
    if vbmeta[:4] != b"AVB0":
        raise ValueError(f"{image_name}: missing AVB0 vbmeta header")
    alg_type = struct.unpack_from(">I", vbmeta, 28)[0]
    rollback_index = struct.unpack_from(">Q", vbmeta, 112)[0]
    flags = struct.unpack_from(">I", vbmeta, 120)[0]
    if alg_type != AVB_ALGORITHM_TYPE:
        raise ValueError(
            f"{image_name}: AVB algorithm {alg_type} != {AVB_ALGORITHM_TYPE} (SHA256_RSA4096)"
        )
    if rollback_index != AVB_ROLLBACK_INDEX:
        raise ValueError(
            f"{image_name}: AVB rollback index {rollback_index} != {AVB_ROLLBACK_INDEX}"
        )
    if flags != 0:
        raise ValueError(f"{image_name}: AVB flags {flags} != 0")
    if vbmeta_size != AVB_VBMETA_SIZE:
        raise ValueError(
            f"{image_name}: AVB vbmeta size {vbmeta_size} != stock {AVB_VBMETA_SIZE}"
        )
    return {
        "original_size": original_size,
        "vbmeta_offset": vbmeta_offset,
        "vbmeta_size": vbmeta_size,
        "rollback_index": rollback_index,
    }


def verify_boot(path, kernel_path, dtb_path, expected_ramdisk_hash=None):
    data = open(path, "rb").read()
    hdr = parse_boot(data)

    checks = [
        ("header_version", hdr["header_version"], HEADER_VERSION),
        ("page_size", hdr["page_size"], PAGE_SIZE),
        ("header_size", hdr["header_size"], HEADER_SIZE),
        ("kernel_addr", hdr["kernel_addr"], KERNEL_ADDR),
        ("ramdisk_addr", hdr["ramdisk_addr"], RAMDISK_ADDR),
        ("second_size", hdr["second_size"], 0),
        ("second_addr", hdr["second_addr"], SECOND_ADDR),
        ("tags_addr", hdr["tags_addr"], TAGS_ADDR),
        ("dtb_addr", hdr["dtb_addr"], DTB_ADDR),
        ("os_version", hdr["os_version"], OS_VERSION),
        ("cmdline", hdr["cmdline"], CMDLINE),
        ("extra_cmdline", hdr["extra_cmdline"], b""),
        ("recovery_dtbo_size", hdr["recovery_dtbo_size"], 0),
    ]
    for name, got, want in checks:
        if got != want:
            raise ValueError(f"{path}: header {name} = {got!r}, expected {want!r}")

    if hdr["kernel_size"] == 0 or hdr["ramdisk_size"] == 0 or hdr["dtb_size"] == 0:
        raise ValueError(f"{path}: empty kernel/ramdisk/dtb in boot image")

    if hdr["dtb_size"] != os.path.getsize(dtb_path):
        raise ValueError(
            f"{path}: dtb_size {hdr['dtb_size']} != prebuilt dtb size "
            f"{os.path.getsize(dtb_path)}"
        )

    kernel = data[hdr["kernel_off"] : hdr["kernel_off"] + hdr["kernel_size"]]
    ramdisk = data[hdr["ramdisk_off"] : hdr["ramdisk_off"] + hdr["ramdisk_size"]]
    dtb = data[hdr["dtb_off"] : hdr["dtb_off"] + hdr["dtb_size"]]

    if sha256_bytes(kernel) != STOCK_KERNEL_SHA256:
        raise ValueError(f"{path}: kernel payload is not stock RMX3269 kernel")
    if sha256_bytes(dtb) != STOCK_DTB_SHA256:
        raise ValueError(f"{path}: DTB payload is not stock RMX3269 DTB")
    if sha256_file(kernel_path) != STOCK_KERNEL_SHA256:
        raise ValueError(f"{kernel_path}: kernel file is not stock RMX3269 kernel")
    if sha256_file(dtb_path) != STOCK_DTB_SHA256:
        raise ValueError(f"{dtb_path}: dtb file is not stock RMX3269 DTB")
    if expected_ramdisk_hash and sha256_bytes(ramdisk) != expected_ramdisk_hash:
        raise ValueError(f"{path}: ramdisk payload changed during repack")

    avb = parse_avb_footer(data, path)
    return hdr, avb, sha256_bytes(ramdisk)


def run_cmd(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--built", required=True, help="AOSP/OrangeFox built boot.img")
    ap.add_argument("--kernel", required=True, help="prebuilt stock kernel")
    ap.add_argument("--dtb", required=True, help="prebuilt stock dtb.img")
    ap.add_argument("--mkbootimg", required=True)
    ap.add_argument("--avbtool", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    built_data = open(args.built, "rb").read()
    built_hdr = parse_boot(built_data)
    if built_hdr["header_version"] != HEADER_VERSION:
        raise ValueError(
            f"{args.built}: header version {built_hdr['header_version']}, expected 2"
        )
    if built_hdr["ramdisk_size"] == 0:
        raise ValueError(f"{args.built}: empty recovery ramdisk")
    ramdisk = built_data[
        built_hdr["ramdisk_off"] : built_hdr["ramdisk_off"] + built_hdr["ramdisk_size"]
    ]
    ramdisk_hash = sha256_bytes(ramdisk)

    if sha256_file(args.kernel) != STOCK_KERNEL_SHA256:
        raise ValueError(f"{args.kernel}: not stock RMX3269 kernel")
    if sha256_file(args.dtb) != STOCK_DTB_SHA256:
        raise ValueError(f"{args.dtb}: not stock RMX3269 DTB")

    out_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(out_dir, exist_ok=True)

    mkbootimg = (
        [sys.executable, args.mkbootimg]
        if args.mkbootimg.endswith(".py")
        else [args.mkbootimg]
    )
    avbtool = (
        [sys.executable, args.avbtool]
        if not os.access(args.avbtool, os.X_OK)
        else [args.avbtool]
    )

    with tempfile.TemporaryDirectory(prefix="repack-", dir=out_dir) as tmp:
        ramdisk_path = os.path.join(tmp, "ramdisk-recovery.img")
        unsigned_img = os.path.join(tmp, "boot-unsigned.img")
        with open(ramdisk_path, "wb") as f:
            f.write(ramdisk)

        run_cmd(
            mkbootimg
            + [
                "--kernel",
                args.kernel,
                "--ramdisk",
                ramdisk_path,
                "--dtb",
                args.dtb,
                "--cmdline",
                CMDLINE.decode(),
                "--base",
                "0x00000000",
                "--pagesize",
                "2048",
                "--kernel_offset",
                "0x00008000",
                "--ramdisk_offset",
                "0x05400000",
                "--second_offset",
                "0x00000000",
                "--tags_offset",
                "0x00000100",
                "--dtb_offset",
                "0x01f00000",
                "--header_version",
                "2",
                "--os_version",
                "11.0.0",
                "--os_patch_level",
                "2023-06",
                "-o",
                unsigned_img,
            ]
        )

        run_cmd(
            avbtool
            + [
                "add_hash_footer",
                "--image",
                unsigned_img,
                "--partition_size",
                str(PARTITION_SIZE),
                "--partition_name",
                "boot",
                "--algorithm",
                "SHA256_RSA4096",
                "--key",
                args.key,
                "--rollback_index",
                str(AVB_ROLLBACK_INDEX),
            ]
        )

        if os.path.abspath(unsigned_img) != os.path.abspath(args.output):
            shutil.copyfile(unsigned_img, args.output)

    hdr, avb, out_ramdisk_hash = verify_boot(
        args.output, args.kernel, args.dtb, expected_ramdisk_hash=ramdisk_hash
    )
    print(
        "boot.img verified: stock header v2/offsets/cmdline/11.0.0-2023-06, "
        f"ramdisk={hdr['ramdisk_size']} bytes (sha256={out_ramdisk_hash[:16]}...), "
        f"AVB SHA256_RSA4096 rollback={avb['rollback_index']} "
        f"vbmeta={avb['vbmeta_size']} bytes, size={PARTITION_SIZE}"
    )

    # Let avbtool independently verify the hash footer signature/descriptors.
    run_cmd(avbtool + ["verify_image", "--image", args.output])
    print("AVB verify_image: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
