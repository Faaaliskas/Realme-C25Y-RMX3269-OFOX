#!/usr/bin/env python3
"""Patch OrangeFox partitionmanager.cpp so Format Data can unmap super.

/vendor stays mounted in recovery for FBE metadata decryption and the stock
Unisoc Keymaster/Gatekeeper HALs keep it busy.  Unmap_Super_Devices() then
cannot unmount /vendor or remove its device-mapper partition.  Stop the two
vendor services via init before unmapping, and make a retry after a partial
unmap idempotent.
"""

import sys


OLD_LOG = '\tLOGINFO("Unmap_Super_Devices\\n");\n'
OLD_SLOT_BLOCK = (
    "\t\t\tstd::string blk_device_partition = bare_partition_name;\n"
    "\t\t\tif (DataManager::GetIntValue(\"of_ab_device\") == 1)\n"
    "\t\t\t\tblk_device_partition.append(PartitionManager.Get_Active_Slot_Suffix());\n"
)
NEW_SLOT_BLOCK = (
    "\t\t\tstd::string blk_device_partition = bare_partition_name;\n"
    "\t\t\tif (DataManager::GetIntValue(\"of_ab_device\") == 1) {\n"
    "\t\t\t\tblk_device_partition.append(PartitionManager.Get_Active_Slot_Suffix());\n"
    "\t\t\t\t// RMX3269: use the actual device-mapper name for this partition.\n"
    "\t\t\t\t// If the active slot has no logical partition and recovery fell\n"
    "\t\t\t\t// back to the other slot's mapping, appending the active suffix\n"
    "\t\t\t\t// would try to remove a non-existent partition and leave the\n"
    "\t\t\t\t// real mapping busy.\n"
    "\t\t\t\tstd::string actual_block = (*iter)->Actual_Block_Device;\n"
    "\t\t\t\tstd::string actual_dm_name;\n"
    "\t\t\t\tif (actual_block.find(\"/dev/block/mapper/\") == 0) {\n"
    "\t\t\t\t\tactual_dm_name = actual_block.substr(strlen(\"/dev/block/mapper/\"));\n"
    "\t\t\t\t} else if (actual_block.find(\"/dev/block/dm-\") == 0) {\n"
    "\t\t\t\t\tstd::string dm_name;\n"
    "\t\t\t\t\tif (android::base::ReadFileToString(\"/sys/block/\" + actual_block.substr(strlen(\"/dev/block/\")) + \"/dm/name\", &dm_name))\n"
    "\t\t\t\t\t\tactual_dm_name = android::base::Trim(dm_name);\n"
    "\t\t\t\t}\n"
    "\t\t\t\tif (!actual_dm_name.empty())\n"
    "\t\t\t\t\tblk_device_partition = actual_dm_name;\n"
    "\t\t\t}\n"
)
OLD_DESTROY = "\t\t\tdestroyed = DestroyLogicalPartition(blk_device_partition);\n"

NEW_LOG = (
    '\tLOGINFO("Unmap_Super_Devices\\n");\n'
    "\t// RMX3269: stop vendor Keymaster/Gatekeeper HALs that keep /vendor busy\n"
    "\t// before Format Data tries to unmount it and destroy super partitions.\n"
    "\tif (android::base::GetProperty(\"twrp.vendor.crypto\", \"\") != \"0\")\n"
    "\t\tproperty_set(\"twrp.vendor.crypto\", \"0\");\n"
    "\tfor (int unmap_wait = 0; unmap_wait < 100; ++unmap_wait) {\n"
    "\t\tstd::string km_state = android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\");\n"
    "\t\tstd::string gk_state = android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\");\n"
    "\t\tif ((km_state.empty() || km_state == \"stopped\") &&\n"
    "\t\t    (gk_state.empty() || gk_state == \"stopped\"))\n"
    "\t\t\tbreak;\n"
    "\t\tusleep(50000);\n"
    "\t}\n"
    "\t// Let init finish reaping the stopped processes and closing their\n"
    "\t// /vendor file descriptors before unmounting the logical partitions.\n"
    "\tusleep(200000);\n"
)

NEW_DESTROY = (
    "\t\t\t// A retry after a partial unmap must treat an already-removed\n"
    "\t\t\t// logical partition as success.\n"
    "\t\t\tstd::string dm_path = \"/dev/block/mapper/\" + blk_device_partition;\n"
    "\t\t\tif (access(dm_path.c_str(), F_OK) != 0) {\n"
    "\t\t\t\tLOGINFO(\"logical partition %s is already removed\\n\", blk_device_partition.c_str());\n"
    "\t\t\t\tdestroyed = true;\n"
    "\t\t\t} else {\n"
    "\t\t\t\tdestroyed = DestroyLogicalPartition(blk_device_partition);\n"
    "\t\t\t}\n"
)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <partitionmanager.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "RMX3269: stop vendor Keymaster/Gatekeeper HALs" in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_LOG) != 1:
        print(
            f"{path}: expected exactly 1 Unmap_Super_Devices log marker, "
            f"found {src.count(OLD_LOG)}",
            file=sys.stderr,
        )
        return 1
    if src.count(OLD_DESTROY) != 1:
        print(
            f"{path}: expected exactly 1 DestroyLogicalPartition block, "
            f"found {src.count(OLD_DESTROY)}",
            file=sys.stderr,
        )
        return 1
    if src.count(OLD_SLOT_BLOCK) != 1:
        print(
            f"{path}: expected exactly 1 Unmap_Super_Devices slot block, "
            f"found {src.count(OLD_SLOT_BLOCK)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_LOG, NEW_LOG, 1)
    src = src.replace(OLD_SLOT_BLOCK, NEW_SLOT_BLOCK, 1)
    src = src.replace(OLD_DESTROY, NEW_DESTROY, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched Unmap_Super_Devices vendor unmap handling")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
