#!/usr/bin/env python3
"""Make vendor crypto services ready before TWPartitionManager::Decrypt_Device().

Setup_Fstab_Partitions() mounts /vendor for metadata decryption and then
UnMount_Main_Partitions() unmounts it again.  The vendor Keymaster/Gatekeeper
HALs are stopped by TWPartition::UnMount() so /vendor can be released, which
also means they must be started again before keystore2 can unwrap the FBE key.

Mount /vendor, restart the vendor crypto services through the
twrp.vendor.crypto init rule when needed, and wait for Keymaster, Gatekeeper,
keystore2 and its binder service before returning to the caller.
"""

import sys

MARKER = "RMX3269: ensure vendor crypto before Decrypt_Device"
INCLUDE_OLD = "#include <android-base/properties.h>\n"
INCLUDE_NEW = (
    INCLUDE_OLD
    + "#include <android/binder_manager.h>\n"
    + "#include <android/binder_auto_utils.h>\n"
)

FUNC_OLD = (
    "int TWPartitionManager::Decrypt_Device(string Password, int user_id) {\n"
    "#ifdef TW_INCLUDE_CRYPTO\n"
)

FUNC_NEW = FUNC_OLD + (
    "  // RMX3269: ensure vendor crypto before Decrypt_Device\n"
    "  // /vendor was unmounted and its Keymaster/Gatekeeper HALs were stopped\n"
    "  // after Setup_Fstab_Partitions(). Restart them before keystore2 is\n"
    "  // asked to unwrap the FBE key, even when /vendor is already mounted.\n"
    "  {\n"
    "    TWPartition* rmx_vendor = Find_Partition_By_Path(\"/vendor\");\n"
    "    if (rmx_vendor != nullptr) {\n"
    "      if (!rmx_vendor->Is_Mounted() && !rmx_vendor->Mount(true)) {\n"
    "        LOGERR(\"RMX3269: unable to mount /vendor for FBE decryption\\n\");\n"
    "        return -1;\n"
    "      }\n"
    "      auto rmx_keystore_ready = []() -> bool {\n"
    "        ndk::SpAIBinder rmx_binder(AServiceManager_checkService(\n"
    "            \"android.system.keystore2.IKeystoreService/default\"));\n"
    "        return rmx_binder.get() != nullptr;\n"
    "      };\n"
    "      auto rmx_vendor_ready = [&]() -> bool {\n"
    "        return android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\") == \"running\" &&\n"
    "               android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\") == \"running\" &&\n"
    "               android::base::GetProperty(\"init.svc.keystore2\", \"\") == \"running\" &&\n"
    "               rmx_keystore_ready();\n"
    "      };\n"
    "      if (!rmx_vendor_ready()) {\n"
    "        property_set(\"twrp.vendor.crypto\", \"0\");\n"
    "        for (int rmx_wait = 0; rmx_wait < 100; ++rmx_wait) {\n"
    "          std::string rmx_km = android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\");\n"
    "          std::string rmx_gk = android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\");\n"
    "          std::string rmx_ks = android::base::GetProperty(\"init.svc.keystore2\", \"\");\n"
    "          if ((rmx_km.empty() || rmx_km == \"stopped\") &&\n"
    "              (rmx_gk.empty() || rmx_gk == \"stopped\") &&\n"
    "              (rmx_ks.empty() || rmx_ks == \"stopped\"))\n"
    "            break;\n"
    "          usleep(50000);\n"
    "        }\n"
    "        property_set(\"twrp.vendor.crypto\", \"1\");\n"
    "        bool rmx_ready = false;\n"
    "        for (int rmx_wait = 0; rmx_wait < 200; ++rmx_wait) {\n"
    "          if (rmx_vendor_ready()) {\n"
    "            rmx_ready = true;\n"
    "            break;\n"
    "          }\n"
    "          usleep(50000);\n"
    "        }\n"
    "        if (!rmx_ready) {\n"
    "          bool rmx_hal_running =\n"
    "              android::base::GetProperty(\"init.svc.vendor.unisoc.keymaster-4-1\", \"\") == \"running\" &&\n"
    "              android::base::GetProperty(\"init.svc.vendor.gatekeeper-1-0\", \"\") == \"running\";\n"
    "          if (rmx_hal_running) {\n"
    "            LOGERR(\"RMX3269: keystore2 not ready; restarting keystore2\\n\");\n"
    "            property_set(\"ctl.stop\", \"keystore2\");\n"
    "            usleep(200000);\n"
    "            property_set(\"ctl.start\", \"keystore2\");\n"
    "            for (int rmx_wait = 0; rmx_wait < 100; ++rmx_wait) {\n"
    "              if (rmx_keystore_ready()) {\n"
    "                rmx_ready = true;\n"
    "                break;\n"
    "              }\n"
    "              usleep(50000);\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "        if (!rmx_ready) {\n"
    "          LOGERR(\"RMX3269: vendor crypto services not ready; aborting FBE decryption\\n\");\n"
    "          return -1;\n"
    "        }\n"
    "      }\n"
    "      LOGINFO(\"RMX3269: /vendor ready for FBE decryption\\n\");\n"
    "    } else {\n"
    "      LOGERR(\"RMX3269: /vendor partition not found; aborting FBE decryption\\n\");\n"
    "      return -1;\n"
    "    }\n"
    "  }\n"
)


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

    if src.count(FUNC_OLD) != 1:
        print(
            f"{path}: expected exactly 1 Decrypt_Device header, "
            f"found {src.count(FUNC_OLD)}",
            file=sys.stderr,
        )
        return 1
    if src.count(INCLUDE_OLD) != 1:
        print(
            f"{path}: expected exactly 1 android-base/properties include, "
            f"found {src.count(INCLUDE_OLD)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(INCLUDE_OLD, INCLUDE_NEW, 1)
    src = src.replace(FUNC_OLD, FUNC_NEW, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: patched vendor crypto readiness before Decrypt_Device()")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
