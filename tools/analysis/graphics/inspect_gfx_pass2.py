"""Pass 2 inspection of endroll.narc, shop ut_* / TPNN, menu *2005MAP.bin, and play/etc assets."""
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image

sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))
from narc_utils import parse_narc, decode_n2bg, rgb555_to_rgba
from audit_text import lz77_decomp

WORK = os.path.join(ROOT, "work")
OUT = os.path.join(WORK, "gfx_pass2")


def inspect_endroll():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(WORK, "fs", "data", "title", "endroll.narc"), "rb") as f:
        subs = parse_narc(f.read())
    print(f"=== endroll.narc ({len(subs)} files) ===")
    for i, s in enumerate(subs):
        im, info = decode_n2bg(s)
        im.save(os.path.join(OUT, f"endroll_{i:02d}.png"))
        print(f"  endroll_{i:02d}: {im.size} 8bpp={info['is_8bpp']} tiles={info['tile_len']} map={info['map_len']}")


def inspect_wlink_pills():
    with open(os.path.join(WORK, "fs", "data", "wlink", "wlink.narc"), "rb") as f:
        subs = parse_narc(f.read())
    print("\n=== wlink header pill pixel samples (y=192..196) ===")
    for idx in [0, 13, 14, 15, 16, 17]:
        im, _ = decode_n2bg(subs[idx])
        px = im.load()
        print(f"  wl_{idx:02d}: x52={px[52,193]} x70={px[70,193]} x90={px[90,193]} x128={px[128,193]} x128y190={px[128,190]} x128y198={px[128,198]}")
        # Find exact x bounds of bright pill color (g > 200, b > 200) on row y=193
        xs = [x for x in range(256) if px[x, 193][1] > 180 and px[x, 193][2] > 160]
        print(f"    bright cyan x@y=193: {(min(xs), max(xs)) if xs else None}")


def inspect_shop_ut():
    print("\n=== shop ut_* & TPNN ===")
    shop_dir = os.path.join(WORK, "fs", "data", "shop")
    for fn in sorted(os.listdir(shop_dir)):
        if fn.startswith("ut_") or fn == "shop_common_obj.narc" or fn == "shop_under_common_obj.narc":
            p = os.path.join(shop_dir, fn)
            subs = parse_narc(open(p, "rb").read())
            print(f"  {fn:30s}: {len(subs)} subfiles -> {[(len(s), s[:4]) for s in subs[:4]]}")


def inspect_menu_refs():
    print("\n=== *2005MAP.bin references in overlays ===")
    pat = re.compile(rb"data/[Mm]enu/[A-Za-z0-9_]+\.bin")
    for oid in (3, 4, 5, 9):
        d = open(os.path.join(WORK, "overlays", f"ovl_{oid:02d}.bin"), "rb").read()
        hits = sorted(set(m.decode("ascii") for m in pat.findall(d)))
        non_bu = [h for h in hits if "LzBu_" not in h and "mark" not in h]
        print(f"  OVL_{oid:02d} ({len(non_bu)} non-portrait/mark): {non_bu}")

    # Check if Lz*2005MAP.bin decompresses to exact *2005MAP.bin
    print("\n=== Lz*2005MAP.bin vs *2005MAP.bin comparison ===")
    for base in ["Mode", "OPTION", "Rule", "Charselect", "Edit", "GroupSelect", "Score", "Vs"]:
        p_lz = os.path.join(WORK, "fs", "data", "menu", f"Lz{base}2005MAP.bin")
        p_raw = os.path.join(WORK, "fs", "data", "menu", f"{base}2005MAP.bin")
        if os.path.exists(p_lz) and os.path.exists(p_raw):
            dec = lz77_decomp(open(p_lz, "rb").read())
            raw = open(p_raw, "rb").read()
            print(f"  {base:12s}: raw={len(raw)} dec={len(dec) if dec else None} match={dec == raw}")

    # Check OPTION2005MAP.bin structure around palette + seq0123
    opt = open(os.path.join(WORK, "fs", "data", "menu", "OPTION2005MAP.bin"), "rb").read()
    print(f"\nOPTION2005MAP.bin: sz=0x{len(opt):X}, @0x0={opt[:16].hex()}, @0x200={opt[0x200:0x210].hex()}")
    for nm, path in [
        ("etc_vram_pack_LZ.bin", os.path.join(WORK, "fs", "data", "play", "etc", "etc_vram_pack_LZ.bin")),
        ("etc_mem_pack_LZ.bin", os.path.join(WORK, "fs", "data", "play", "etc", "etc_mem_pack_LZ.bin")),
    ]:
        dec = lz77_decomp(open(path, "rb").read())
        print(f"  {nm}: dec={len(dec)} hdr={dec[:32].hex()}")


if __name__ == "__main__":
    inspect_endroll()
    inspect_wlink_pills()
    inspect_shop_ut()
    inspect_menu_refs()
