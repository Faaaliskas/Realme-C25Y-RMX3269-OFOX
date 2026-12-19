#!/usr/bin/env python3
"""Keep OrangeFox settings on decrypted device storage while it is writable.

OrangeFox's second ReadSettingsFile() after OrangeFox_Startup() treats
TW_IS_ENCRYPTED + TW_IS_FBE as a failed decryption and switches
tw_settings_path from /data/media to /data/recovery/Fox even when metadata
encryption has mounted /data and /data/media is available read-write. That
loads a stale settings copy and loses user changes.

Only take the fallback path when /data/media is not both readable and
writable.
"""

import sys

MARKER = "OrangeFox RMX3269: keep /data/media/.foxs while writable"

OLD_COND = (
    '  // if decryption fails, try to load/save some settings to /data/recovery/Fox/\n'
    '  if (is_enc == 1 && has_data_media == 1 && '
    '(TWFunc::Path_Exists("/data/unencrypted/key/version") || GetIntValue(TW_IS_FBE) == 1)) {\n'
)

NEW_COND = (
    '  // if decryption fails, try to load/save some settings to /data/recovery/Fox/\n'
    '  // OrangeFox RMX3269: keep /data/media/.foxs while writable\n'
    '  // instead of falling back to stale /data/recovery/Fox settings.\n'
    '  if (is_enc == 1 && has_data_media == 1 && access("/data/media", R_OK | W_OK) != 0 &&\n'
    '      (TWFunc::Path_Exists("/data/unencrypted/key/version") || GetIntValue(TW_IS_FBE) == 1)) {\n'
)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <data.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_COND) != 1:
        print(
            f"{path}: expected exactly 1 ReadSettingsFile fallback condition, "
            f"found {src.count(OLD_COND)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_COND, NEW_COND, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: added /data/media writable guard to settings fallback")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
