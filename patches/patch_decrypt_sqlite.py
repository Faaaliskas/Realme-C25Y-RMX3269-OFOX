#!/usr/bin/env python3
"""Seed the tmpfs keystore directory for keystore2 legacy migration.

OrangeFox starts keystore2 with `/tmp/misc/keystore` as its database path.
keystore2's LegacyBlobLoader looks for legacy `user_*` entries in that same
directory. Upstream `copySqliteDb()` only copies `persistent.sqlite` and
creates/truncates it even when the source file does not exist, so the legacy
loader reports an empty database and never migrates the locksettings key.

Copy `user_*` entries recursively from `/data/misc/keystore` into
`/tmp/misc/keystore` (and the optional `persistent.sqlite` only when its
source exists), without touching `/data/misc/keystore` and without
overwriting already-seeded temp files. Do it before any PIN-path keystore
lookup as well as at the existing startup call site.
"""

import sys

MARKER = "OrangeFox RMX3269: seed /tmp/misc/keystore"

OLD_FUNC = """\tvoid copySqliteDb() {
\t\tstd::string keystore_path = "/tmp/misc/keystore/";
\t\tstd::string dst = keystore_path + "persistent.sqlite";
\t\tstd::string src = "/data/misc/keystore/persistent.sqlite";
\t\tstd::ifstream srcif(src.c_str(), std::ios::binary);
\t\tstd::ofstream dstof(dst.c_str(), std::ios::binary);
\t\tprintf("copying '%s' to '%s'\\n", src.c_str(), dst.c_str());
\t\tdstof << srcif.rdbuf();
\t\tsrcif.close();
\t\tdstof.close();
\t}
"""

NEW_FUNC = """\t// OrangeFox RMX3269: seed /tmp/misc/keystore for keystore2's legacy loader.
\tstatic bool copyKeystoreFileIfMissing(const std::string& src, const std::string& dst) {
\t\tstruct stat dst_st;
\t\tif (lstat(dst.c_str(), &dst_st) == 0)
\t\t\treturn true;
\t\tstd::ifstream in(src.c_str(), std::ios::binary);
\t\tif (!in.is_open()) {
\t\t\tprintf("Failed to open legacy keystore file '%s'\\n", src.c_str());
\t\t\treturn false;
\t\t}
\t\tstd::ofstream out(dst.c_str(), std::ios::binary | std::ios::trunc);
\t\tif (!out.is_open()) {
\t\t\tprintf("Failed to open keystore temp file '%s'\\n", dst.c_str());
\t\t\treturn false;
\t\t}
\t\tchar buffer[16384];
\t\tbool ok = true;
\t\twhile (in) {
\t\t\tin.read(buffer, sizeof(buffer));
\t\t\tstd::streamsize count = in.gcount();
\t\t\tif (count > 0) {
\t\t\t\tout.write(buffer, count);
\t\t\t\tif (!out) {
\t\t\t\t\tok = false;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tif (in.bad())
\t\t\tok = false;
\t\tout.close();
\t\tif (!ok) {
\t\t\tprintf("Failed to copy '%s' to '%s'\\n", src.c_str(), dst.c_str());
\t\t\tunlink(dst.c_str());
\t\t\treturn false;
\t\t}
\t\tstruct stat src_st;
\t\tif (stat(src.c_str(), &src_st) == 0)
\t\t\tchmod(dst.c_str(), src_st.st_mode & 0777);
\t\treturn true;
\t}

\tstatic bool copyKeystoreDirIfMissing(const std::string& src, const std::string& dst) {
\t\tstruct stat dst_st;
\t\tif (lstat(dst.c_str(), &dst_st) == 0) {
\t\t\tif (!S_ISDIR(dst_st.st_mode)) {
\t\t\t\tprintf("Keystore path '%s' exists and is not a directory\\n", dst.c_str());
\t\t\t\treturn false;
\t\t\t}
\t\t} else if (mkdir(dst.c_str(), 0700) != 0 && errno != EEXIST) {
\t\t\tprintf("Failed to create keystore directory '%s': %s\\n", dst.c_str(), strerror(errno));
\t\t\treturn false;
\t\t}
\t\tDIR* dir = opendir(src.c_str());
\t\tif (dir == nullptr) {
\t\t\tprintf("Failed to open legacy keystore directory '%s': %s\\n", src.c_str(), strerror(errno));
\t\t\treturn false;
\t\t}
\t\tbool ok = true;
\t\tstruct dirent* ent;
\t\twhile ((ent = readdir(dir)) != nullptr) {
\t\t\tif (strcmp(ent->d_name, ".") == 0 || strcmp(ent->d_name, "..") == 0)
\t\t\t\tcontinue;
\t\t\tstd::string src_entry = src + "/" + ent->d_name;
\t\t\tstd::string dst_entry = dst + "/" + ent->d_name;
\t\t\tstruct stat src_st;
\t\t\tif (lstat(src_entry.c_str(), &src_st) != 0)
\t\t\t\tcontinue;
\t\t\tif (S_ISDIR(src_st.st_mode))
\t\t\t\tok = copyKeystoreDirIfMissing(src_entry, dst_entry) && ok;
\t\t\telse if (S_ISREG(src_st.st_mode))
\t\t\t\tok = copyKeystoreFileIfMissing(src_entry, dst_entry) && ok;
\t\t}
\t\tclosedir(dir);
\t\treturn ok;
\t}

\tvoid copySqliteDb() {
\t\tstatic bool copied = false;
\t\tif (copied)
\t\t\treturn;
\t\tconst std::string src_dir = "/data/misc/keystore";
\t\tconst std::string dst_dir = "/tmp/misc/keystore";
\t\tif (mkdir(dst_dir.c_str(), 0700) != 0 && errno != EEXIST) {
\t\t\tprintf("Failed to create keystore directory '%s': %s\\n", dst_dir.c_str(), strerror(errno));
\t\t\treturn;
\t\t}
\t\tDIR* dir = opendir(src_dir.c_str());
\t\tif (dir == nullptr) {
\t\t\tprintf("Failed to open keystore directory '%s': %s\\n", src_dir.c_str(), strerror(errno));
\t\t\treturn;
\t\t}
\t\tbool ok = true;
\t\tbool saw_legacy = false;
\t\tstruct dirent* ent;
\t\twhile ((ent = readdir(dir)) != nullptr) {
\t\t\tbool is_legacy_user = strncmp(ent->d_name, "user_", 5) == 0;
\t\t\tbool is_sqlite = strcmp(ent->d_name, "persistent.sqlite") == 0;
\t\t\tif (!is_legacy_user && !is_sqlite)
\t\t\t\tcontinue;
\t\t\tstd::string src = src_dir + "/" + ent->d_name;
\t\t\tstd::string dst = dst_dir + "/" + ent->d_name;
\t\t\tstruct stat src_st;
\t\t\tif (lstat(src.c_str(), &src_st) != 0)
\t\t\t\tcontinue;
\t\t\tif (is_legacy_user && S_ISDIR(src_st.st_mode)) {
\t\t\t\tsaw_legacy = true;
\t\t\t\tprintf("copying legacy keystore '%s' to '%s'\\n", src.c_str(), dst.c_str());
\t\t\t\tok = copyKeystoreDirIfMissing(src, dst) && ok;
\t\t\t} else if (is_sqlite && S_ISREG(src_st.st_mode)) {
\t\t\t\tsaw_legacy = true;
\t\t\t\tprintf("copying '%s' to '%s'\\n", src.c_str(), dst.c_str());
\t\t\t\tok = copyKeystoreFileIfMissing(src, dst) && ok;
\t\t\t}
\t\t}
\t\tclosedir(dir);
\t\tif (ok && saw_legacy)
\t\t\tcopied = true;
\t}
"""

OLD_CALL_SITE = """bool Decrypt_User_Synth_Pass(const userid_t user_id, const std::string& Password) {
\tprintf("Attempting to decrypt user's synthetic password\\n");
"""

NEW_CALL_SITE = """bool Decrypt_User_Synth_Pass(const userid_t user_id, const std::string& Password) {
\tprintf("Attempting to decrypt user's synthetic password\\n");
\t// OrangeFox RMX3269: ensure legacy user_* blobs are present before any
\t// keystore2 lookup for the PIN-based synthetic password.
\tandroid::keystore::copySqliteDb();
"""


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <Decrypt.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_FUNC) != 1:
        print(
            f"{path}: expected exactly 1 copySqliteDb() block, found {src.count(OLD_FUNC)}",
            file=sys.stderr,
        )
        return 1
    src = src.replace(OLD_FUNC, NEW_FUNC, 1)

    if src.count(OLD_CALL_SITE) != 1:
        print(
            f"{path}: expected exactly 1 Decrypt_User_Synth_Pass() header, "
            f"found {src.count(OLD_CALL_SITE)}",
            file=sys.stderr,
        )
        return 1
    src = src.replace(OLD_CALL_SITE, NEW_CALL_SITE, 1)

    if "#include <unistd.h>" not in src:
        include_needle = "#include <sys/types.h>"
        if include_needle not in src:
            print(f"{path}: include anchor not found", file=sys.stderr)
            return 1
        src = src.replace(include_needle, include_needle + "\n#include <unistd.h>", 1)

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: seeded legacy keystore files and added early PIN-path copy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
