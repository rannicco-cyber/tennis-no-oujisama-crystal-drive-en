"""Check exact pixel width/stride of Goods2005MAP.bin box and OPTION2005MAP.bin."""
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


def main():
    d = open(os.path.join(WORK, "fs", "data", "menu", "Goods2005MAP.bin"), "rb").read()
    pal = [struct.unpack_from("<H", d, i * 2)[0] for i in range(256)]
    # Notice top row tiles 0..255+ actually form a 224x64 or 256x64 4bpp image!
    # Look at where the first pure-black row happens in tiles at w_t=28 vs 30 vs 32 vs 36
    # Wait: in 0x200..0x2000 (0x1E00 bytes = 240 tiles = 30 x 8 tiles!)
    for wt in [28, 29, 30, 31, 32]:
        ht = 10
        im = Image.new("RGB", (wt * 8, ht * 8), (0, 0, 0))
        px = im.load()
        for ti in range(wt * ht):
            off = 0x200 + ti * 32
            if off + 32 > len(d):
                break
            tx, ty = (ti % wt) * 8, (ti // wt) * 8
            for r in range(8):
                for c in range(4):
                    b = d[off + r * 4 + c]
                    px[tx + c * 2, ty + r] = rgb555_to_rgba(pal[b & 0xF], False)[:3]
                    px[tx + c * 2 + 1, ty + r] = rgb555_to_rgba(pal[(b >> 4) & 0xF], False)[:3]
        if wt == 28 or wt == 30:
            im.save(os.path.join(OUT, f"goods_w{wt}.png"))
    # Print where tile 0..255 starts being 0x0000 or 0x4444
    print("Goods tile index check:")
    for ti in range(0, 300, 16):
        off = 0x200 + ti * 32
        print(f"  ti={ti:3d} (0x{off:05X}): {d[off:off+8].hex()}")


if __name__ == "__main__":
    main()
