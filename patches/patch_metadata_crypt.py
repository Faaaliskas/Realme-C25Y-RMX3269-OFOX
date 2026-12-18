#!/usr/bin/env python3
"""Patch OrangeFox system/vold MetadataCrypt.cpp for recovery keymaster timing.

In recovery, keystore2/vendor keymaster can still be starting when metadata
decryption begins. Retry unwrapping an existing metadata key instead of
failing on the first keystore2 error.
"""

import sys


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <MetadataCrypt.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "OrangeFox RMX3269: keystore2" in src:
        print(f"{path}: already patched")
        return 0

    needle = (
        '    auto temp = metadata_key_dir + "/tmp";\n'
        "    return retrieveOrGenerateKey(dir, temp, kEmptyAuthentication, gen, key);"
    )
    if src.count(needle) != 1:
        print(
            f"{path}: expected exactly 1 metadata key retrieval block, "
            f"found {src.count(needle)}",
            file=sys.stderr,
        )
        return 1

    replacement = (
        '    auto temp = metadata_key_dir + "/tmp";\n'
        "    // OrangeFox RMX3269: keystore2/vendor keymaster may still be starting.\n"
        "    // Retry unwrapping an existing metadata key before failing decryption.\n"
        "    // MkdirsSync(dir, 0700) creates only the parent directory, so pathExists(dir)\n"
        "    // is true exactly when a previously stored metadata key exists.\n"
        "    if (!pathExists(dir))\n"
        "        return retrieveOrGenerateKey(dir, temp, kEmptyAuthentication, gen, key);\n"
        "    for (int attempt = 0; attempt < 30; ++attempt) {\n"
        "        if (retrieveOrGenerateKey(dir, temp, kEmptyAuthentication, gen, key))\n"
        "            return true;\n"
        "        if (attempt < 29) sleep(1);\n"
        "    }\n"
        "    return false;"
    )
    src = src.replace(needle, replacement, 1)

    if "#include <unistd.h>" not in src:
        include_needle = "#include <sys/types.h>"
        if include_needle not in src:
            print(f"{path}: include anchor not found", file=sys.stderr)
            return 1
        src = src.replace(include_needle, include_needle + "\n#include <unistd.h>", 1)

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched metadata key retrieval retry")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
