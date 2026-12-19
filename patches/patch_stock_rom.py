#!/usr/bin/env python3
"""Simplify ROM label to just show SDK and Android version."""

import sys

MARKER = "fox_rom_sdk=* ROM SDK"

OLD_BLOCK = """  \tif (fox_is_miui_rom_installed == "1" || TWFunc::Fox_Property_Get("orangefox.miui.rom") == "1")
     \t  {
  \t     Fox_Current_ROM_IsMIUI = 1;
  \t     gui_msg(Msg("fox_miui_rom=* MIUI ROM (SDK:{1}, {2})")(rom_sdk)(sdknum_to_text(rom_sdk).c_str()));
          } 
  \telse if (rom_desc.rfind("RMX326", 0) == 0 || finger_print.rfind("realme/", 0) == 0)
     \t  {
     \t     gui_msg(Msg("fox_stock_rom=* Stock ROM (SDK:{1}, {2})")(rom_sdk)(sdknum_to_text(rom_sdk).c_str()));
    \t  }
  \telse
     \t  {
     \t     gui_msg(Msg("fox_custom_rom=* Custom ROM (SDK:{1}, {2})")(rom_sdk)(sdknum_to_text(rom_sdk).c_str()));
    \t  }
"""

NEW_BLOCK = """  \tgui_msg(Msg("fox_rom_sdk=* ROM SDK:{1} ({2})")(rom_sdk)(sdknum_to_text(rom_sdk).c_str()));
"""


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <twrp-functions.cpp>", file=sys.stderr)
        return 2

    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"{path}: already patched")
        return 0

    if src.count(OLD_BLOCK) != 1:
        print(
            f"{path}: expected exactly 1 MIUI/stock/custom ROM label block, "
            f"found {src.count(OLD_BLOCK)}",
            file=sys.stderr,
        )
        return 1

    src = src.replace(OLD_BLOCK, NEW_BLOCK, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"{path}: simplified ROM label to SDK + Android version only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
