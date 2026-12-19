#!/usr/bin/env python3
"""Create the fscrypt session keyring on demand in recovery vold.

On a normal Android boot, init's fs_mgr_mount_all() path calls
FscryptInstallKeyring() (init/fscrypt_init_extensions.cpp) once it detects
metadata-encrypted /data. Recovery mounts and decrypts /data itself, so that
init path never runs and the "fscrypt" keyring does not exist.

installKey() installs the DE key into /data via FS_IOC_ADD_ENCRYPTION_KEY and
then calls installProvisioningKey(), which looks up the "fscrypt" keyring with
keyctl_search(). Without the keyring, installKey() returns false, vold retries
with wrappedkey exportKey (which this Trusty Keymaster rejects with -33), and
recovery aborts FBE decryption with "Unable to decrypt FBE device".

Create the keyring lazily, matching init/fscrypt_init_extensions.cpp.
"""

import sys


MARKER = "OrangeFox RMX3269: recovery decrypts /data itself"

NEEDLE = """static bool fscryptKeyring(key_serial_t* device_keyring) {
    *device_keyring = keyctl_search(KEY_SPEC_SESSION_KEYRING, "keyring", "fscrypt", 0);
    if (*device_keyring == -1) {
        PLOG(ERROR) << "Unable to find device keyring";
        return false;
    }
    return true;
}"""

REPLACEMENT = """static bool fscryptKeyring(key_serial_t* device_keyring) {
    *device_keyring = keyctl_search(KEY_SPEC_SESSION_KEYRING, "keyring", "fscrypt", 0);
    if (*device_keyring == -1) {
        // OrangeFox RMX3269: recovery decrypts /data itself instead of running
        // init's fs_mgr_mount_all() path, so FscryptInstallKeyring() never
        // creates the session keyring used for fscrypt provisioning keys.
        // Create it lazily on demand, matching init/fscrypt_init_extensions.cpp.
        *device_keyring = add_key("keyring", "fscrypt", nullptr, 0, KEY_SPEC_SESSION_KEYRING);
        if (*device_keyring == -1) {
            PLOG(ERROR) << "Unable to find or create device keyring";
            return false;
        }
        LOG(INFO) << "Created fscrypt keyring with id " << *device_keyring;
    }
    return true;
}"""


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <KeyUtil.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(NEEDLE) != 1:
        print(
            f"{path}: expected exactly 1 fscryptKeyring() block, found {src.count(NEEDLE)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(NEEDLE, REPLACEMENT, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched fscrypt keyring creation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
