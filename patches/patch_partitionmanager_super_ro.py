#!/usr/bin/env python3
"""Keep OrangeFox dynamic (super) partitions read-only.

OrangeFox calls Mount_Super_Toggle("0") during startup when the
tw_mount_system_ro setting has its default value. That loop probes every
logical partition with ReMount_RW(). On RMX3269, system/system_ext/product
are ext4 images verified by stock AVB/dm-verity. Even an empty read-write
mount updates the ext4 superblock (s_mtime, s_wtime, s_mnt_count,
s_last_mounted, s_kbytes_written), invalidating their dm-verity hashes.
Android's first-stage init then fails with "dm-verity device corrupted".

Force Mount_Super_Toggle to keep super partitions read-only so the
verity-protected filesystems stay byte-identical to stock.
"""

import sys


OLD_BLOCK = (
    '\t\t\tif (arg == "0" && (*iter)->ReMount_RW(false)) {\t// Check the possibility of mounting in r/w, keep Mount_Read_Only flag if unable to mount\n'
    '\t\t\t\t(*iter)->Change_Mount_Read_Only(false);\n'
    '\t\t\t\tfound_rw = true;\n'
    '\t\t\t} else {\n'
    '\t\t\t\t(*iter)->Change_Mount_Read_Only(true);\n'
    '\t\t\t}\n'
)

NEW_BLOCK = (
    '\t\t\t// RMX3269: never probe/remount super partitions read-write.\n'
    '\t\t\t// A read-write ext4 mount updates superblock fields even when\n'
    '\t\t\t// nothing is written, which breaks AVB/dm-verity on stock vbmeta.\n'
    '\t\t\tLOGINFO("Keeping super partition %s read-only to preserve dm-verity\\n", (*iter)->Mount_Point.c_str());\n'
    '\t\t\t(*iter)->Change_Mount_Read_Only(true);\n'
)

MARKER = "Keeping super partition %s read-only to preserve dm-verity"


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

    if src.count(OLD_BLOCK) != 1:
        print(
            f"{path}: expected exactly 1 Mount_Super_Toggle rw-probe block, "
            f"found {src.count(OLD_BLOCK)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_BLOCK, NEW_BLOCK, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched Mount_Super_Toggle to keep super partitions read-only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
