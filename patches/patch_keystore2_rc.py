#!/usr/bin/env python3
"""Install the recovery-safe keystore2 init rule.

AOSP/OrangeFox install keystore2.rc from more than one place (the Soong
keystore2 module and bootable/recovery/etc/init).  The stock recovery rule
starts keystore2 at late-init, before /vendor is mounted; on this device
keystore2 connects to the TEE Keymaster HAL during startup and would crash
until the vendor HAL exists.

This script replaces the rule with a disabled service definition whose
database lives on tmpfs; it is started explicitly by vendor.crypto-services.rc
after partitionmanager has mounted /vendor.
"""

import os
import sys

MARKER = "RMX3269 recovery keystore2"
CONTENT = f"""# {MARKER}: database on tmpfs, started after the vendor Keymaster HAL is up.
# vendor.crypto-services.rc starts this service immediately before
# Decrypt_Data(), after partitionmanager has mounted /vendor.

service keystore2 /system/bin/keystore2 /tmp/misc/keystore
    class early_hal
    user root
    group keystore readproc log
    writepid /dev/cpuset/foreground/tasks
    disabled
    seclabel u:r:recovery:s0
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(f"usage: {sys.argv[0]} <keystore2.rc> [...]", file=sys.stderr)
        return 2

    rc = 0
    for path in sys.argv[1:]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                current = f.read()
        except OSError as e:
            print(f"{path}: {e}", file=sys.stderr)
            rc = 1
            continue

        if current == CONTENT:
            print(f"{path}: already patched")
            continue

        # Refuse to silently overwrite a file that is not a keystore2 rule.
        if "service keystore2" not in current:
            print(f"{path}: does not look like keystore2.rc, refusing to overwrite", file=sys.stderr)
            rc = 1
            continue

        mode = os.stat(path).st_mode & 0o777
        with open(path, "w", encoding="utf-8") as f:
            f.write(CONTENT)
        os.chmod(path, mode)
        print(f"{path}: installed recovery keystore2 rule")

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
