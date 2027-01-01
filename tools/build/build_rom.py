"""Assemble build/Prince of Tennis 2005 - Crystal Drive (EN).nds from verified JP ROM + patches.

Strictly validates the source ROM identity and treats every expected patched
overlay and graphics archive as mandatory (no silent skips).
"""
import argparse
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_rom import DEFAULT_ROM, crc16_modbus, validate_source_rom

WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
BUILD_DIR = os.path.join(ROOT, "build")
OUT_ROM = os.path.join(BUILD_DIR, "Prince of Tennis 2005 - Crystal Drive (EN).nds")

EXPECTED_GFX_ARCHIVES = [
    ("data/title/title.narc", os.path.join(WORK, "gfx_en_packed", "title", "title.narc")),
    ("data/wlink/wlink.narc", os.path.join(WORK, "gfx_en_packed", "wlink", "wlink.narc")),
    ("data/shop/BUY.narc", os.path.join(WORK, "gfx_en_packed", "shop", "BUY.narc")),
    ("data/shop/EXIT.narc", os.path.join(WORK, "gfx_en_packed", "shop", "EXIT.narc")),
    ("data/shop/OK.narc", os.path.join(WORK, "gfx_en_packed", "shop", "OK.narc")),
    ("data/shop/WC.narc", os.path.join(WORK, "gfx_en_packed", "shop", "WC.narc")),
    ("data/shop/YES.narc", os.path.join(WORK, "gfx_en_packed", "shop", "YES.narc")),
    ("data/shop/shop_common_obj.narc", os.path.join(WORK, "gfx_en_packed", "shop", "shop_common_obj.narc")),
    ("data/shop/shop_under_common_obj.narc", os.path.join(WORK, "gfx_en_packed", "shop", "shop_under_common_obj.narc")),
    ("data/shop/shop_name_obj.narc", os.path.join(WORK, "gfx_en_packed", "shop", "shop_name_obj.narc")),
    ("data/shop/ut_bg02.narc", os.path.join(WORK, "gfx_en_packed", "shop", "ut_bg02.narc")),
    ("data/shop/ut_bg03.narc", os.path.join(WORK, "gfx_en_packed", "shop", "ut_bg03.narc")),
    ("data/shop/ut_bg04.narc", os.path.join(WORK, "gfx_en_packed", "shop", "ut_bg04.narc")),
]
EXPECTED_MENU_MAPS = [
    ("data/menu/OPTION2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "OPTION2005MAP.bin")),
    ("data/menu/LzOPTION2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzOPTION2005MAP.bin")),
    ("data/menu/Rule2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "Rule2005MAP.bin")),
    ("data/menu/LzRule2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzRule2005MAP.bin")),
    ("data/menu/Edit2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "Edit2005MAP.bin")),
    ("data/menu/LzEdit2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzEdit2005MAP.bin")),
    ("data/menu/Mode2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "Mode2005MAP.bin")),
    ("data/menu/MenuINTO2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "MenuINTO2005MAP.bin")),
    ("data/menu/ALL2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "ALL2005MAP.bin")),
    ("data/menu/NameEntry2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "NameEntry2005MAP.bin")),
    ("data/menu/LzNameEntry2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzNameEntry2005MAP.bin")),
    ("data/menu/GroupSelect2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "GroupSelect2005MAP.bin")),
    ("data/menu/LzGroupSelect2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzGroupSelect2005MAP.bin")),
    ("data/menu/Score2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "Score2005MAP.bin")),
    ("data/menu/LzScore2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzScore2005MAP.bin")),
    ("data/menu/Vs2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "Vs2005MAP.bin")),
    ("data/menu/LzVs2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzVs2005MAP.bin")),
    ("data/menu/GalleryTop2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "GalleryTop2005MAP.bin")),
    ("data/menu/LzContinue2005MAP.bin", os.path.join(WORK, "gfx_en_packed", "menu", "LzContinue2005MAP.bin")),
]
EXPECTED_OVLS = (4, 5, 6)
SAFE_OVERLAY_RAM_END = 0x02104000


def align_up(val, align=0x200):
    return (val + align - 1) & ~(align - 1)


def build_rom(src_rom_path=DEFAULT_ROM, out_rom_path=OUT_ROM):
    if not os.path.isfile(src_rom_path):
        raise FileNotFoundError(f"Source ROM not found: {src_rom_path}")

    with open(src_rom_path, "rb") as f:
        rom = bytearray(f.read())

    # Strict source ROM identity check before touching a byte
    src_sha256 = validate_source_rom(rom)
    print(f"Verified source JP ROM SHA-256={src_sha256}")

    # Verify all required inputs exist upfront (hard fail — never skip!)
    missing = []
    for oid in EXPECTED_OVLS:
        p = os.path.join(WORK, f"ovl_{oid:02d}_patched.bin")
        if not os.path.isfile(p):
            missing.append(p)
    for _, local_path in EXPECTED_GFX_ARCHIVES + EXPECTED_MENU_MAPS:
        if not os.path.isfile(local_path):
            missing.append(local_path)
    if missing:
        raise FileNotFoundError("Missing required build inputs:\n  " + "\n  ".join(missing))

    os.makedirs(os.path.dirname(out_rom_path), exist_ok=True)
    with open(os.path.join(WORK, "rom_meta.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)

    fat_off = meta["fat"]["off"]
    fat_count = meta["fat"]["count"]
    ovl9_off = meta["ovl9"]["off"]
    banner_off = meta["banner_off"]

    max_used = max(
        banner_off + 0x840,
        meta["fnt"]["off"] + meta["fnt"]["len"],
        fat_off + meta["fat"]["len"],
        meta["arm9"]["off"] + meta["arm9"]["len"],
        meta["arm7"]["off"] + meta["arm7"]["len"],
        ovl9_off + meta["ovl9"]["len"],
    )
    for fid in range(fat_count):
        _, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if e > max_used:
            max_used = e
    append_pos = align_up(max_used, 0x200)
    print(f"Source ROM size: 0x{len(rom):X} | max used end: 0x{max_used:X} | free tail starts: 0x{append_pos:X}")

    def replace_fat_file(fid, new_data, label):
        nonlocal append_pos
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        orig_len = e - s
        if len(new_data) <= orig_len:
            rom[s : s + len(new_data)] = new_data
            if len(new_data) < orig_len:
                rom[s + len(new_data) : e] = b"\xFF" * (orig_len - len(new_data))
            struct.pack_into("<II", rom, fat_off + fid * 8, s, s + len(new_data))
            print(f"  [IN-PLACE] fid={fid:3d} {label:32s}: {orig_len:7d} -> {len(new_data):7d} @ 0x{s:07X}")
        else:
            new_s = align_up(append_pos, 0x200)
            new_e = new_s + len(new_data)
            if new_e > len(rom):
                rom.extend(b"\xFF" * (new_e - len(rom)))
            rom[new_s:new_e] = new_data
            struct.pack_into("<II", rom, fat_off + fid * 8, new_s, new_e)
            append_pos = align_up(new_e, 0x200)
            print(f"  [APPENDED] fid={fid:3d} {label:32s}: {orig_len:7d} -> {len(new_data):7d} @ 0x{new_s:07X}")

    # 1. Banner translation + CRC16
    with open(os.path.join(TRANS, "banner.json"), "r", encoding="utf-8") as f:
        bslots = json.load(f)
    banner = bytearray(rom[banner_off : banner_off + 0x840])
    for slot in bslots:
        off = slot["offset"]
        enc = slot["en"].encode("utf-16le")
        assert len(enc) <= 0xFE, f"Banner string too long for {slot['lang']}"
        banner[off : off + 0x100] = enc + b"\x00" * (0x100 - len(enc))
    new_bcrc = crc16_modbus(banner[0x20:0x840])
    struct.pack_into("<H", banner, 0x002, new_bcrc)
    rom[banner_off : banner_off + 0x840] = banner
    print(f"  Banner updated (6 language slots), CRC16=0x{new_bcrc:04X}")

    # 2. Patched overlays (OVL_04, OVL_05, OVL_06) + ARM9 Overlay Table update
    for ovl_info in meta["overlays"]:
        oid = ovl_info["ovl_id"]
        if oid not in EXPECTED_OVLS:
            continue
        p = os.path.join(WORK, f"ovl_{oid:02d}_patched.bin")
        with open(p, "rb") as f:
            data = f.read()
        replace_fat_file(ovl_info["fid"], data, f"ovl_{oid:02d}.bin")
        tbl_off = ovl9_off + oid * 32
        struct.pack_into("<II", rom, tbl_off + 8, len(data), 0)
        end_ram = ovl_info["ram_addr"] + len(data)
        if end_ram > SAFE_OVERLAY_RAM_END:
            raise ValueError(f"OVL_{oid:02d} overflows safe RAM bound: 0x{end_ram:08X}")

    # 3. Patched UI graphics NARCs & menu MAP binaries (all mandatory)
    file_to_fid = {entry["path"]: entry["fid"] for entry in meta["files"]}
    for rom_path, local_path in EXPECTED_GFX_ARCHIVES + EXPECTED_MENU_MAPS:
        with open(local_path, "rb") as f:
            gdata = f.read()
        replace_fat_file(file_to_fid[rom_path], gdata, rom_path)

    # 4. Update declared used ROM size at header 0x80 and ensure clean 0xFF tail padding
    struct.pack_into("<I", rom, 0x80, append_pos)
    target_sz = len(open(src_rom_path, "rb").read())
    while target_sz < len(rom):
        target_sz *= 2
    if len(rom) < target_sz:
        rom.extend(b"\xFF" * (target_sz - len(rom)))
    rom[append_pos:] = b"\xFF" * (len(rom) - append_pos)

    # 5. Recalculate NDS header CRC16 (0x15E over 0x000..0x15D)
    new_hcrc = crc16_modbus(rom[0:0x15E])
    struct.pack_into("<H", rom, 0x15E, new_hcrc)

    with open(out_rom_path, "wb") as f:
        f.write(rom)
    print(f"\nBuilt {out_rom_path}")
    print(f"  Final ROM size: {len(rom)} bytes (0x{len(rom):X}), declared used up to 0x{append_pos:X}")
    print(f"  Header CRC16: 0x{new_hcrc:04X} | Banner CRC16: 0x{new_bcrc:04X}")


def main():
    parser = argparse.ArgumentParser(description="Build translated English NDS ROM.")
    parser.add_argument("--rom", default=DEFAULT_ROM, help="Path to untouched Japanese NDS ROM.")
    parser.add_argument("--out", default=OUT_ROM, help="Output path for patched NDS ROM.")
    args = parser.parse_args()
    build_rom(args.rom, args.out)


if __name__ == "__main__":
    main()
