"""Check exact tile widths of BUY/EXIT/OK/YES/RETURN, wlink.narc, and *2005MAP.bin structure."""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image

sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))
from narc_utils import parse_narc, decode_n2bg, rgb555_to_rgba

WORK = os.path.join(ROOT, "work")


def check_buy_exit():
    out_dir = os.path.join(WORK, "gfx_jp", "shop_btns")
    os.makedirs(out_dir, exist_ok=True)
    # BUY/EXIT/OK/WC/YES have map=224 bytes = 112 entries -> 16x7 or 8x14!
    # Check first few map entries and try 16x7 vs 8x14
    for fn in ["BUY.narc", "EXIT.narc", "OK.narc", "RETURN.narc", "WC.narc", "YES.narc", "ut_bg04a.narc"]:
        with open(os.path.join(WORK, "fs", "data", "shop", fn), "rb") as f:
            tiles, scr, pal_raw = parse_narc(f.read())
        n = len(scr) // 2
        pal = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]
        # find likely width
        w = 8 if n == 112 else 16
        h = (n + w - 1) // w
        im = Image.new("RGBA", (w * 8, h * 8), (0, 0, 0, 0))
        px = im.load()
        for i in range(n):
            e = struct.unpack_from("<H", scr, i * 2)[0]
            ti = e & 0x3FF
            hf = bool(e & 0x400)
            vf = bool(e & 0x800)
            tx, ty = (i % w) * 8, (i // w) * 8
            if ti * 64 + 64 <= len(tiles):
                for r in range(8):
                    sr = 7 - r if vf else r
                    for c in range(8):
                        sc = 7 - c if hf else c
                        ci = tiles[ti * 64 + sr * 8 + sc]
                        if ci > 0 and ci < len(pal):
                            px[tx + c, ty + r] = rgb555_to_rgba(pal[ci], False)
        im.save(os.path.join(out_dir, fn.replace(".narc", f"_{w}x{h}.png")))
        print(f"{fn}: n={n} -> tried {w}x{h}, first8={scr[:16].hex()}")


def inspect_2005map():
    # Look at GalleryTop2005MAP.bin, CourseRecord2005MAP.bin, Goods2005MAP.bin, Option2005MAP.bin
    # Notice ALL2005MAP.bin had 0x200 bytes NOT starting with 0000 -> maybe tiles first!
    # While Charselect/GalleryTop/CourseRecord/Goods/Option ALL start with 00 00 <RGB555 palette>!
    out_dir = os.path.join(WORK, "gfx_jp", "menu")
    os.makedirs(out_dir, exist_ok=True)
    for fn in ["GalleryTop2005MAP.bin", "CourseRecord2005MAP.bin", "Goods2005MAP.bin", "Option2005MAP.bin"]:
        p = os.path.join(WORK, "fs", "data", "menu", fn)
        with open(p, "rb") as f:
            d = f.read()
        pal = [struct.unpack_from("<H", d, i * 2)[0] for i in range(256)]
        # Save palette strip + raw 4bpp/8bpp tile preview of bytes 0x200..0x8200
        w_t = 32
        # Check if 4bpp (first 0x2000 bytes after palette)
        h_t = 16
        im = Image.new("RGB", (w_t * 8, h_t * 8), (0, 0, 0))
        px = im.load()
        for ti in range(w_t * h_t):
            off = 0x200 + ti * 32
            tx, ty = (ti % w_t) * 8, (ti // w_t) * 8
            for r in range(8):
                for c in range(4):
                    b = d[off + r * 4 + c]
                    lo, hi = b & 0xF, (b >> 4) & 0xF
                    px[tx + c * 2, ty + r] = rgb555_to_rgba(pal[lo], False)[:3]
                    px[tx + c * 2 + 1, ty + r] = rgb555_to_rgba(pal[hi], False)[:3]
        im.save(os.path.join(out_dir, fn.replace(".bin", "_tiles4bpp.png")))
        # Also search for where map data sits (look for 00 00 01 00 02 00 03 00)
        idx = d.find(struct.pack("<HHHH", 0, 1, 2, 3))
        idx2 = d.find(struct.pack("<HHHH", 1, 2, 3, 4))
        print(f"{fn:25s}: sz=0x{len(d):X} seq0123={hex(idx) if idx!=-1 else None} seq1234={hex(idx2) if idx2!=-1 else None}")


def check_wlink():
    with open(os.path.join(WORK, "fs", "data", "wlink", "wlink.narc"), "rb") as f:
        subs = parse_narc(f.read())
    os.makedirs(os.path.join(WORK, "gfx_jp", "wlink"), exist_ok=True)
    imgs = []
    for i, sub in enumerate(subs):
        im, info = decode_n2bg(sub)
        imgs.append(im)
        im.save(os.path.join(WORK, "gfx_jp", "wlink", f"wl_{i:02d}.png"))
    cw, ch = 164, 164
    cols = 6
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * cw, rows * ch), (32, 36, 48, 255))
    for i, im in enumerate(imgs):
        im2 = im.copy()
        im2.thumbnail((156, 156))
        sheet.alpha_composite(im2, ((i % cols) * cw + 4, (i // cols) * ch + 4))
    sheet.save(os.path.join(WORK, "gfx_jp", "wlink_sheet.png"))
    print(f"Saved wlink_sheet.png ({len(imgs)} N2BG files)")


if __name__ == "__main__":
    check_buy_exit()
    inspect_2005map()
    check_wlink()
