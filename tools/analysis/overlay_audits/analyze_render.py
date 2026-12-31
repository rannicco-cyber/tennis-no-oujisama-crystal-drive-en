"""Analyze pointer tables, string structs, and font lookup tables in OVL_04, OVL_05, OVL_06."""
import os
import struct

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")
RAM_BASE = 0x0204C7C0


def find_ptrs(data, target_ram):
    pat = struct.pack("<I", target_ram)
    hits = []
    pos = 0
    while True:
        i = data.find(pat, pos)
        if i == -1:
            break
        if i % 4 == 0:
            hits.append(i)
        pos = i + 4
    return hits


def analyze_ovl04():
    print("=== OVL_04 ===")
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()

    for label, off in [
        ("shop_font_m_12s", 0x16A24),
        ("なし@18454", 0x18454),
        ("はい@184DC", 0x184DC),
        ("竹内倫子@184F0", 0x184F0),
        ("都大会団体@1B1C8", 0x1B1C8),
        ("SIDE BY SIDE@1B1D4", 0x1B1D4),
        ("ジュークボックス@1B740", 0x1B740),
        ("梨@1B7E8", 0x1B7E8),
        ("ハチマキ@1BF5C", 0x1BF5C),
        ("越前リョーマ@1C7A8", 0x1C7A8),
    ]:
        hits = find_ptrs(d4, RAM_BASE + off)
        print(f"  ptr -> {label} (0x{RAM_BASE+off:08X}): {[hex(h) for h in hits[:8]]}")

    print("  @0x16A00..0x16A80:", repr(d4[0x16A00:0x16A80]))

    # Check if there is a UTF-16 or SJIS code table in OVL_04 (726 entries -> 1452 bytes)
    # Wait: glyph 0=space(0x8140), 1=、(0x8141), 2=。(0x8142), 3=，(0x8143), 4=．(0x8144)
    # 5=・(0x8145), 6=：(0x8146), 7=；(0x8147), 8=？(0x8148), 9=！(0x8149)
    for pat_name, pat in [
        ("SJIS LE 8140..8145", struct.pack("<HHHHH", 0x8140, 0x8141, 0x8142, 0x8143, 0x8144)),
        ("SJIS BE 8140..8145", struct.pack(">HHHHH", 0x8140, 0x8141, 0x8142, 0x8143, 0x8144)),
        ("SJIS 8141..8144", struct.pack("<HHHH", 0x8141, 0x8142, 0x8143, 0x8144)),
        ("SJIS 8141..8144 BE", struct.pack(">HHHH", 0x8141, 0x8142, 0x8143, 0x8144)),
    ]:
        i = d4.find(pat)
        if i != -1:
            print(f"  Found {pat_name} @ 0x{i:X}")

    # Inspect shop_font_m_12s.bin bytes/header or search ARM9 too
    with open(os.path.join(WORK, "arm9.bin"), "rb") as f:
        a9 = f.read()
    for pat_name, pat in [
        ("SJIS LE 8140..8145", struct.pack("<HHHHH", 0x8140, 0x8141, 0x8142, 0x8143, 0x8144)),
        ("SJIS BE 8140..8145", struct.pack(">HHHHH", 0x8140, 0x8141, 0x8142, 0x8143, 0x8144)),
        ("data/font", b"data/font"),
    ]:
        i = a9.find(pat)
        if i != -1:
            print(f"  ARM9 found {pat_name} @ 0x{i:X}")


def analyze_ovl05():
    print("\n=== OVL_05 ===")
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()

    for label, off in [
        ("2D258", 0x2D258),
        ("2D2A8", 0x2D2A8),
        ("2D938", 0x2D938),
        ("font_LZ@7CE90", 0x7CE90),
    ]:
        hits = find_ptrs(d5, RAM_BASE + off)
        print(f"  ptr -> {label} (0x{RAM_BASE+off:08X}): {[hex(h) for h in hits[:8]]}")

    print("  Checking 0x2D1B8..0x2D400 at stride 0x50:")
    for off in range(0x2D1B8, 0x2D400, 0x50):
        raw = d5[off : off + 0x50].split(b"\x00", 1)[0]
        print(f"    0x{off:05X}: {raw.decode('cp932', 'replace')!r}")

    # Check control codes (circled numbers 0x8740..0x875F)
    cc = {}
    pos = 0x2D000
    while pos < len(d5):
        i = d5.find(b"\x87", pos)
        if i == -1 or i + 1 >= len(d5):
            break
        b2 = d5[i + 1]
        if 0x40 <= b2 <= 0x9E:
            ch = bytes([0x87, b2]).decode("cp932", "replace")
            cc[ch] = cc.get(ch, 0) + 1
        pos = i + 2
    print("  Control chars 0x87xx in OVL_05 data:", sorted(cc.items()))

    # Check if there are bytes 0x20..0x7E in 0x50 slots in OVL_05
    ascii_hits = []
    for off in range(0x2D258, 0x7AA00, 0x50):
        raw = d5[off : off + 0x50].split(b"\x00", 1)[0]
        if raw and any(0x20 <= b < 0x7F for b in raw):
            try:
                s = raw.decode("cp932")
                if all(0x20 <= ord(c) < 0x7F or ord(c) > 0xFF for c in s):
                    # check real ascii chars not trail bytes
                    asc = ""
                    j = 0
                    while j < len(raw):
                        if (0x81 <= raw[j] <= 0x9F) or (0xE0 <= raw[j] <= 0xEF):
                            j += 2
                        else:
                            asc += chr(raw[j])
                            j += 1
                    if asc:
                        ascii_hits.append((hex(off), asc, s))
            except UnicodeDecodeError:
                pass
    print(f"  Slots with real 1-byte ASCII in OVL_05: {len(ascii_hits)}")
    for item in ascii_hits[:10]:
        print(f"    {item}")


def analyze_ovl06():
    print("\n=== OVL_06 ===")
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()

    for label, off in [
        ("62C4", 0x62C4),
        ("62EC", 0x62EC),
        ("29864", 0x29864),
        ("2B614", 0x2B614),
        ("font_LZ@2B5DC", 0x2B5DC),
    ]:
        hits = find_ptrs(d6, RAM_BASE + off)
        print(f"  ptr -> {label} (0x{RAM_BASE+off:08X}): {[hex(h) for h in hits[:8]]}")

    print("  Tournament slots @ 0x62C4 (stride 0x28):")
    for i in range(30):
        off = 0x62C4 + i * 0x28
        raw = d6[off : off + 0x28].split(b"\x00", 1)[0]
        if raw:
            try:
                print(f"    [{i:2d}] 0x{off:05X}: {raw.decode('cp932')!r}")
            except UnicodeDecodeError:
                print(f"    [{i:2d}] 0x{off:05X}: RAW {raw[:20].hex()}")
        else:
            print(f"    [{i:2d}] 0x{off:05X}: <empty>")


def check_shop_font():
    print("\n=== shop_font_m_12s.bin contents scan ===")
    with open(os.path.join(WORK, "fs", "data", "font", "shop_font_m_12s.bin"), "rb") as f:
        sf = f.read()
    # Dump small ASCII art grid of glyphs 0..60 to see ordering!
    # Also check where 'A', 'a', '0', 'あ', 'ア', kanji appear
    def is_blank(idx):
        return all(b == 0 for b in sf[idx * 72 : (idx + 1) * 72])
    blanks = [i for i in range(len(sf) // 72) if is_blank(i)]
    print(f"  Total glyphs: {len(sf)//72}, blank glyphs: {blanks[:20]} (total {len(blanks)})")
    # Print indices of sample glyphs in 0..80 via compact 1-line check or save PNG sheet!
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(WORK), "tools", "pydeps"))
    from PIL import Image
    cols = 32
    n = len(sf) // 72
    rows = (n + cols - 1) // cols
    img = Image.new("L", (cols * 13, rows * 13), 240)
    px = img.load()
    for i in range(n):
        gx = (i % cols) * 13
        gy = (i // cols) * 13
        g = sf[i * 72 : (i + 1) * 72]
        for r in range(12):
            for c in range(6):
                b = g[r * 6 + c]
                lo = b & 0xF
                hi = (b >> 4) & 0xF
                px[gx + c * 2, gy + r] = max(0, 255 - lo * 32)
                px[gx + c * 2 + 1, gy + r] = max(0, 255 - hi * 32)
    out = os.path.join(WORK, "shop_font_sheet.png")
    img.save(out)
    print(f"  Saved {out} ({img.size})")


if __name__ == "__main__":
    analyze_ovl04()
    analyze_ovl05()
    analyze_ovl06()
    check_shop_font()
