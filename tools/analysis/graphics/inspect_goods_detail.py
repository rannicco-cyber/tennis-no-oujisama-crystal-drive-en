"""Inspect exact Goods2005MAP.bin 4bpp tiles & map, and verify why apply_translations_p1 missed ovl04_1B470."""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image

sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))
from narc_utils import rgb555_to_rgba

WORK = os.path.join(ROOT, "work")
OUT = os.path.join(WORK, "gfx_pass2")


def inspect_goods():
    d = open(os.path.join(WORK, "fs", "data", "menu", "Goods2005MAP.bin"), "rb").read()
    pal = [struct.unpack_from("<H", d, i * 2)[0] for i in range(256)]
    print(f"Goods2005MAP.bin: sz=0x{len(d):X} ({len(d)} B)")
    # Find map-like areas or palette-bank boundaries (notice top rows had teal text boxes = 4bpp tiles right at 0x200!)
    # Render 0x200 .. 0x3200 at 32 tiles wide (256px)
    im = Image.new("RGB", (256, 32 * 8), (0, 0, 0))
    px = im.load()
    for ti in range(32 * 32):
        off = 0x200 + ti * 32
        if off + 32 > len(d):
            break
        tx, ty = (ti % 32) * 8, (ti // 32) * 8
        for r in range(8):
            for c in range(4):
                b = d[off + r * 4 + c]
                px[tx + c * 2, ty + r] = rgb555_to_rgba(pal[b & 0xF], False)[:3]
                px[tx + c * 2 + 1, ty + r] = rgb555_to_rgba(pal[(b >> 4) & 0xF], False)[:3]
    im.save(os.path.join(OUT, "goods_tiles_0x200.png"))
    # Scan where zero/non-tile patterns start in Goods2005MAP.bin (blocks of 0x800)
    for off in range(0, len(d), 0x1000):
        chunk = d[off : off + 32]
        print(f"  0x{off:05X}: {chunk[:16].hex()}")

    # Also check CourseRecord2005MAP.bin tiles @ 0x200 with palette bank 0..15?
    cr = open(os.path.join(WORK, "fs", "data", "menu", "CourseRecord2005MAP.bin"), "rb").read()
    print(f"\nCourseRecord2005MAP.bin: sz=0x{len(cr):X} | @0x35A90={cr[0x35A90:0x35AC0].hex()}")

    # Check ovl04_1B470 key match in apply_translations_p1
    with open(os.path.join(ROOT, "translations", "ovl04_shop.json"), "r", encoding="utf-8") as f:
        for e in json.load(f):
            if e["id"] == "ovl04_1B470":
                print("\novl04_1B470:", repr(e["jp"]), e["jp"].encode("cp932").hex(), "en=", repr(e["en"]))


if __name__ == "__main__":
    inspect_goods()
