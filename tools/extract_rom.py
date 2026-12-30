"""Extract NDS ROM contents (header, banner, arm9, overlays, NitroFS) into work/."""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds")
WORK_DIR = os.path.join(ROOT, "work")


def read_u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def read_u16(buf, off):
    return struct.unpack_from("<H", buf, off)[0]


def extract_all():
    os.makedirs(WORK_DIR, exist_ok=True)
    with open(ROM_PATH, "rb") as f:
        rom = f.read()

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

    # Banner (version 1 is 0x840 bytes)
    if banner_off:
        banner_ver = read_u16(rom, banner_off)
        banner_sz = 0x840 if banner_ver == 1 else 0xA00
        banner = rom[banner_off : banner_off + banner_sz]
        with open(os.path.join(WORK_DIR, "banner.bin"), "wb") as f:
            f.write(banner)

    def get_fat(fid):
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        return s, e

    # Overlays
    ovl_dir = os.path.join(WORK_DIR, "overlays")
    os.makedirs(ovl_dir, exist_ok=True)
    overlays = []
    num_ovl9 = ovl9_len // 32
    for i in range(num_ovl9):
        ovl_id, ram_addr, ram_sz, bss_sz, sinit_s, sinit_e, fid, flags = struct.unpack_from(
            "<IIIIIIII", rom, ovl9_off + i * 32
        )
        s, e = get_fat(fid)
        out_path = os.path.join(ovl_dir, f"ovl_{ovl_id:02d}.bin")
        with open(out_path, "wb") as f:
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

    # NitroFS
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
        "rom_size": len(rom),
        "title": header[0:12].decode("ascii", errors="replace").strip("\x00"),
        "game_code": header[12:16].decode("ascii", errors="replace"),
        "maker_code": header[16:18].decode("ascii", errors="replace"),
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

    print(f"Extracted ROM: {meta['title']} ({meta['game_code']}) - {len(rom)} bytes")
    print(f"  ARM9: {arm9_len} bytes | ARM7: {arm7_len} bytes | Banner: off=0x{banner_off:X}")
    print(f"  Overlays: {len(overlays)} | NitroFS files: {len(files)}")


if __name__ == "__main__":
    extract_all()
