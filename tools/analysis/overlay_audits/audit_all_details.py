"""Full audit of unique strings in OVL_04/05/06/10 and graphics container headers."""
import os
import struct
from collections import Counter

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")
RAM = 0x0204C7C0


def audit_ovl05_unique():
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()
    ptrs = sorted(set(struct.unpack_from("<I", d5, off)[0] - RAM for off in range(0xC254, 0xC384, 4)))
    all_strs = []
    for i, base in enumerate(ptrs):
        end = ptrs[i + 1] if i + 1 < len(ptrs) else 0x7A900
        for off in range(base, end, 0x50):
            raw = d5[off : off + 0x50].split(b"\x00", 1)[0]
            if raw:
                all_strs.append(raw.decode("cp932", "replace"))
    cnt = Counter(all_strs)
    print(f"=== OVL_05: {len(all_strs)} total non-empty slots, {len(cnt)} UNIQUE strings ===")
    print("  Top 25 most common:")
    for s, n in cnt.most_common(25):
        print(f"    {n:4d}x  {s!r}")
    # Also check how many start with '①' only
    print(f"  Strings that are just '①': {cnt.get('①', 0)}")
    # Check unique strings containing NO kanji/kana (just punctuation/control/digits)
    # Check if there are any other strings in OVL_05 (0x7A900..end)
    print(f"  OVL_05 len=0x{len(d5):X}; tail @ 0x7A880..0x7A980:")
    pos = 0x7A880
    while pos < 0x7AA00:
        z = d5.find(b"\x00", pos)
        if z == -1 or z >= 0x7AA00:
            break
        if z > pos:
            print(f"    0x{pos:05X}: {d5[pos:z].decode('cp932', 'replace')!r}")
        pos = z + 1


def audit_ovl04_all():
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    # Find ALL pointers in OVL_04 that point to valid CP932 strings in 0x16F00..0x1C8E0
    ptrs = {}
    for off in range(0, len(d4) - 3, 4):
        v = struct.unpack_from("<I", d4, off)[0]
        if RAM + 0x18400 <= v < RAM + len(d4):
            tgt = v - RAM
            z = d4.find(b"\x00", tgt)
            if z != -1 and 1 <= z - tgt <= 200:
                raw = d4[tgt:z]
                try:
                    s = raw.decode("cp932")
                    if all(ord(c) >= 0x20 or c in "\n\r\t" for c in s):
                        ptrs.setdefault(tgt, []).append((off, s))
                except UnicodeDecodeError:
                    pass
    print(f"\n=== OVL_04: {len(ptrs)} unique pointer-referenced strings (0x18400..end) ===")
    # Group by pointer table
    items = sorted(ptrs.items())
    for tgt, refs in items[:15]:
        print(f"  tgt=0x{tgt:05X} (refs={[hex(r[0]) for r in refs[:3]]}): {refs[0][1]!r}")
    print(f"  ... ({len(items) - 15} more)")
    for tgt, refs in items[-10:]:
        print(f"  tgt=0x{tgt:05X} (refs={[hex(r[0]) for r in refs[:3]]}): {refs[0][1]!r}")


def audit_ovl06_all():
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    # Endroll @ 0x29864..0x2B2E0 (stride 0x20)
    endroll = []
    for off in range(0x29864, 0x2B300, 0x20):
        raw = d6[off : off + 0x20].split(b"\x00", 1)[0]
        if raw:
            try:
                endroll.append((off, raw.decode("cp932")))
            except UnicodeDecodeError:
                pass
    print(f"\n=== OVL_06: Endroll @ 0x29864..0x2B300 -> {len(endroll)} non-empty lines ===")
    for off, s in endroll[:10]:
        print(f"  0x{off:05X}: {s!r}")


def inspect_gfx_headers():
    print("\n=== Graphics Format Inspection ===")
    # 1. title.narc -> N2BG
    with open(os.path.join(WORK, "fs", "data", "title", "title.narc"), "rb") as f:
        n = f.read()
    btaf_sz = struct.unpack_from("<I", n, 0x14)[0]
    nfiles = struct.unpack_from("<I", n, 0x18)[0]
    btnt_off = 0x10 + btaf_sz
    btnt_sz = struct.unpack_from("<I", n, btnt_off + 4)[0]
    gmif_off = btnt_off + btnt_sz + 8
    print(f"title.narc: {nfiles} files")
    for i in range(nfiles):
        fs, fe = struct.unpack_from("<II", n, 0x1C + i * 8)
        sub = n[gmif_off + fs : gmif_off + fe]
        print(f"  [{i:2d}] sz={fe-fs:6d} hdr={sub[:32].hex()} ascii={sub[:8]!r}")

    # 2. BUY.narc, area_foods.narc, title_FOODS.narc
    for fn in ["BUY.narc", "area_foods.narc", "area_cards.narc", "title_FOODS.narc", "shop_common_obj.narc"]:
        p = os.path.join(WORK, "fs", "data", "shop", fn)
        with open(p, "rb") as f:
            n = f.read()
        btaf_sz = struct.unpack_from("<I", n, 0x14)[0]
        nfiles = struct.unpack_from("<I", n, 0x18)[0]
        btnt_off = 0x10 + btaf_sz
        btnt_sz = struct.unpack_from("<I", n, btnt_off + 4)[0]
        gmif_off = btnt_off + btnt_sz + 8
        sizes = []
        for i in range(min(nfiles, 5)):
            fs, fe = struct.unpack_from("<II", n, 0x1C + i * 8)
            sub = n[gmif_off + fs : gmif_off + fe]
            sizes.append((fe - fs, sub[:8].hex()))
        print(f"{fn}: {nfiles} files -> {sizes}")

    # 3. ALL2005MAP.bin & Lz2005MAP.bin
    for fn in ["ALL2005MAP.bin", "Charselect2005MAP.bin", "GalleryTop2005MAP.bin", "Goods2005MAP.bin", "CourseRecord2005MAP.bin", "Option2005MAP.bin"]:
        p = os.path.join(WORK, "fs", "data", "menu", fn)
        if os.path.exists(p):
            with open(p, "rb") as f:
                m = f.read(64)
            print(f"{fn}: sz={os.path.getsize(p):7d} hdr={m[:24].hex()}")


if __name__ == "__main__":
    audit_ovl05_unique()
    audit_ovl04_all()
    audit_ovl06_all()
    inspect_gfx_headers()
