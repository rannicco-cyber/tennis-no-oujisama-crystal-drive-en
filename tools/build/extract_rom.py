"""Extract NDS ROM contents (header, banner, arm9, overlays, NitroFS) into work/.

Strictly enforces source ROM identity (SHA-256, header fields, CRCs, size, and
overlay/filesystem table bounds) before extracting anything.
"""
import argparse
import hashlib
import json
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_ROM = os.path.join(ROOT, "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds")
WORK_DIR = os.path.join(ROOT, "work")

EXPECTED_ROM_SIZE = 67108864  # 0x4000000 (64 MB)
EXPECTED_SHA256 = "296F6C58A8F9E03843DAF39A9520AA96B6C38C4CDBAE73473DFF312A1FB1837D"
EXPECTED_TITLE = "KCEJ TP2K5CD"
EXPECTED_GAME_CODE = "ATOJ"
EXPECTED_MAKER_CODE = "A4"

EXPECTED_ARM9 = (0x4000, 0x02004800, 0x02004000, 0x3F098)
EXPECTED_FNT = (0x2A5400, 0x399B)
EXPECTED_FAT = (0x2A8E00, 0x17A8)  # 757 entries
EXPECTED_OVL9 = (0x43200, 0x160)   # 11 overlays
EXPECTED_BANNER_OFF = 0x2AA600
EXPECTED_PATCHED_OVLS = {
    4: (0x0204C7C0, 0x1C8E0, 0x20, False),
    5: (0x0204C7C0, 0x7CF80, 0x100, False),
    6: (0x0204C7C0, 0x2B680, 0x40, False),
}


def crc16_modbus(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def read_u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def read_u16(buf, off):
    return struct.unpack_from("<H", buf, off)[0]


def validate_source_rom(rom):
    """Fail immediately if the provided ROM does not match the exact supported JP revision."""
    if len(rom) != EXPECTED_ROM_SIZE:
        raise ValueError(f"ROM size mismatch: got {len(rom)} bytes, expected {EXPECTED_ROM_SIZE} bytes.")

    sha256 = hashlib.sha256(rom).hexdigest().upper()
    if sha256 != EXPECTED_SHA256:
        raise ValueError(
            f"ROM SHA-256 mismatch!\n"
            f"  Got     : {sha256}\n"
            f"  Expected: {EXPECTED_SHA256}\n"
            f"Refusing to proceed with an unrecognized ROM revision."
        )

    header = rom[:0x200]
    title = header[0:12].decode("ascii", errors="replace").strip("\x00")
    game_code = header[12:16].decode("ascii", errors="replace")
    maker_code = header[16:18].decode("ascii", errors="replace")
    if (title, game_code, maker_code) != (EXPECTED_TITLE, EXPECTED_GAME_CODE, EXPECTED_MAKER_CODE):
        raise ValueError(
            f"Header identity mismatch: got ({title!r}, {game_code!r}, {maker_code!r}), "
            f"expected ({EXPECTED_TITLE!r}, {EXPECTED_GAME_CODE!r}, {EXPECTED_MAKER_CODE!r})."
        )

    stored_hcrc = read_u16(header, 0x15E)
    calc_hcrc = crc16_modbus(header[:0x15E])
    if stored_hcrc != calc_hcrc:
        raise ValueError(f"Header CRC16 mismatch: stored=0x{stored_hcrc:04X}, calc=0x{calc_hcrc:04X}.")

    arm9 = struct.unpack_from("<IIII", header, 0x20)
    fnt = struct.unpack_from("<II", header, 0x40)
    fat = struct.unpack_from("<II", header, 0x48)
    ovl9 = struct.unpack_from("<II", header, 0x50)
    banner_off = read_u32(header, 0x68)

    if arm9 != EXPECTED_ARM9:
        raise ValueError(f"ARM9 bounds mismatch: got {[hex(x) for x in arm9]}, expected {[hex(x) for x in EXPECTED_ARM9]}.")
    if fnt != EXPECTED_FNT:
        raise ValueError(f"FNT bounds mismatch: got {[hex(x) for x in fnt]}, expected {[hex(x) for x in EXPECTED_FNT]}.")
    if fat != EXPECTED_FAT:
        raise ValueError(f"FAT bounds mismatch: got {[hex(x) for x in fat]}, expected {[hex(x) for x in EXPECTED_FAT]}.")
    if ovl9 != EXPECTED_OVL9:
        raise ValueError(f"OVL9 bounds mismatch: got {[hex(x) for x in ovl9]}, expected {[hex(x) for x in EXPECTED_OVL9]}.")
    if banner_off != EXPECTED_BANNER_OFF:
        raise ValueError(f"Banner offset mismatch: got 0x{banner_off:X}, expected 0x{EXPECTED_BANNER_OFF:X}.")

    # Validate Banner CRC16
    bver = read_u16(rom, banner_off)
    if bver != 1:
        raise ValueError(f"Unexpected banner version: {bver} (expected 1).")
    stored_bcrc = read_u16(rom, banner_off + 2)
    calc_bcrc = crc16_modbus(rom[banner_off + 0x20 : banner_off + 0x840])
    if stored_bcrc != calc_bcrc:
        raise ValueError(f"Banner CRC16 mismatch: stored=0x{stored_bcrc:04X}, calc=0x{calc_bcrc:04X}.")

    # Validate every FAT entry fits inside ROM bounds
    fat_off, fat_len = fat
    for fid in range(fat_len // 8):
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if not (0 <= s <= e <= len(rom)):
            raise ValueError(f"Invalid FAT entry {fid}: 0x{s:X}..0x{e:X} outside ROM size 0x{len(rom):X}.")

    # Validate target overlay entries match expected uncompressed layout
    ovl9_off, ovl9_len = ovl9
    for i in range(ovl9_len // 32):
        ovl_id, ram_addr, ram_sz, bss_sz, _, _, fid, flags = struct.unpack_from(
            "<IIIIIIII", rom, ovl9_off + i * 32
        )
        if ovl_id in EXPECTED_PATCHED_OVLS:
            exp = EXPECTED_PATCHED_OVLS[ovl_id]
            got = (ram_addr, ram_sz, bss_sz, bool(flags & 0x01000000))
            if got != exp:
                raise ValueError(f"OVL_{ovl_id:02d} table mismatch: got {got}, expected {exp}.")
            s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
            if e - s != ram_sz:
                raise ValueError(f"OVL_{ovl_id:02d} FAT len 0x{e-s:X} != ram_sz 0x{ram_sz:X}.")

    return sha256


def extract_all(rom_path=DEFAULT_ROM):
    if not os.path.isfile(rom_path):
        raise FileNotFoundError(f"Source ROM not found: {rom_path}")

    with open(rom_path, "rb") as f:
        rom = f.read()

    sha256 = validate_source_rom(rom)
    print(f"Verified source ROM identity: {EXPECTED_TITLE} ({EXPECTED_GAME_CODE}/{EXPECTED_MAKER_CODE}) SHA-256={sha256}")

    os.makedirs(WORK_DIR, exist_ok=True)
    header = rom[:0x200]
    with open(os.path.join(WORK_DIR, "header.bin"), "wb") as f:
        f.write(header)

    arm9_off, arm9_entry, arm9_ram, arm9_len = struct.unpack_from("<IIII", header, 0x20)
    arm7_off, arm7_entry, arm7_ram, arm7_len = struct.unpack_from("<IIII", header, 0x30)
    fnt_off, fnt_len = struct.unpack_from("<II", header, 0x40)
    fat_off, fat_len = struct.unpack_from("<II", header, 0x48)
    ovl9_off, ovl9_len = struct.unpack_from("<II", header, 0x50)
    ovl7_off, ovl7_len = struct.unpack_from("<II", header, 0x58)
    banner_off = read_u32(header, 0x68)

    with open(os.path.join(WORK_DIR, "arm9.bin"), "wb") as f:
        f.write(rom[arm9_off : arm9_off + arm9_len])
    with open(os.path.join(WORK_DIR, "arm7.bin"), "wb") as f:
        f.write(rom[arm7_off : arm7_off + arm7_len])
    with open(os.path.join(WORK_DIR, "banner.bin"), "wb") as f:
        f.write(rom[banner_off : banner_off + 0x840])

    def get_fat(fid):
        return struct.unpack_from("<II", rom, fat_off + fid * 8)

    ovl_dir = os.path.join(WORK_DIR, "overlays")
    os.makedirs(ovl_dir, exist_ok=True)
    overlays = []
    num_ovl9 = ovl9_len // 32
    for i in range(num_ovl9):
        ovl_id, ram_addr, ram_sz, bss_sz, sinit_s, sinit_e, fid, flags = struct.unpack_from(
            "<IIIIIIII", rom, ovl9_off + i * 32
        )
        s, e = get_fat(fid)
        with open(os.path.join(ovl_dir, f"ovl_{ovl_id:02d}.bin"), "wb") as f:
            f.write(rom[s:e])
        overlays.append({
            "ovl_id": ovl_id,
            "ram_addr": ram_addr,
            "ram_sz": ram_sz,
            "bss_sz": bss_sz,
            "sinit_start": sinit_s,
            "sinit_end": sinit_e,
            "fid": fid,
            "flags": flags,
            "rom_off": s,
            "file_sz": e - s,
            "compressed": bool(flags & 0x01000000),
        })

    fs_dir = os.path.join(WORK_DIR, "fs")
    fnt = rom[fnt_off : fnt_off + fnt_len]
    files = []

    def walk(dir_id, prefix=""):
        idx = (dir_id & 0xFFF) * 8
        sub_off, first_fid, parent = struct.unpack_from("<IHH", fnt, idx)
        pos = sub_off
        fid = first_fid
        while True:
            b = fnt[pos]
            pos += 1
            if b == 0:
                break
            is_dir = bool(b & 0x80)
            nlen = b & 0x7F
            name = fnt[pos : pos + nlen].decode("cp932", errors="replace")
            pos += nlen
            if is_dir:
                sub_dir_id = read_u16(fnt, pos)
                pos += 2
                walk(sub_dir_id, prefix + name + "/")
            else:
                s, e = get_fat(fid)
                rel_path = prefix + name
                out_path = os.path.join(fs_dir, rel_path.replace("/", os.sep))
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                with open(out_path, "wb") as f:
                    f.write(rom[s:e])
                files.append({
                    "fid": fid,
                    "path": rel_path,
                    "rom_off": s,
                    "file_sz": e - s,
                })
                fid += 1

    walk(0xF000)

    meta = {
        "rom_sha256": sha256,
        "rom_size": len(rom),
        "title": EXPECTED_TITLE,
        "game_code": EXPECTED_GAME_CODE,
        "maker_code": EXPECTED_MAKER_CODE,
        "arm9": {"off": arm9_off, "entry": arm9_entry, "ram": arm9_ram, "len": arm9_len},
        "arm7": {"off": arm7_off, "entry": arm7_entry, "ram": arm7_ram, "len": arm7_len},
        "fnt": {"off": fnt_off, "len": fnt_len},
        "fat": {"off": fat_off, "len": fat_len, "count": fat_len // 8},
        "ovl9": {"off": ovl9_off, "len": ovl9_len, "count": num_ovl9},
        "ovl7": {"off": ovl7_off, "len": ovl7_len},
        "banner_off": banner_off,
        "overlays": overlays,
        "files": files,
    }
    with open(os.path.join(WORK_DIR, "rom_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    print(f"Extracted ROM: {meta['title']} ({meta['game_code']}) - {len(rom):,} bytes")
    print(f"  ARM9: {arm9_len} bytes | ARM7: {arm7_len} bytes | Banner: off=0x{banner_off:X}")
    print(f"  Overlays: {len(overlays)} | NitroFS files: {len(files)}")


def main():
    parser = argparse.ArgumentParser(description="Extract verified JP Crystal Drive NDS ROM.")
    parser.add_argument("--rom", default=DEFAULT_ROM, help="Path to untouched Japanese NDS ROM.")
    args = parser.parse_args()
    extract_all(args.rom)


if __name__ == "__main__":
    main()
