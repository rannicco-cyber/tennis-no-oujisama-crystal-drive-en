"""Audit all overlays, ARM9, and decompressed LZ77 files for text & font references."""
import os
import re
import struct

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def lz77_decomp(data):
    if not data or data[0] != 0x10:
        return None
    out_len = data[1] | (data[2] << 8) | (data[3] << 16)
    if out_len == 0 or out_len > 8 * 1024 * 1024:
        return None
    out = bytearray()
    pos = 4
    try:
        while len(out) < out_len and pos < len(data):
            flags = data[pos]
            pos += 1
            for bit in range(8):
                if len(out) >= out_len:
                    break
                if flags & (0x80 >> bit):
                    b1 = data[pos]
                    b2 = data[pos + 1]
                    pos += 2
                    length = ((b1 >> 4) & 0xF) + 3
                    disp = (((b1 & 0xF) << 8) | b2) + 1
                    if disp > len(out):
                        return None
                    for _ in range(length):
                        out.append(out[-disp])
                else:
                    out.append(data[pos])
                    pos += 1
    except IndexError:
        return None
    return bytes(out)


def scan_lz():
    kana_re = re.compile(rb"(?:\x82[\x9f-\xf1]|\x83[\x40-\x96]){4,}")
    print("=== Scanning decompressed LZ77 files for SJIS kana ===")
    lz_count = 0
    for root, _, files in os.walk(os.path.join(WORK, "fs")):
        for fn in files:
            if fn.endswith(".sdat"):
                continue
            p = os.path.join(root, fn)
            with open(p, "rb") as f:
                d = f.read()
            if d and d[0] == 0x10:
                dec = lz77_decomp(d)
                if dec:
                    lz_count += 1
                    ms = kana_re.findall(dec)
                    if ms:
                        samps = [m.decode("cp932", errors="ignore") for m in ms[:4]]
                        print(f"  LZ HIT {os.path.relpath(p, WORK)} (dec={len(dec)}): {len(ms)} {samps}")
    print(f"Scanned {lz_count} LZ77 files.")


def scan_binaries():
    print("\n=== Scanning ARM9 & Overlays for font refs, UTF-16LE, ASCII UI text ===")
    items = [("ARM9", os.path.join(WORK, "arm9.bin"))] + [
        (f"OVL_{i:02d}", os.path.join(WORK, "overlays", f"ovl_{i:02d}.bin")) for i in range(11)
    ]
    for name, path in items:
        with open(path, "rb") as f:
            d = f.read()
        for pat in [b"shop_font", b"font_LZ", b"EADFont", b"ADVICE", b"RANKING", b"SINGLE", b"DOUBLE", b"OPTION", b"GALLERY", b"SHOP", b"POINT", b"VS ", b"TOURNAMENT", b"CLEAR", b"SCORE", b"GAME", b"WIN", b"LOSE"]:
            idx = d.find(pat)
            if idx != -1:
                # show printable slice
                end = d.find(b"\x00", idx)
                s = d[idx : min(end if end != -1 else idx + 40, idx + 40)]
                if all(0x20 <= b < 0x7F or b in (9, 10, 13) for b in s):
                    print(f"  {name} {pat!r} @ 0x{idx:X}: {s!r}")
        u16_hits = re.findall(rb"(?:[\x41-\xf6]\x30){3,}", d)
        if u16_hits:
            samps = [h.decode("utf-16le", "ignore") for h in u16_hits[:3]]
            print(f"  {name} UTF-16LE kana: {len(u16_hits)} {samps}")
        fw_hits = re.findall(rb"(?:\x82[\x4f-\x9a]){4,}", d)
        if fw_hits:
            samps = [h.decode("cp932", "ignore") for h in fw_hits[:4]]
            print(f"  {name} SJIS FW-ASCII: {len(fw_hits)} {samps}")


def inspect_table_samples():
    print("\n=== OVL_04 string table dump ===")
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    for start, end, label in [
        (0x18454, 0x18AA0, "ovl04_a"),
        (0x1B1C8, 0x1B500, "ovl04_b"),
        (0x1B740, 0x1BB10, "ovl04_c"),
        (0x1BF5C, 0x1C800, "ovl04_d"),
    ]:
        print(f"--- {label} (0x{start:X}..0x{end:X}) ---")
        pos = start
        c = 0
        while pos < end and c < 18:
            z = d4.find(b"\x00", pos, end)
            if z == -1:
                break
            chunk = d4[pos:z]
            if chunk:
                try:
                    s = chunk.decode("cp932")
                    print(f"  0x{pos:05X} ({len(chunk):2d}B): {s!r}")
                    c += 1
                except UnicodeDecodeError:
                    pass
            pos = z + 1

    print("\n=== OVL_06 0x29864..0x2B2DC & 0x2B614..0x2B680 ===")
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    for start, end, label in [(0x29864, 0x29C00, "ovl06_29864"), (0x2B000, 0x2B2E0, "ovl06_end_tbl"), (0x2B600, 0x2B680, "ovl06_tail")]:
        print(f"--- {label} ---")
        pos = start
        c = 0
        while pos < end and c < 18:
            z = d6.find(b"\x00", pos, end)
            if z == -1:
                break
            chunk = d6[pos:z]
            if chunk:
                try:
                    s = chunk.decode("cp932")
                    if any(ord(ch) >= 0x20 for ch in s):
                        print(f"  0x{pos:05X} ({len(chunk):2d}B): {s!r}")
                        c += 1
                except UnicodeDecodeError:
                    pass
            pos = z + 1


if __name__ == "__main__":
    scan_lz()
    scan_binaries()
    inspect_table_samples()
