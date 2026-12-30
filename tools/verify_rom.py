"""Verify integrity of build/Prince of Tennis 2005 - Crystal Drive (EN).nds."""
import json
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_ROM = os.path.join(ROOT, "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds")
OUT_ROM = os.path.join(ROOT, "build", "Prince of Tennis 2005 - Crystal Drive (EN).nds")
TRANS = os.path.join(ROOT, "translations")


def crc16_modbus(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def verify():
    with open(OUT_ROM, "rb") as f:
        rom = f.read()
    with open(SRC_ROM, "rb") as f:
        src = f.read()

    errors = []
    # 1. Header CRC16
    hdr_crc = struct.unpack_from("<H", rom, 0x15E)[0]
    calc_hcrc = crc16_modbus(rom[0:0x15E])
    if hdr_crc != calc_hcrc:
        errors.append(f"Header CRC mismatch: stored=0x{hdr_crc:04X} calc=0x{calc_hcrc:04X}")

    # 2. Banner CRC16 & titles
    b_off = struct.unpack_from("<I", rom, 0x68)[0]
    b_crc = struct.unpack_from("<H", rom, b_off + 2)[0]
    calc_bcrc = crc16_modbus(rom[b_off + 0x20 : b_off + 0x840])
    if b_crc != calc_bcrc:
        errors.append(f"Banner CRC mismatch: stored=0x{b_crc:04X} calc=0x{calc_bcrc:04X}")
    en_title = rom[b_off + 0x340 : b_off + 0x440].decode("utf-16le").split("\x00")[0]

    # 3. Overlay table vs FAT consistency & non-overlap check
    fat_off, fat_len = struct.unpack_from("<II", rom, 0x48)
    ovl_off, ovl_len = struct.unpack_from("<II", rom, 0x50)
    fat_entries = []
    for fid in range(fat_len // 8):
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if e < s or e > len(rom):
            errors.append(f"Invalid FAT entry {fid}: 0x{s:X}..0x{e:X}")
        fat_entries.append((s, e, fid))

    # Check zero FAT overlaps!
    sorted_fat = sorted(fat_entries, key=lambda x: x[0])
    overlaps = 0
    for i in range(len(sorted_fat) - 1):
        s1, e1, f1 = sorted_fat[i]
        s2, e2, f2 = sorted_fat[i + 1]
        if e1 > s2:
            errors.append(f"FAT overlap: fid={f1} (0x{s1:X}..0x{e1:X}) vs fid={f2} (0x{s2:X}..0x{e2:X})")
            overlaps += 1

    # Check overlays
    ovl_map = {}
    for i in range(ovl_len // 32):
        oid, ram, rsz, bss, si_s, si_e, fid, flg = struct.unpack_from("<IIIIIIII", rom, ovl_off + i * 32)
        s, e = struct.unpack_from("<II", rom, fat_off + fid * 8)
        if e - s != rsz:
            errors.append(f"OVL_{oid:02d} FAT len 0x{e-s:X} != ram_sz 0x{rsz:X}")
        if oid in (4, 5, 6):
            ovl_map[oid] = rom[s:e]
            if ram + rsz + bss >= 0x02104000:
                errors.append(f"OVL_{oid:02d} exceeds RAM safety bound: 0x{ram+rsz+bss:08X}")
            # Confirm BSS area is zeroed
            orig_len = {4: 0x1C8E0, 5: 0x7CF80, 6: 0x2B680}[oid]
            orig_bss = {4: 0x20, 5: 0x100, 6: 0x40}[oid]
            if any(b != 0 for b in rom[s + orig_len : s + orig_len + orig_bss]):
                errors.append(f"OVL_{oid:02d} BSS area is NOT all zeros!")

    # 4. Round-trip verify all translated strings!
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

    # OVL_04
    d4 = ovl_map[4]
    with open(os.path.join(TRANS, "ovl04_shop.json"), "r", encoding="utf-8") as f:
        j4 = json.load(f)
    for e in j4:
        ref = int(e["refs"][0], 16)
        ptr = struct.unpack_from("<I", d4, ref)[0]
        off = ptr - 0x0204C7C0
        got = decode_mixed(d4[off:].split(b"\x00", 1)[0])
        if got != e["en"]:
            errors.append(f"OVL_04 mismatch {e['id']}: got={got!r} exp={e['en']!r}")

    # OVL_05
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

    # OVL_06
    d6 = ovl_map[6]
    with open(os.path.join(TRANS, "ovl06_courses.json"), "r", encoding="utf-8") as f:
        j6 = json.load(f)
    for k in ("tournaments", "endroll", "stats"):
        for e in j6[k]:
            off = int(e["offset"], 16)
            got = decode_mixed(d6[off:].split(b"\x00", 1)[0])
            if got != e["en"]:
                errors.append(f"OVL_06 mismatch {e['id']}: got={got!r} exp={e['en']!r}")

    # 5. Confirm source ROM untouched
    assert len(src) == 67108864 and crc16_modbus(src[0:0x15E]) == struct.unpack_from("<H", src, 0x15E)[0]

    print("=== VERIFICATION REPORT ===")
    print(f"  Output ROM size  : {len(rom):,} bytes")
    print(f"  Header CRC16     : 0x{hdr_crc:04X} (calc 0x{calc_hcrc:04X})")
    print(f"  Banner CRC16     : 0x{b_crc:04X} (calc 0x{calc_bcrc:04X})")
    print(f"  Banner EN Title  : {en_title!r}")
    print(f"  FAT entries      : {len(fat_entries)} (overlaps: {overlaps})")
    print(f"  Strings verified : OVL_04={len(j4)}, OVL_05={len(s5)} slots, OVL_06={len(j6['tournaments'])+len(j6['endroll'])+len(j6['stats'])}")
    print(f"  Errors           : {len(errors)}")
    for er in errors[:20]:
        print("    ERROR:", er)
    if errors:
        raise SystemExit(1)
    print("ALL CHECKS PASSED!")


if __name__ == "__main__":
    verify()
