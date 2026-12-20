#!/usr/bin/env python3
"""Patch OrangeFox partitionmanager.cpp for RMX3269 recovery crypto startup.

Before metadata decryption, mount /vendor and make sure the vendor
Keymaster/Gatekeeper HALs and keystore2 are actually running.  Starting
keystore2 without /vendor makes keystore2 block forever waiting for the TEE
Keymaster HAL, which in turn deadlocks metadata decryption.  If /vendor is
unavailable, skip decryption cleanly instead of hanging the UI.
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
    lines = [
        "#ifdef TW_INCLUDE_CRYPTO",
        "\t// RMX3269: start vendor crypto before metadata decrypt.",
        "\t// /vendor must be mounted before keystore2/Keymaster start; otherwise",
        "\t// keystore2 waits forever for the vendor HAL and decryption deadlocks.",
        "\tbool rmx_vendor_crypto_ready = false;",
        "\tif (ven) {",
        "\t\tif (!ven->Is_Mounted())",
        "\t\t\tven->Mount(Display_Error);",
        "\t\tif (ven->Is_Mounted()) {",
        "\t\t\tauto rmx_vendor_services_running = []() -> bool {",
        "\t\t\t\treturn android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\") == \"running\" &&",
        "\t\t\t\t       android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\") == \"running\" &&",
        "\t\t\t\t       android::base::GetProperty(\"init.svc.keystore2\", \"\") == \"running\";",
        "\t\t\t};",
        "\t\t\tif (!rmx_vendor_services_running()) {",
        "\t\t\t\tproperty_set(\"twrp.vendor.crypto\", \"0\");",
        "\t\t\t\tfor (int rmx_wait = 0; rmx_wait < 100; ++rmx_wait) {",
        "\t\t\t\t\tstd::string rmx_km = android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\");",
        "\t\t\t\t\tstd::string rmx_gk = android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\");",
        "\t\t\t\t\tstd::string rmx_ks = android::base::GetProperty(\"init.svc.keystore2\", \"\");",
        "\t\t\t\t\tif ((rmx_km.empty() || rmx_km == \"stopped\") &&",
        "\t\t\t\t\t    (rmx_gk.empty() || rmx_gk == \"stopped\") &&",
        "\t\t\t\t\t    (rmx_ks.empty() || rmx_ks == \"stopped\"))",
        "\t\t\t\t\t\tbreak;",
        "\t\t\t\t\tusleep(50000);",
        "\t\t\t\t}",
        "\t\t\t\tproperty_set(\"twrp.vendor.crypto\", \"1\");",
        "\t\t\t\tfor (int rmx_wait = 0; rmx_wait < 200; ++rmx_wait) {",
        "\t\t\t\t\tif (rmx_vendor_services_running())",
        "\t\t\t\t\t\tbreak;",
        "\t\t\t\t\tusleep(50000);",
        "\t\t\t\t}",
        "\t\t\t}",
        "\t\t\trmx_vendor_crypto_ready = rmx_vendor_services_running();",
        "\t\t}",
        "\t}",
        "\tDataManager::SetValue(TW_IS_ENCRYPTED, 1);",
        "\tif (rmx_vendor_crypto_ready) {",
        "\t\tDecrypt_Data();",
        "\t} else {",
        "\t\tLOGERR(\"RMX3269: /vendor unavailable; skipping metadata decryption to avoid keystore2 deadlock\\n\");",
        "\t}",
        "#endif",
    ]
    replacement = "\n".join(indent + line for line in lines)
    src = src[: m.start()] + replacement + src[m.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched vendor crypto startup before Decrypt_Data()")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
