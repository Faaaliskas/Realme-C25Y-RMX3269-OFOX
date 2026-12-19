#!/usr/bin/env python3
"""Keep Android 12 first-stage init from breaking a normal boot on RMX3269.

The RMX3269 boot image is a recovery-as-boot image: it contains OrangeFox's
Android 12 recovery ramdisk and the stock Android 11 kernel. On a normal boot
the bootloader passes androidboot.force_normal_boot=1, so Android 12 init
switches root to /first_stage_ramdisk and then to the stock Android 11
/system.

Android 12 init always mounts a tmpfs on /second_stage_resources and copies
the ramdisk build.prop there. SwitchRoot("/system") then tries to move that
mount into /system/second_stage_resources. The stock Android 11 system image
does not contain that directory, and /system is mounted read-only, so the
mkdir fails and SwitchRoot aborts with:

    Unable to move mount at '/second_stage_resources': No such file or directory

The ramdisk build.prop is only needed by the Android 12 recovery second stage.
Skip the tmpfs mount and the copy when force_normal_boot is set; recovery mode
keeps the original behavior.
"""

import sys


OLD_MOUNT = '''    // /second_stage_resources is used to preserve files from first to second
    // stage init
    CHECKCALL(mount("tmpfs", kSecondStageRes, "tmpfs", MS_NOEXEC | MS_NOSUID | MS_NODEV,
                    "mode=0755,uid=0,gid=0"))
'''

NEW_MOUNT = '''    // /second_stage_resources is used to preserve files from first to second
    // stage init.
    //
    // RMX3269: when force_normal_boot is set, init switches to
    // /first_stage_ramdisk and later to the stock Android 11 /system. That
    // system image has no /second_stage_resources directory and is read-only,
    // so moving this tmpfs into /system makes SwitchRoot abort. Recovery mode
    // still needs the resources, so only skip them on a normal boot.
    if (!ForceNormalBoot(cmdline, bootconfig)) {
        CHECKCALL(mount("tmpfs", kSecondStageRes, "tmpfs", MS_NOEXEC | MS_NOSUID | MS_NODEV,
                        "mode=0755,uid=0,gid=0"))
    } else {
        LOG(INFO) << "RMX3269: skipping /second_stage_resources for normal boot";
    }
'''

OLD_COPY = '''    if (access(kBootImageRamdiskProp, F_OK) == 0) {
'''

NEW_COPY = '''    if (!ForceNormalBoot(cmdline, bootconfig) &&
        access(kBootImageRamdiskProp, F_OK) == 0) {
'''

MARKER = "RMX3269: when force_normal_boot is set"


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <first_stage_init.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_MOUNT) != 1:
        print(
            f"{path}: expected exactly 1 /second_stage_resources mount block, "
            f"found {src.count(OLD_MOUNT)}",
            file=sys.stderr,
        )
        return 1
    if src.count(OLD_COPY) != 1:
        print(
            f"{path}: expected exactly 1 ramdisk build.prop copy block, "
            f"found {src.count(OLD_COPY)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_MOUNT, NEW_MOUNT, 1)
    src = src.replace(OLD_COPY, NEW_COPY, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched first-stage init for normal boot from recovery-as-boot")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
