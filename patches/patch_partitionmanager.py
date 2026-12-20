#!/usr/bin/env python3
"""Patch OrangeFox partitionmanager.cpp for RMX3269 recovery crypto startup.

After Setup_Fstab_Partitions() mounts /vendor for good, ask init to start the
vendor keymaster/gatekeeper services (defined in vendor.crypto-services.rc),
wait for init to finish issuing the starts, then run Decrypt_Data().
"""

import re
import sys

MARKER = "RMX3269: start vendor crypto before metadata decrypt"


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <partitionmanager.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    pattern = re.compile(
        r"(?P<indent>[ \t]*)#ifdef TW_INCLUDE_CRYPTO[ \t]*\r?\n"
        r"(?P=indent)[ \t]*DataManager::SetValue\(TW_IS_ENCRYPTED, 1\);[ \t]*\r?\n"
        r"(?P=indent)[ \t]*Decrypt_Data\(\);[ \t]*\r?\n"
        r"(?P=indent)#endif"
    )
    matches = list(pattern.finditer(src))
    if len(matches) != 1:
        print(
            f"{path}: expected exactly 1 Setup_Fstab_Partitions crypto block, "
            f"found {len(matches)}",
            file=sys.stderr,
        )
        return 1

    m = matches[0]
    indent = m.group("indent")
    replacement = (
        f"{indent}#ifdef TW_INCLUDE_CRYPTO\n"
        f"{indent}\t// {MARKER}.\n"
        f"{indent}\t// /vendor is mounted here for good. Ask init to start vendor\n"
        f"{indent}\t// keymaster/gatekeeper before metadata decryption.\n"
        f"{indent}\tif (ven && !ven->Is_Mounted())\n"
        f"{indent}\t\tven->Mount(Display_Error);\n"
        f"{indent}\tif (!android::base::GetBoolProperty(\"twrp.vendor.crypto.ready\", false)) {{\n"
        f"{indent}\t\tproperty_set(\"twrp.vendor.crypto\", \"0\");\n"
        f"{indent}\t\tproperty_set(\"twrp.vendor.crypto\", \"1\");\n"
        f"{indent}\t\tfor (int crypto_wait = 0; crypto_wait < 200; ++crypto_wait) {{\n"
        f"{indent}\t\t\tif (android::base::GetBoolProperty(\"twrp.vendor.crypto.ready\", false))\n"
        f"{indent}\t\t\t\tbreak;\n"
        f"{indent}\t\t\tusleep(50000);\n"
        f"{indent}\t\t}}\n"
        f"{indent}\t}}\n"
        f"{indent}\tDataManager::SetValue(TW_IS_ENCRYPTED, 1);\n"
        f"{indent}\tDecrypt_Data();\n"
        f"{indent}#endif"
    )
    src = src[: m.start()] + replacement + src[m.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched vendor crypto startup before Decrypt_Data()")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
