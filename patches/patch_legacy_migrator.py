#!/usr/bin/env python3
"""Allow keystore2 legacy migration to load locksettings SELinux keys.

Android 11 stores the synthetic-password key under UID 1000 (AID_SYSTEM) in
the legacy keystore DB (`user_0/1000_USRPKEY_synthetic_password_*`), while
vold requests it with Domain::SELINUX and namespace 103 (NAMESPACE_LOCKSETTINGS).
Upstream OrangeFox/keystore2 only maps SELinux namespace 102 (Wi-Fi) to
AID_WIFI, so the migrated lookup is rejected with KEY_NOT_FOUND.

Map namespace 103 to UID 1000 in with_try_migrate, list_uid, and
bulk_delete_uid, alongside the existing Wi-Fi mapping.
"""

import sys

MARKER = "OrangeFox RMX3269: locksettings SELinux namespace"

OLD_CONSTS = """    const WIFI_NAMESPACE: i64 = 102;
    const AID_WIFI: u32 = 1010;
"""

NEW_CONSTS = """    const WIFI_NAMESPACE: i64 = 102;
    const AID_WIFI: u32 = 1010;
    // OrangeFox RMX3269: locksettings SELinux namespace (103) keys belong to
    // UID 1000 (AID_SYSTEM) in the legacy keystore database.
    const LOCK_SETTINGS_NAMESPACE: i64 = 103;
    const AID_SYSTEM: u32 = 1000;
"""

OLD_LIST_UID = """        let uid = match (domain, namespace) {
            (Domain::APP, namespace) => namespace as u32,
            (Domain::SELINUX, Self::WIFI_NAMESPACE) => Self::AID_WIFI,
            _ => return Ok(Vec::new()),
        };
"""

NEW_LIST_UID = """        let uid = match (domain, namespace) {
            (Domain::APP, namespace) => namespace as u32,
            (Domain::SELINUX, Self::WIFI_NAMESPACE) => Self::AID_WIFI,
            (Domain::SELINUX, Self::LOCK_SETTINGS_NAMESPACE) => Self::AID_SYSTEM,
            _ => return Ok(Vec::new()),
        };
"""

OLD_MIGRATE = """                match *nspace {
                    Self::WIFI_NAMESPACE => Self::AID_WIFI,
                    _ => {
"""

NEW_MIGRATE = """                match *nspace {
                    Self::WIFI_NAMESPACE => Self::AID_WIFI,
                    Self::LOCK_SETTINGS_NAMESPACE => Self::AID_SYSTEM,
                    _ => {
"""

OLD_BULK_DELETE = """        let uid = match (domain, nspace) {
            (Domain::APP, nspace) => nspace as u32,
            (Domain::SELINUX, Self::WIFI_NAMESPACE) => Self::AID_WIFI,
            // Nothing to do.
            _ => return Ok(()),
        };
"""

NEW_BULK_DELETE = """        let uid = match (domain, nspace) {
            (Domain::APP, nspace) => nspace as u32,
            (Domain::SELINUX, Self::WIFI_NAMESPACE) => Self::AID_WIFI,
            (Domain::SELINUX, Self::LOCK_SETTINGS_NAMESPACE) => Self::AID_SYSTEM,
            // Nothing to do.
            _ => return Ok(()),
        };
"""


def replace_once(src: str, path: str, old: str, new: str, label: str) -> str:
    count = src.count(old)
    if count != 1:
        raise RuntimeError(
            f"{path}: expected exactly 1 {label}, found {count}"
        )
    return src.replace(old, new, 1)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <legacy_migrator.rs>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    try:
        src = replace_once(src, path, OLD_CONSTS, NEW_CONSTS, "LegacyMigrator constants block")
        src = replace_once(src, path, OLD_LIST_UID, NEW_LIST_UID, "list_uid namespace mapping")
        src = replace_once(src, path, OLD_MIGRATE, NEW_MIGRATE, "with_try_migrate namespace mapping")
        src = replace_once(src, path, OLD_BULK_DELETE, NEW_BULK_DELETE, "bulk_delete_uid namespace mapping")
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: mapped SELinux namespace 103 to UID 1000 for legacy migration")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
