#!/usr/bin/env python3
"""Patch OrangeFox twrpRepacker.cpp for RMX3269 recovery-as-boot.

"Repack Image / Flash current OrangeFox" builds a cpio archive from the running
root filesystem using /ramdisk-files.txt and /ramdisk-files.sha256sum, which
include files under /vendor from the recovery ramdisk. At runtime TWRP mounts
the real vendor partition over /vendor, hiding those ramdisk files, so cpio
fails with "No such file or directory" and error 1.

The stock code relies on PartitionManager.Is_Mounted_By_Path("/vendor") and
UnMount_By_Path("/vendor", ...). That fails after a failed Format Data, because
Unmap_Super_Devices() erases the /vendor entry from Partitions while the mount
stays active. Unmount /vendor directly using /proc/mounts and umount2(), verify
and pack the ramdisk, then remount /vendor when possible.
"""

import sys

MARKER = "RMX3269: detach /vendor before ramdisk repack"

ORIGINAL = """\tif (PartitionManager.Is_Mounted_By_Path("/vendor") && !PartitionManager.UnMount_By_Path("/vendor", false)) {
\t\t// Try to force umount /vendor
\t\tPartitionManager.UnMount_By_Path("/vendor", false, MNT_FORCE | MNT_DETACH);
\t}

\tPartitionManager.Unlock_Block_Partitions();
\tRepack_Options_struct Repack_Options;
\tRepack_Options.Disable_Verity = false;
\tRepack_Options.Disable_Force_Encrypt = false;
\tRepack_Options.Type = REPLACE_RAMDISK_UNPACKED;
\tRepack_Options.Backup_First = DataManager::GetIntValue("tw_repack_backup_first") != 0;
\t#ifdef OF_FORCE_CHECK_RAMDISK_CHECKSUM
\tstd::string verifyfiles = "cd / && sha256sum --status -c ramdisk-files.sha256sum";
\tif (TWFunc::Exec_Cmd(verifyfiles) != 0) {
\t\t#if defined(BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT) || defined(FOX_VENDOR_BOOT_RECOVERY)
\t\tgui_msg(Msg(msg::kError, "modified_ramdisk_error=ramdisk files have been modified: unable to create ramdisk to flash."));
\t\t#else
\t\tgui_msg(Msg(msg::kError, "modified_ramdisk_error=ramdisk files have been modified: unable to create ramdisk to flash; fastboot boot OrangeFox and try this option again."));
\t\t#endif
\t\treturn false;
\t}
\t#endif

\tstd::string command = "cd / && /system/bin/cpio -H newc -o < ramdisk-files.txt > /tmp/currentramdisk.cpio && /system/bin/gzip -f /tmp/currentramdisk.cpio";
\tif (TWFunc::Exec_Cmd(command) != 0) {
\t\tgui_msg(Msg(msg::kError, "create_ramdisk_error=failed to create ramdisk to flash."));
\t\treturn false;
\t}
\tif (!Repack_Image_And_Flash("/tmp/currentramdisk.cpio.gz", Repack_Options))
\t\treturn false;
       else
\t\treturn true;
"""

REPLACEMENT = """\t// RMX3269: detach /vendor before ramdisk repack. The real vendor partition
\t// hides ramdisk /vendor entries listed in ramdisk-files.txt. PartitionManager
\t// can lose its /vendor entry while the mount is still active, so check
\t// /proc/mounts and unmount directly with MNT_DETACH.
\tstd::string vendor_source, vendor_fstype;
\tauto read_vendor_mount = [&]() {
\t\tvendor_source.clear();
\t\tvendor_fstype.clear();
\t\tFILE* mounts = fopen("/proc/mounts", "r");
\t\tif (!mounts)
\t\t\treturn false;
\t\tchar line[4096];
\t\tbool mounted = false;
\t\twhile (fgets(line, sizeof(line), mounts)) {
\t\t\tchar device[1024], mount_point[1024], fstype[256];
\t\t\tif (sscanf(line, "%1023s %1023s %255s", device, mount_point, fstype) == 3 &&
\t\t\t\t\tstrcmp(mount_point, "/vendor") == 0) {
\t\t\t\tvendor_source = device;
\t\t\t\tvendor_fstype = fstype;
\t\t\t\tmounted = true;
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t\tfclose(mounts);
\t\treturn mounted;
\t};
\tconst bool vendor_was_mounted = read_vendor_mount();
\tconst std::string saved_vendor_source = vendor_source;
\tconst std::string saved_vendor_fstype = vendor_fstype;
\tif (vendor_was_mounted) {
\t\tif (PartitionManager.Is_Mounted_By_Path("/vendor"))
\t\t\tPartitionManager.UnMount_By_Path("/vendor", false);
\t\tif (read_vendor_mount()) {
\t\t\tLOGINFO("RMX3269: detaching /vendor before repacking ramdisk\\n");
\t\t\tif (umount2("/vendor", MNT_DETACH) != 0)
\t\t\t\tLOGERR("RMX3269: unable to detach /vendor: %s\\n", strerror(errno));
\t\t}
\t}
\tif (read_vendor_mount()) {
\t\tLOGERR("RMX3269: /vendor is still mounted, refusing to pack the ramdisk\\n");
\t\tgui_msg(Msg(msg::kError, "create_ramdisk_error=failed to create ramdisk to flash."));
\t\treturn false;
\t}
\tauto remount_vendor = [&]() {
\t\tif (!vendor_was_mounted || read_vendor_mount())
\t\t\treturn;
\t\tif (PartitionManager.Mount_By_Path("/vendor", false) || read_vendor_mount())
\t\t\treturn;
\t\tif (!saved_vendor_source.empty() && !saved_vendor_fstype.empty()) {
\t\t\tif (mount(saved_vendor_source.c_str(), "/vendor", saved_vendor_fstype.c_str(), MS_RDONLY, NULL) != 0)
\t\t\t\tLOGERR("RMX3269: unable to remount /vendor: %s\\n", strerror(errno));
\t\t}
\t};

\tPartitionManager.Unlock_Block_Partitions();
\tRepack_Options_struct Repack_Options;
\tRepack_Options.Disable_Verity = false;
\tRepack_Options.Disable_Force_Encrypt = false;
\tRepack_Options.Type = REPLACE_RAMDISK_UNPACKED;
\tRepack_Options.Backup_First = DataManager::GetIntValue("tw_repack_backup_first") != 0;
\t#ifdef OF_FORCE_CHECK_RAMDISK_CHECKSUM
\tstd::string verifyfiles = "cd / && sha256sum --status -c ramdisk-files.sha256sum";
\tif (TWFunc::Exec_Cmd(verifyfiles) != 0) {
\t\tremount_vendor();
\t\t#if defined(BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT) || defined(FOX_VENDOR_BOOT_RECOVERY)
\t\tgui_msg(Msg(msg::kError, "modified_ramdisk_error=ramdisk files have been modified: unable to create ramdisk to flash."));
\t\t#else
\t\tgui_msg(Msg(msg::kError, "modified_ramdisk_error=ramdisk files have been modified: unable to create ramdisk to flash; fastboot boot OrangeFox and try this option again."));
\t\t#endif
\t\treturn false;
\t}
\t#endif

\tstd::string command = "cd / && /system/bin/cpio -H newc -o < ramdisk-files.txt > /tmp/currentramdisk.cpio && /system/bin/gzip -f /tmp/currentramdisk.cpio";
\tint cpio_ret = TWFunc::Exec_Cmd(command);
\tremount_vendor();
\tif (cpio_ret != 0) {
\t\tgui_msg(Msg(msg::kError, "create_ramdisk_error=failed to create ramdisk to flash."));
\t\treturn false;
\t}
\tif (!Repack_Image_And_Flash("/tmp/currentramdisk.cpio.gz", Repack_Options))
\t\treturn false;
       else
\t\treturn true;
"""


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <twrpRepacker.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(ORIGINAL) != 1:
        print(
            f"{path}: expected exactly 1 Flash_Current_Twrp repack block, "
            f"found {src.count(ORIGINAL)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(ORIGINAL, REPLACEMENT, 1)

    include_anchor = "#include <string>\n"
    includes = (
        "#include <cerrno>\n"
        "#include <cstdio>\n"
        "#include <cstring>\n"
        "#include <string>\n"
        "#include <sys/mount.h>\n"
    )
    if include_anchor not in src:
        print(f"{path}: include anchor not found", file=sys.stderr)
        return 1
    src = src.replace(include_anchor, includes, 1)

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched /vendor detach before ramdisk repack")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
