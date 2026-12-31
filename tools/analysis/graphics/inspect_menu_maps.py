"""Render contact sheets of key *2005MAP.bin menu files (4bpp/8bpp raw tile inspection) to check for JP graphics."""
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
os.makedirs(OUT, exist_ok=True)


def dump_map_sheet(fn, bpp=4, rows=24):
    d = open(os.path.join(WORK, "fs", "data", "menu", fn), "rb").read()
    pal = [struct.unpack_from("<H", d, i * 2)[0] for i in range(256)]
    w_t = 32
    tile_sz = 32 if bpp == 4 else 64
    max_tiles = (len(d) - 0x200) // tile_sz
    n_t = min(max_tiles, w_t * rows)
    h_t = (n_t + w_t - 1) // w_t
    im = Image.new("RGB", (w_t * 8, h_t * 8), (24, 28, 36))
    px = im.load()
    for ti in range(n_t):
        off = 0x200 + ti * tile_sz
        tx, ty = (ti % w_t) * 8, (ti // w_t) * 8
        for r in range(8):
            if bpp == 4:
                for c in range(4):
                    b = d[off + r * 4 + c]
                    px[tx + c * 2, ty + r] = rgb555_to_rgba(pal[b & 0xF], False)[:3]
                    px[tx + c * 2 + 1, ty + r] = rgb555_to_rgba(pal[(b >> 4) & 0xF], False)[:3]
            else:
                for c in range(8):
                    ci = d[off + r * 8 + c]
                    px[tx + c, ty + r] = rgb555_to_rgba(pal[ci], False)[:3]
    out_p = os.path.join(OUT, f"{fn[:-4]}_{bpp}bpp.png")
    im.save(out_p)
    return im


def main():
    targets = [
        ("OPTION2005MAP.bin", 4, 24),
        ("Rule2005MAP.bin", 4, 24),
        ("GalleryTop2005MAP.bin", 4, 24),
        ("Goods2005MAP.bin", 4, 24),
        ("MenuRobby2005MAP.bin", 4, 24),
        ("CourseRecord2005MAP.bin", 4, 24),
    ]
    cw, ch = 264, 200
    sheet = Image.new("RGB", (cw * 3, ch * 2), (16, 18, 24))
    for i, (fn, bpp, rows) in enumerate(targets):
        im = dump_map_sheet(fn, bpp, rows)
        sheet.paste(im, ((i % 3) * cw + 4, (i // 3) * ch + 4))
    sheet.save(os.path.join(OUT, "menu_maps_sheet.png"))
    print("Saved work/gfx_pass2/menu_maps_sheet.png")

    # Also check OPTION2005MAP.bin @ 0x6040 (seq0123!) to inspect its exact map layout
    opt = open(os.path.join(WORK, "fs", "data", "menu", "OPTION2005MAP.bin"), "rb").read()
    print("OPTION2005MAP @ 0x6038..0x6060:", opt[0x6038:0x6060].hex())
    # Check if LzOPTION is decoded by standard NDS 0x10 LZ77 and recompressible
    lz_opt = open(os.path.join(WORK, "fs", "data", "menu", "LzOPTION2005MAP.bin"), "rb").read()
    print("LzOPTION2005MAP hdr:", lz_opt[:16].hex(), "sz:", len(lz_opt))

    # Also check shop ut_bg04.narc, ut_bg04a.narc, ut_w01..06.narc visually in one quick sheet
    sys.path.insert(0, os.path.join(ROOT, "tools", "analysis", "graphics"))
    from inspect_graphics import parse_narc, decode_shop_narc
    ut_names = ["ut_bg04a.narc", "ut_w01.narc", "ut_w02.narc", "ut_w03.narc", "ut_w04.narc", "ut_w05.narc"]
    us = Image.new("RGBA", (3 * 264, 2 * 136), (32, 36, 48, 255))
    for i, fn in enumerate(ut_names):
        subs = parse_narc(open(os.path.join(WORK, "fs", "data", "shop", fn), "rb").read())
        im, is8, wt, ht = decode_shop_narc(subs)
        im.thumbnail((256, 128))
        us.alpha_composite(im, ((i % 3) * 264 + 4, (i // 3) * 136 + 4))
    us.save(os.path.join(OUT, "shop_ut_sheet.png"))
    print("Saved work/gfx_pass2/shop_ut_sheet.png")


if __name__ == "__main__":
    main()
