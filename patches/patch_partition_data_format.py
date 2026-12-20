#!/usr/bin/env python3
"""Remove the metadata dm-crypt mapping before Format Data.

Metadata encryption creates /dev/block/mapper/userdata before CE decryption,
when TWPartition::Is_Decrypted is still false.  Wipe_Encryption() only deleted
that mapping when Is_Decrypted was true, so make_f2fs saw the underlying
userdata block device as busy and exited with error 255.

Unconditionally remove the mapping in Wipe_Encryption(), wait briefly for the
mapper node to disappear, and keep a defensive removal in Wipe_F2FS() for any
other format path that reaches f2fs formatting.
"""

import sys

MARKER = "RMX3269: remove userdata metadata dm-crypt mapping before format"

OLD_WIPE = (
    "#ifdef TW_INCLUDE_CRYPTO\n"
    "\tif (!UnMount(true))\n"
    "\t\treturn false;\n"
    "\tif (Is_Decrypted && !Decrypted_Block_Device.empty()) {\n"
    "\t\tif (delete_crypto_blk_dev((char*)(\"userdata\")) != 0) {\n"
    "\t\t\tLOGERR(\"Error deleting crypto block device, continuing anyway.\\n\");\n"
    "\t\t}\n"
    "\t}\n"
    "#endif\n"
)

NEW_WIPE = (
    "#ifdef TW_INCLUDE_CRYPTO\n"
    "\tif (!UnMount(true))\n"
    "\t\treturn false;\n"
    "\t// RMX3269: remove userdata metadata dm-crypt mapping before format.\n"
    "\t// Metadata encryption creates this mapping before CE decryption, when\n"
    "\t// Is_Decrypted is still false, so remove it unconditionally.\n"
    "\tif (TWFunc::Path_Exists(\"/dev/block/mapper/userdata\") ||\n"
    "\t    Is_Decrypted || !Decrypted_Block_Device.empty()) {\n"
    "\t\tif (delete_crypto_blk_dev(std::string(\"userdata\")) != 0) {\n"
    "\t\t\tLOGERR(\"Error deleting crypto block device, continuing anyway.\\n\");\n"
    "\t\t}\n"
    "\t}\n"
    "\tfor (int rmx_format_wait = 0; rmx_format_wait < 20; ++rmx_format_wait) {\n"
    "\t\tif (!TWFunc::Path_Exists(\"/dev/block/mapper/userdata\"))\n"
    "\t\t\tbreak;\n"
    "\t\tusleep(50000);\n"
    "\t}\n"
    "#endif\n"
)

OLD_DM = "\t#ifdef OF_USE_DMCTL\n"

NEW_DM = (
    "#ifdef TW_INCLUDE_CRYPTO\n"
    "\tif (Mount_Point == \"/data\" &&\n"
    "\t    Actual_Block_Device.find(\"/dev/block/dm-\") == string::npos &&\n"
    "\t    TWFunc::Path_Exists(\"/dev/block/mapper/userdata\")) {\n"
    "\t\t// RMX3269: defensive teardown for format paths that bypass Wipe_Encryption().\n"
    "\t\tLOGINFO(\"RMX3269: removing userdata dm-crypt mapping before make_f2fs\\n\");\n"
    "\t\tif (delete_crypto_blk_dev(std::string(\"userdata\")) != 0)\n"
    "\t\t\tLOGERR(\"Unable to remove userdata dm-crypt mapping\\n\");\n"
    "\t\tfor (int rmx_format_wait = 0; rmx_format_wait < 20; ++rmx_format_wait) {\n"
    "\t\t\tif (!TWFunc::Path_Exists(\"/dev/block/mapper/userdata\"))\n"
    "\t\t\t\tbreak;\n"
    "\t\t\tusleep(50000);\n"
    "\t\t}\n"
    "\t}\n"
    "#endif\n"
    "\n"
    "\t#ifdef OF_USE_DMCTL\n"
)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <partition.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_WIPE) != 1:
        print(
            f"{path}: expected exactly 1 Wipe_Encryption crypto block, "
            f"found {src.count(OLD_WIPE)}",
            file=sys.stderr,
        )
        return 1
    if src.count(OLD_DM) != 1:
        print(
            f"{path}: expected exactly 1 Wipe_F2FS dm helper block, "
            f"found {src.count(OLD_DM)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_WIPE, NEW_WIPE, 1)
    src = src.replace(OLD_DM, NEW_DM, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched metadata dm-crypt teardown before formatting data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
