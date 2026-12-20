#!/usr/bin/env python3
"""Use an existing logical partition slot when the active slot has none.

RMX3269's super partition only has extents for the _a logical partitions
(system_a, system_ext_a, vendor_a, product_a), while misc/bootctrl can mark
slot _b active.  fs_mgr_update_logical_partition() then fails for system_b,
system_ext_b, vendor_b and product_b, erasing /vendor and /system from
recovery's partition list and breaking decryption.

When the active-slot mapping is missing, fall back to the opposite slot's
existing device-mapper mapping.  This only resolves existing mappings; it
never writes super metadata, misc, or vbmeta.
"""

import sys


OLD_BLOCK = (
    "    fstab.emplace_back(fstabEntry);\n"
    "    if (!fs_mgr_update_logical_partition(&fstabEntry)) {\n"
    "        LOGINFO(\"unable to update logical partition: %s\\n\", twrpPart->Get_Mount_Point().c_str());\n"
    "        return false;\n"
    "    }\n"
)

NEW_BLOCK = (
    "    fstab.emplace_back(fstabEntry);\n"
    "    if (!fs_mgr_update_logical_partition(&fstabEntry)) {\n"
    "#ifdef AB_OTA_UPDATER\n"
    "        // RMX3269: fallback logical partition slot.\n"
    "        // The active slot may have zero-length logical partitions in super\n"
    "        // (for example active _b with only _a extents).  Use the other\n"
    "        // slot's existing mapping instead of dropping /vendor or /system.\n"
    "        std::string active_suffix = PartitionManager.Get_Active_Slot_Suffix();\n"
    "        std::string fallback_suffix = (active_suffix == \"_a\") ? \"_b\" : \"_a\";\n"
    "        fstabEntry.blk_device = bare_partition_name + fallback_suffix;\n"
    "        if (!fs_mgr_update_logical_partition(&fstabEntry)) {\n"
    "            LOGINFO(\"unable to update logical partition: %s\\n\", twrpPart->Get_Mount_Point().c_str());\n"
    "            return false;\n"
    "        }\n"
    "        LOGINFO(\"RMX3269: active slot %s has no %s mapping; using %s for %s\\n\",\n"
    "                active_suffix.c_str(), blk_device_partition.c_str(),\n"
    "                fstabEntry.blk_device.c_str(), twrpPart->Get_Mount_Point().c_str());\n"
    "#else\n"
    "        LOGINFO(\"unable to update logical partition: %s\\n\", twrpPart->Get_Mount_Point().c_str());\n"
    "        return false;\n"
    "#endif\n"
    "    }\n"
)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <partitionmanager.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "RMX3269: fallback logical partition slot" in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_BLOCK) != 1:
        print(
            f"{path}: expected exactly 1 Prepare_Super_Volume lookup block, "
            f"found {src.count(OLD_BLOCK)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_BLOCK, NEW_BLOCK, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched Prepare_Super_Volume logical slot fallback")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
