"""Strict verification suite for build/Prince of Tennis 2005 - Crystal Drive (EN).nds."""
import argparse
import hashlib
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))
from extract_rom import DEFAULT_ROM, crc16_modbus, validate_source_rom
from build_rom import EXPECTED_GFX_ARCHIVES, EXPECTED_MENU_MAPS, OUT_ROM, SAFE_OVERLAY_RAM_END, align_up
from narc_utils import lz10_decompress, validate_narc

WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
RAM_OVL = 0x0204C7C0

# Expected patched branch hook sites & BSS-safe code/data start offsets
HOOK_CHECKS = {
    4: {
        "orig_len": 0x1C8E0,
        "orig_bss": 0x20,
        "free_off": 0x1C900,
        "sites": [0x0794, 0x0E7C],
    },
    5: {
        "orig_len": 0x7CF80,
        "orig_bss": 0x100,
        "free_off": 0x7D080,
        "sites": [0x0C3F4, 0x10E48],
    },
    6: {
        "orig_len": 0x2B680,
        "orig_bss": 0x40,
        "free_off": 0x2B6C0,
        "sites": [0x182C, 0x19B8, 0x1A54, 0x1A70],
    },
}


def decode_branch_target(word, pc_addr):
    opcode = word & 0x0E000000
    if opcode != 0x0A000000:
        return None
    rel = word & 0xFFFFFF
    if rel & 0x800000:
        rel -= 0x1000000
    return (pc_addr + 8 + (rel << 2)) & 0xFFFFFFFF


def build_fnt_map(rom):
    fnt_off, fnt_len = struct.unpack_from("<II", rom, 0x40)
    fnt = rom[fnt_off : fnt_off + fnt_len]
    mapping = {}

    def walk(dir_id, prefix=""):
        idx = (dir_id & 0xFFF) * 8
        sub_off, first_fid, _ = struct.unpack_from("<IHH", fnt, idx)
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
                sub_dir_id = struct.unpack_from("<H", fnt, pos)[0]
                pos += 2
                walk(sub_dir_id, prefix + name + "/")
            else:
                mapping[prefix + name] = fid
                fid += 1

    walk(0xF000)
    return mapping


def decode_mixed(raw):
    out = []
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0:
            break
        if b < 0x80:
            out.append(chr(b))
            i += 1
        else:
            out.append(raw[i : i + 2].decode("cp932"))
            i += 2
    return "".join(out)


def decode_ovl04_mixed(raw):
    out = []
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0:
            break
        if b == 0xFF and i + 1 < len(raw) and raw[i + 1] == 0x06:
            out.append("\n")
            i += 2
        elif b < 0x80:
            out.append(chr(b))
            i += 1
        else:
            out.append(raw[i : i + 2].decode("cp932"))
            i += 2
    return "".join(out)


def verify(src_rom_path=DEFAULT_ROM, out_rom_path=OUT_ROM):
    with open(src_rom_path, "rb") as f:
        src = f.read()
    with open(out_rom_path, "rb") as f:
        rom = f.read()

    errors = []

    # 1. Verify source ROM identity is intact and unmodified
    src_sha = validate_source_rom(src)

    # 2. Header CRC16 & identity
    hdr_crc = struct.unpack_from("<H", rom, 0x15E)[0]
    calc_hcrc = crc16_modbus(rom[0:0x15E])
    if hdr_crc != calc_hcrc:
        errors.append(f"Header CRC mismatch: stored=0x{hdr_crc:04X} calc=0x{calc_hcrc:04X}")

    # 3. Banner CRC16 & titles across all 6 language slots
    b_off = struct.unpack_from("<I", rom, 0x68)[0]
    b_crc = struct.unpack_from("<H", rom, b_off + 2)[0]
    calc_bcrc = crc16_modbus(rom[b_off + 0x20 : b_off + 0x840])
    if b_crc != calc_bcrc:
        errors.append(f"Banner CRC mismatch: stored=0x{b_crc:04X} calc=0x{calc_bcrc:04X}")
    with open(os.path.join(TRANS, "banner.json"), "r", encoding="utf-8") as f:
        bslots = json.load(f)
    for slot in bslots:
        got = rom[b_off + slot["offset"] : b_off + slot["offset"] + 0x100].decode("utf-16le").split("\x00", 1)[0]
        if got != slot["en"]:
            errors.append(f"Banner {slot['lang']} mismatch: got={got!r} exp={slot['en']!r}")
    en_title = bslots[1]["en"]

    # 4. FAT bounds, non-overlap, and declared used ROM size (header[0x80])
    arm9_off, _, _, arm9_len = struct.unpack_from("<IIII", rom, 0x20)
    arm7_off, _, _, arm7_len = struct.unpack_from("<IIII", rom, 0x30)
    fnt_off, fnt_len = struct.unpack_from("<II", rom, 0x40)
    fat_off, fat_len = struct.unpack_from("<II", rom, 0x48)
    ovl_off, ovl_len = struct.unpack_from("<II", rom, 0x50)
    declared_used = struct.unpack_from("<I", rom, 0x80)[0]

    fat_entries = []
    max_end = max(
        b_off + 0x840,
        fnt_off + fnt_len,
        fat_off + fat_len,
        arm9_off + arm9_len,
        arm7_off + arm7_len,
        ovl_off + ovl_len,
    )
    for fid in range(fat_len // 8):
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if not (0 <= s <= e <= len(rom)):
            errors.append(f"Invalid FAT entry {fid}: 0x{s:X}..0x{e:X}")
        fat_entries.append((s, e, fid))
        if e > max_end:
            max_end = e

    sorted_fat = sorted(fat_entries, key=lambda x: x[0])
    overlaps = 0
    for i in range(len(sorted_fat) - 1):
        s1, e1, f1 = sorted_fat[i]
        s2, e2, f2 = sorted_fat[i + 1]
        if e1 > s2:
            errors.append(f"FAT overlap: fid={f1} (0x{s1:X}..0x{e1:X}) vs fid={f2} (0x{s2:X}..0x{e2:X})")
            overlaps += 1

    expected_used = align_up(max_end, 0x200)
    if declared_used != expected_used:
        errors.append(f"Declared used size mismatch: header[0x80]=0x{declared_used:X}, expected=0x{expected_used:X}")
    if declared_used > len(rom):
        errors.append(f"Declared used size 0x{declared_used:X} exceeds ROM size 0x{len(rom):X}")
    elif any(b != 0xFF for b in rom[expected_used:]):
        errors.append(f"Non-0xFF trailing bytes found after expected used end 0x{expected_used:X}")

    # 5. All 11 overlay relocation/boundary checks + hook target verification
    ovl_map = {}
    hook_count = 0
    for i in range(ovl_len // 32):
        oid, ram, rsz, bss, si_s, si_e, fid, flg = struct.unpack_from("<IIIIIIII", rom, ovl_off + i * 32)
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if e - s != rsz:
            errors.append(f"OVL_{oid:02d} FAT len 0x{e-s:X} != ram_sz 0x{rsz:X}")
        if flg & 0x01000000:
            errors.append(f"OVL_{oid:02d} unexpectedly marked compressed")
        if ram + rsz + bss > SAFE_OVERLAY_RAM_END:
            errors.append(f"OVL_{oid:02d} exceeds RAM safety bound: 0x{ram+rsz+bss:08X} > 0x{SAFE_OVERLAY_RAM_END:08X}")
        if si_s > si_e or (si_s != 0 and not (ram <= si_s <= si_e <= ram + rsz)):
            errors.append(f"OVL_{oid:02d} invalid sinit range: 0x{si_s:X}..0x{si_e:X} (ram=0x{ram:X}, sz=0x{rsz:X})")

        if oid in HOOK_CHECKS:
            cfg = HOOK_CHECKS[oid]
            odata = rom[s:e]
            ovl_map[oid] = odata
            if rsz <= cfg["free_off"]:
                errors.append(f"OVL_{oid:02d} ram_sz 0x{rsz:X} did not grow past free_off 0x{cfg['free_off']:X}")
            bss_slice = odata[cfg["orig_len"] : cfg["orig_len"] + cfg["orig_bss"]]
            if len(bss_slice) != cfg["orig_bss"] or any(b != 0 for b in bss_slice):
                errors.append(f"OVL_{oid:02d} preserved BSS region is NOT all zeros!")
            for site in cfg["sites"]:
                word = struct.unpack_from("<I", odata, site)[0]
                tgt = decode_branch_target(word, ram + site)
                if tgt is None:
                    errors.append(f"OVL_{oid:02d} hook @ +0x{site:X} is not an ARM branch (0x{word:08X})")
                elif not (ram + cfg["free_off"] <= tgt < ram + rsz):
                    errors.append(
                        f"OVL_{oid:02d} hook @ +0x{site:X} targets 0x{tgt:08X}, "
                        f"outside [0x{ram+cfg['free_off']:08X}, 0x{ram+rsz:08X})"
                    )
                else:
                    hook_count += 1

    # 6. Verify ALL 7 translated graphics archives are inserted byte-identically & differ from JP
    fnt_map = build_fnt_map(rom)
    src_fat_off = struct.unpack_from("<I", src, 0x48)[0]
    gfx_verified = 0
    for rom_path, local_path in EXPECTED_GFX_ARCHIVES:
        if rom_path not in fnt_map:
            errors.append(f"Graphics path missing from ROM FNT: {rom_path}")
            continue
        if not os.path.isfile(local_path):
            errors.append(f"Expected packed graphics archive missing locally: {local_path}")
            continue
        fid = fnt_map[rom_path]
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        ss, se = struct.unpack_from("<II", src, src_fat_off + fid * 8)
        embedded = rom[s:e]
        original = src[ss:se]
        expected = open(local_path, "rb").read()
        if embedded != expected:
            errors.append(
                f"Graphics mismatch for {rom_path}: "
                f"ROM sha={hashlib.sha256(embedded).hexdigest()[:12]} "
                f"!= expected sha={hashlib.sha256(expected).hexdigest()[:12]}"
            )
        elif embedded == original:
            errors.append(f"Graphics archive {rom_path} is unchanged from Japanese source!")
        else:
            try:
                validate_narc(embedded, orig_narc=original)
            except ValueError as exc:
                errors.append(f"Invalid NARC container for {rom_path}: {exc}")
            else:
                gfx_verified += 1

    # 6b. Verify ALL 19 translated menu MAP binaries (+ LZ10 integrity & exact sizes)
    menu_verified = 0
    menu_embedded = {}
    expected_menu_sizes = {
        "data/menu/OPTION2005MAP.bin": 202688,
        "data/menu/Rule2005MAP.bin": 180416,
        "data/menu/Edit2005MAP.bin": 326880,
        "data/menu/Mode2005MAP.bin": 612768,
        "data/menu/MenuINTO2005MAP.bin": 21600,
        "data/menu/ALL2005MAP.bin": 314464,
        "data/menu/NameEntry2005MAP.bin": 388000,
        "data/menu/GroupSelect2005MAP.bin": 230336,
        "data/menu/Score2005MAP.bin": 456096,
        "data/menu/Vs2005MAP.bin": 541792,
        "data/menu/GalleryTop2005MAP.bin": 268352,
    }
    for rom_path, local_path in EXPECTED_MENU_MAPS:
        if rom_path not in fnt_map:
            errors.append(f"Menu map path missing from ROM FNT: {rom_path}")
            continue
        if not os.path.isfile(local_path):
            errors.append(f"Expected packed menu map missing locally: {local_path}")
            continue
        fid = fnt_map[rom_path]
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        ss, se = struct.unpack_from("<II", src, src_fat_off + fid * 8)
        embedded = rom[s:e]
        original = src[ss:se]
        expected = open(local_path, "rb").read()
        if embedded != expected:
            errors.append(f"Menu map mismatch for {rom_path}")
        elif embedded == original:
            errors.append(f"Menu map {rom_path} is unchanged from Japanese source!")
        elif rom_path in expected_menu_sizes and len(embedded) != expected_menu_sizes[rom_path]:
            errors.append(
                f"Menu map size changed for {rom_path}: {len(embedded)} != {expected_menu_sizes[rom_path]}"
            )
        else:
            menu_embedded[rom_path] = embedded
            menu_verified += 1
    for raw_path, lz_path in (
        ("data/menu/OPTION2005MAP.bin", "data/menu/LzOPTION2005MAP.bin"),
        ("data/menu/Rule2005MAP.bin", "data/menu/LzRule2005MAP.bin"),
        ("data/menu/Edit2005MAP.bin", "data/menu/LzEdit2005MAP.bin"),
    ):
        if raw_path in menu_embedded and lz_path in menu_embedded:
            try:
                decomp = lz10_decompress(menu_embedded[lz_path])
                if decomp != menu_embedded[raw_path]:
                    errors.append(f"LZ10 mismatch: {lz_path} does not decompress to {raw_path}")
            except ValueError as exc:
                errors.append(f"Invalid LZ10 stream for {lz_path}: {exc}")
    for lz_path, exp_decomp_len in (
        ("data/menu/LzNameEntry2005MAP.bin", 388000),
        ("data/menu/LzGroupSelect2005MAP.bin", 230336),
        ("data/menu/LzScore2005MAP.bin", 456096),
        ("data/menu/LzVs2005MAP.bin", 541792),
        ("data/menu/LzContinue2005MAP.bin", 71424),
    ):
        if lz_path in menu_embedded:
            try:
                decomp = lz10_decompress(menu_embedded[lz_path])
                if len(decomp) != exp_decomp_len:
                    errors.append(
                        f"LZ10 decompressed size mismatch for {lz_path}: {len(decomp)} != {exp_decomp_len}"
                    )
            except ValueError as exc:
                errors.append(f"Invalid LZ10 stream for {lz_path}: {exc}")

    # 7. Round-trip verify ALL translated strings AND EVERY OVL_04 pointer reference
    d4 = ovl_map[4]
    with open(os.path.join(TRANS, "ovl04_shop.json"), "r", encoding="utf-8") as f:
        j4 = json.load(f)
    ovl04_refs_checked = 0
    for e in j4:
        for ref_hex in e["refs"]:
            ref = int(ref_hex, 16)
            ptr = struct.unpack_from("<I", d4, ref)[0]
            off = ptr - RAM_OVL
            if not (0 <= off < len(d4)):
                errors.append(f"OVL_04 {e['id']} ref {ref_hex} -> out-of-bounds ptr 0x{ptr:08X}")
                continue
            got = decode_ovl04_mixed(d4[off:].split(b"\x00", 1)[0])
            if got != e["en"]:
                errors.append(f"OVL_04 {e['id']} ref {ref_hex} mismatch: got={got!r} exp={e['en']!r}")
            else:
                ovl04_refs_checked += 1

    d5 = ovl_map[5]
    with open(os.path.join(TRANS, "ovl05_unique.json"), "r", encoding="utf-8") as f:
        u5 = {e["jp"]: e["en"] for e in json.load(f)}
    with open(os.path.join(TRANS, "ovl05_slots.json"), "r", encoding="utf-8") as f:
        s5 = json.load(f)
    for s in s5:
        off = int(s["offset"], 16)
        got = decode_mixed(d5[off : off + 0x50].split(b"\x00", 1)[0])
        exp = u5[s["jp"]]
        if got != exp:
            errors.append(f"OVL_05 mismatch @ {s['offset']}: got={got!r} exp={exp!r}")
            break

    d6 = ovl_map[6]
    with open(os.path.join(TRANS, "ovl06_courses.json"), "r", encoding="utf-8") as f:
        j6 = json.load(f)
    for k in ("tournaments", "endroll", "stats"):
        for e in j6[k]:
            off = int(e["offset"], 16)
            got = decode_mixed(d6[off:].split(b"\x00", 1)[0])
            if got != e["en"]:
                errors.append(f"OVL_06 mismatch {e['id']}: got={got!r} exp={e['en']!r}")

    print("=== STRICT VERIFICATION REPORT ===")
    print(f"  Source JP SHA256 : {src_sha}")
    print(f"  Output ROM size  : {len(rom):,} bytes (declared used: 0x{declared_used:X}, expected: 0x{expected_used:X})")
    print(f"  Header CRC16     : 0x{hdr_crc:04X} (calc 0x{calc_hcrc:04X})")
    print(f"  Banner CRC16     : 0x{b_crc:04X} (calc 0x{calc_bcrc:04X}) | 6/6 slots OK")
    print(f"  Banner EN Title  : {en_title!r}")
    print(f"  FAT entries      : {len(fat_entries)} (overlaps: {overlaps})")
    print(f"  Overlays         : {ovl_len // 32}/11 bounds OK | {hook_count}/8 hooks in range | BSS zeroed")
    print(f"  Graphics inserted: {gfx_verified}/{len(EXPECTED_GFX_ARCHIVES)} exact SHA-256 match & modified")
    print(f"  Menu maps        : {menu_verified}/{len(EXPECTED_MENU_MAPS)} exact match, modified & LZ10 verified")
    print(f"  Strings verified : OVL_04={len(j4)} ({ovl04_refs_checked} ptr refs), OVL_05={len(s5)} slots, OVL_06={len(j6['tournaments'])+len(j6['endroll'])+len(j6['stats'])}")
    print(f"  Errors           : {len(errors)}")
    for er in errors[:20]:
        print("    ERROR:", er)
    if errors:
        raise SystemExit(1)
    print("ALL CHECKS PASSED!")


def main():
    parser = argparse.ArgumentParser(description="Verify built English NDS ROM.")
    parser.add_argument("--src", default=DEFAULT_ROM, help="Path to untouched Japanese NDS ROM.")
    parser.add_argument("--rom", default=OUT_ROM, help="Path to built English NDS ROM.")
    args = parser.parse_args()
    verify(args.src, args.rom)


if __name__ == "__main__":
    main()
