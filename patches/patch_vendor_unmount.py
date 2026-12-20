#!/usr/bin/env python3
"""Patch OrangeFox partition.cpp so /vendor can be unmounted manually.

The stock Unisoc Keymaster/Gatekeeper HALs keep files in /vendor mapped while
running, so unmounting /vendor from the Mount page (or CLI) fails with
"Device or resource busy".  Stop those services through the same
twrp.vendor.crypto property init rule used by Format Data, and restart them
when /vendor is mounted again so keystore2 keeps working.
"""

import sys


OLD_UNMOUNT = (
    "\tif (Is_Mounted()) {\n"
    "\t\tint never_unmount_system;\n"
)

NEW_UNMOUNT = (
    "\tif (Is_Mounted()) {\n"
    "\t\t// RMX3269: stop vendor Keymaster/Gatekeeper HALs that keep /vendor busy.\n"
    "\t\tif (Mount_Point == \"/vendor\") {\n"
    "\t\t\tif (android::base::GetProperty(\"twrp.vendor.crypto\", \"\") != \"0\")\n"
    "\t\t\t\tproperty_set(\"twrp.vendor.crypto\", \"0\");\n"
    "\t\t\tfor (int vendor_wait = 0; vendor_wait < 100; ++vendor_wait) {\n"
    "\t\t\t\tstd::string vendor_km = android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\");\n"
    "\t\t\t\tstd::string vendor_gk = android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\");\n"
    "\t\t\t\tstd::string vendor_ks = android::base::GetProperty(\"init.svc.keystore2\", \"\");\n"
    "\t\t\t\tif ((vendor_km.empty() || vendor_km == \"stopped\") &&\n"
    "\t\t\t\t    (vendor_gk.empty() || vendor_gk == \"stopped\") &&\n"
    "\t\t\t\t    (vendor_ks.empty() || vendor_ks == \"stopped\"))\n"
    "\t\t\t\t\tbreak;\n"
    "\t\t\t\tusleep(50000);\n"
    "\t\t\t}\n"
    "\t\t\tusleep(200000);\n"
    "\t\t}\n"
    "\t\tint never_unmount_system;\n"
)

OLD_MOUNT_EXIT = (
    "\tif (!Symlink_Mount_Point.empty()/* && Symlink_Mount_Point != \"/sdcard\"*/) {\n"
    "\t\tif (!Bind_Mount(false))\n"
    "\t\t\treturn false;\n"
    "\t}\n"
    "\treturn true;\n"
    "}\n"
    "\n"
    "bool TWPartition::Bind_Mount(bool Display_Error) {\n"
)

NEW_MOUNT_EXIT = (
    "\tif (!Symlink_Mount_Point.empty()/* && Symlink_Mount_Point != \"/sdcard\"*/) {\n"
    "\t\tif (!Bind_Mount(false))\n"
    "\t\t\treturn false;\n"
    "\t}\n"
    "\tif (Mount_Point == \"/vendor\" &&\n"
    "\t    android::base::GetProperty(\"twrp.vendor.crypto\", \"\") == \"0\" &&\n"
    "\t    android::base::GetBoolProperty(\"twrp.vendor.crypto.ready\", false)) {\n"
    "\t\t// RMX3269: restart vendor crypto HALs after /vendor is remounted.\n"
    "\t\tproperty_set(\"twrp.vendor.crypto\", \"1\");\n"
    "\t\tfor (int vendor_wait = 0; vendor_wait < 200; ++vendor_wait) {\n"
    "\t\t\tstd::string vendor_km = android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\");\n"
    "\t\t\tstd::string vendor_gk = android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\");\n"
    "\t\t\tstd::string vendor_ks = android::base::GetProperty(\"init.svc.keystore2\", \"\");\n"
    "\t\t\tif (vendor_km == \"running\" && vendor_gk == \"running\" && vendor_ks == \"running\")\n"
    "\t\t\t\tbreak;\n"
    "\t\t\tusleep(50000);\n"
    "\t\t}\n"
    "\t}\n"
    "\treturn true;\n"
    "}\n"
    "\n"
    "bool TWPartition::Bind_Mount(bool Display_Error) {\n"
)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <partition.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "RMX3269: stop vendor Keymaster/Gatekeeper HALs" in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_UNMOUNT) != 1:
        print(
            f"{path}: expected exactly 1 TWPartition::UnMount anchor, "
            f"found {src.count(OLD_UNMOUNT)}",
            file=sys.stderr,
        )
        return 1
    if src.count(OLD_MOUNT_EXIT) != 1:
        print(
            f"{path}: expected exactly 1 TWPartition::Mount exit anchor, "
            f"found {src.count(OLD_MOUNT_EXIT)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_UNMOUNT, NEW_UNMOUNT, 1)
    src = src.replace(OLD_MOUNT_EXIT, NEW_MOUNT_EXIT, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched vendor unmount/remount HAL handling")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
