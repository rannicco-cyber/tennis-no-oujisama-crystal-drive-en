"""Assemble build/Prince of Tennis 2005 - Crystal Drive (EN).nds from untouched source ROM + patches."""
import json
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_ROM = os.path.join(ROOT, "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds")
WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
BUILD_DIR = os.path.join(ROOT, "build")
OUT_ROM = os.path.join(BUILD_DIR, "Prince of Tennis 2005 - Crystal Drive (EN).nds")


def crc16_modbus(data):
    """Standard NDS header/banner CRC-16 (poly 0xA001, init 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def align_up(val, align=0x200):
    return (val + align - 1) & ~(align - 1)


def build_rom():
    os.makedirs(BUILD_DIR, exist_ok=True)
    with open(SRC_ROM, "rb") as f:
        rom = bytearray(f.read())
    with open(os.path.join(WORK, "rom_meta.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)

    fat_off = meta["fat"]["off"]
    fat_count = meta["fat"]["count"]
    ovl9_off = meta["ovl9"]["off"]
    banner_off = meta["banner_off"]

    # Determine highest currently used byte offset across all FAT entries & banner/arm sections
    max_used = max(
        banner_off + 0x840,
        meta["fnt"]["off"] + meta["fnt"]["len"],
        fat_off + meta["fat"]["len"],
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
                # Extend ROM cleanly with 0xFF padding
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
        if oid not in (4, 5, 6):
            continue
        p = os.path.join(WORK, f"ovl_{oid:02d}_patched.bin")
        with open(p, "rb") as f:
            data = f.read()
        replace_fat_file(ovl_info["fid"], data, f"ovl_{oid:02d}.bin")
        # Update ram_sz = len(data), bss_sz = 0 (BSS area preserved zeroed inside file!)
        tbl_off = ovl9_off + oid * 32
        struct.pack_into("<II", rom, tbl_off + 8, len(data), 0)
        end_ram = ovl_info["ram_addr"] + len(data)
        assert end_ram < 0x02104000, f"OVL_{oid:02d} overflows safe RAM bound: 0x{end_ram:08X}"

    # 3. Patched UI graphics NARCs
    file_to_fid = {entry["path"]: entry["fid"] for entry in meta["files"]}
    gfx_map = [
        ("data/title/title.narc", os.path.join(WORK, "gfx_en_packed", "title", "title.narc")),
        ("data/wlink/wlink.narc", os.path.join(WORK, "gfx_en_packed", "wlink", "wlink.narc")),
        ("data/shop/BUY.narc", os.path.join(WORK, "gfx_en_packed", "shop", "BUY.narc")),
        ("data/shop/EXIT.narc", os.path.join(WORK, "gfx_en_packed", "shop", "EXIT.narc")),
        ("data/shop/OK.narc", os.path.join(WORK, "gfx_en_packed", "shop", "OK.narc")),
        ("data/shop/WC.narc", os.path.join(WORK, "gfx_en_packed", "shop", "WC.narc")),
        ("data/shop/YES.narc", os.path.join(WORK, "gfx_en_packed", "shop", "YES.narc")),
    ]
    for rom_path, local_path in gfx_map:
        if os.path.exists(local_path):
            with open(local_path, "rb") as f:
                gdata = f.read()
            replace_fat_file(file_to_fid[rom_path], gdata, rom_path)
        else:
            print(f"  [SKIPPED] missing {local_path}")

    # 4. Update total used ROM size field at header 0x80 and pad to original 64 MB (or next power of 2)
    struct.pack_into("<I", rom, 0x80, append_pos)
    target_sz = len(open(SRC_ROM, "rb").read())
    while target_sz < len(rom):
        target_sz *= 2
    if len(rom) < target_sz:
        rom.extend(b"\xFF" * (target_sz - len(rom)))

    # 5. Recalculate NDS header CRC16 (0x15E over 0x000..0x15D)
    new_hcrc = crc16_modbus(rom[0:0x15E])
    struct.pack_into("<H", rom, 0x15E, new_hcrc)

    with open(OUT_ROM, "wb") as f:
        f.write(rom)
    print(f"\nBuilt {OUT_ROM}")
    print(f"  Final ROM size: {len(rom)} bytes (0x{len(rom):X}), used up to 0x{append_pos:X}")
    print(f"  Header CRC16: 0x{new_hcrc:04X} | Banner CRC16: 0x{new_bcrc:04X}")


if __name__ == "__main__":
    build_rom()
