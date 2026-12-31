"""Decode and export PNGs of title.narc (N2BG), shop NARCs, and key menu *2005MAP.bin files."""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image

WORK = os.path.join(ROOT, "work")
OUT_DIR = os.path.join(WORK, "gfx_jp")


def rgb555_to_rgba(val, transparent_zero=True):
    r = (val & 0x1F) * 255 // 31
    g = ((val >> 5) & 0x1F) * 255 // 31
    b = ((val >> 10) & 0x1F) * 255 // 31
    return (r, g, b, 0 if transparent_zero else 255)


def parse_narc(data):
    assert data[:4] == b"NARC"
    btaf_sz = struct.unpack_from("<I", data, 0x14)[0]
    nfiles = struct.unpack_from("<I", data, 0x18)[0]
    btnt_off = 0x10 + btaf_sz
    btnt_sz = struct.unpack_from("<I", data, btnt_off + 4)[0]
    gmif_off = btnt_off + btnt_sz + 8
    out = []
    for i in range(nfiles):
        fs, fe = struct.unpack_from("<II", data, 0x1C + i * 8)
        out.append(data[gmif_off + fs : gmif_off + fe])
    return out


def decode_n2bg(data, is_8bpp=None):
    """Decode Konami N2BG image -> PIL RGBA Image + metadata."""
    assert data[:4] == b"N2BG"
    pal_off, pal_len, tile_off, tile_len, map_off, map_len = struct.unpack_from("<IIIIII", data, 4)
    pal_raw = data[pal_off : pal_off + pal_len]
    tiles = data[tile_off : tile_off + tile_len]
    scr = data[map_off : map_off + map_len]

    num_entries = map_len // 2
    max_t = max((struct.unpack_from("<H", scr, i * 2)[0] & 0x3FF) for i in range(num_entries)) if num_entries else 0
    if is_8bpp is None:
        # Check if tile indices fit in 8bpp (64B/tile) vs 4bpp (32B/tile)
        if tile_len >= (max_t + 1) * 64 and pal_len >= 0x200:
            is_8bpp = True
        else:
            is_8bpp = False

    w_tiles = 32
    h_tiles = max(1, (num_entries + 31) // 32)
    img = Image.new("RGBA", (w_tiles * 8, h_tiles * 8), (0, 0, 0, 0))
    px = img.load()
    pal = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]

    for idx in range(num_entries):
        entry = struct.unpack_from("<H", scr, idx * 2)[0]
        t_idx = entry & 0x3FF
        hflip = bool(entry & 0x400)
        vflip = bool(entry & 0x800)
        pal_bank = (entry >> 12) & 0xF
        tx = (idx % w_tiles) * 8
        ty = (idx // w_tiles) * 8
        if is_8bpp:
            t_off = t_idx * 64
            if t_off + 64 > len(tiles):
                continue
            for r in range(8):
                sr = 7 - r if vflip else r
                for c in range(8):
                    sc = 7 - c if hflip else c
                    ci = tiles[t_off + sr * 8 + sc]
                    if ci > 0 and ci < len(pal):
                        px[tx + c, ty + r] = rgb555_to_rgba(pal[ci], False)
        else:
            t_off = t_idx * 32
            if t_off + 32 > len(tiles):
                continue
            for r in range(8):
                sr = 7 - r if vflip else r
                for c in range(8):
                    sc = 7 - c if hflip else c
                    b = tiles[t_off + sr * 4 + (sc >> 1)]
                    ci = ((b >> 4) if (sc & 1) else b) & 0xF
                    pi = pal_bank * 16 + ci
                    if ci > 0 and pi < len(pal):
                        px[tx + c, ty + r] = rgb555_to_rgba(pal[pi], False)

    return img, {
        "pal_off": pal_off, "pal_len": pal_len,
        "tile_off": tile_off, "tile_len": tile_len,
        "map_off": map_off, "map_len": map_len,
        "is_8bpp": is_8bpp, "max_t": max_t,
    }


def decode_shop_narc(subfiles):
    """Decode 3-subfile shop NARC: [tiles, map, pal]."""
    tiles, scr, pal_raw = subfiles
    pal = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]
    is_8bpp = len(pal_raw) >= 512
    num_entries = len(scr) // 2
    # Detect width: check if common button widths divide cleanly or use 32
    max_t = max((struct.unpack_from("<H", scr, i * 2)[0] & 0x3FF) for i in range(num_entries)) if num_entries else 0
    if is_8bpp and (max_t + 1) * 64 > len(tiles):
        is_8bpp = False
    # Most shop buttons/labels are raw tile strips or rectangular maps
    if num_entries == 112:
        w_t = 14
    elif num_entries == 80:
        w_t = 16
    elif num_entries == 117:
        w_t = 13
    elif num_entries in (1024, 768):
        w_t = 32
    elif num_entries % 16 == 0 and num_entries <= 256:
        w_t = 16
    elif num_entries % 8 == 0 and num_entries <= 64:
        w_t = 8
    else:
        w_t = min(32, num_entries)
    h_t = max(1, (num_entries + w_t - 1) // w_t)
    img = Image.new("RGBA", (w_t * 8, h_t * 8), (0, 0, 0, 0))
    px = img.load()
    for idx in range(num_entries):
        entry = struct.unpack_from("<H", scr, idx * 2)[0]
        t_idx = entry & 0x3FF
        hflip = bool(entry & 0x400)
        vflip = bool(entry & 0x800)
        pal_bank = (entry >> 12) & 0xF
        tx = (idx % w_t) * 8
        ty = (idx // w_t) * 8
        if is_8bpp:
            t_off = t_idx * 64
            if t_off + 64 > len(tiles):
                continue
            for r in range(8):
                sr = 7 - r if vflip else r
                for c in range(8):
                    sc = 7 - c if hflip else c
                    ci = tiles[t_off + sr * 8 + sc]
                    if ci > 0 and ci < len(pal):
                        px[tx + c, ty + r] = rgb555_to_rgba(pal[ci], False)
        else:
            t_off = t_idx * 32
            if t_off + 32 > len(tiles):
                continue
            for r in range(8):
                sr = 7 - r if vflip else r
                for c in range(8):
                    sc = 7 - c if hflip else c
                    b = tiles[t_off + sr * 4 + (sc >> 1)]
                    ci = ((b >> 4) if (sc & 1) else b) & 0xF
                    pi = pal_bank * 16 + ci
                    if ci > 0 and pi < len(pal):
                        px[tx + c, ty + r] = rgb555_to_rgba(pal[pi], False)
    return img, is_8bpp, w_t, h_t


def export_all():
    os.makedirs(OUT_DIR, exist_ok=True)

    # 1. title.narc -> N2BG contact sheet + individual PNGs
    t_dir = os.path.join(OUT_DIR, "title")
    os.makedirs(t_dir, exist_ok=True)
    with open(os.path.join(WORK, "fs", "data", "title", "title.narc"), "rb") as f:
        subs = parse_narc(f.read())
    print(f"=== title.narc ({len(subs)} N2BG files) ===")
    for i, sub in enumerate(subs):
        img, info = decode_n2bg(sub)
        img.save(os.path.join(t_dir, f"title_{i:02d}.png"))
        print(f"  title_{i:02d}: {img.size} 8bpp={info['is_8bpp']} tiles={info['tile_len']} map={info['map_len']} max_t={info['max_t']}")

    # 2. shop NARCs (all 3-subfile ones that look like UI labels/buttons)
    s_dir = os.path.join(OUT_DIR, "shop")
    os.makedirs(s_dir, exist_ok=True)
    shop_root = os.path.join(WORK, "fs", "data", "shop")
    shop_imgs = []
    print("\n=== data/shop/*.narc (3-subfile label/button archives) ===")
    for fn in sorted(os.listdir(shop_root)):
        if not fn.endswith(".narc"):
            continue
        with open(os.path.join(shop_root, fn), "rb") as f:
            subs = parse_narc(f.read())
        if len(subs) == 3 and len(subs[2]) in (32, 512) and len(subs[1]) <= 4096:
            # skip huge backgrounds > 20KB unless informative
            if len(subs[0]) > 20000:
                continue
            img, is_8bpp, wt, ht = decode_shop_narc(subs)
            out_p = os.path.join(s_dir, fn.replace(".narc", ".png"))
            img.save(out_p)
            shop_imgs.append((fn, img))
            print(f"  {fn:30s}: {img.size} 8bpp={is_8bpp} tiles={len(subs[0])} map={len(subs[1])} pal={len(subs[2])}")

    # Build a single compact contact sheet for shop labels!
    if shop_imgs:
        cw = 280
        ch = 72
        cols = 3
        rows = (len(shop_imgs) + cols - 1) // cols
        sheet = Image.new("RGBA", (cols * cw, rows * ch), (40, 48, 60, 255))
        for i, (fn, im) in enumerate(shop_imgs):
            cx = (i % cols) * cw + 4
            cy = (i // cols) * ch + 4
            # scale down if huge
            im2 = im.copy()
            if im2.width > cw - 8 or im2.height > ch - 16:
                im2.thumbnail((cw - 8, ch - 16))
            sheet.alpha_composite(im2, (cx, cy))
        sheet.save(os.path.join(OUT_DIR, "shop_sheet.png"))
        print(f"Saved shop_sheet.png ({len(shop_imgs)} items)")

    # 3. Also export wlink.narc N2BG count
    with open(os.path.join(WORK, "fs", "data", "wlink", "wlink.narc"), "rb") as f:
        ws = parse_narc(f.read())
    print(f"\n=== wlink.narc: {len(ws)} N2BG files ===")

    # 4. Inspect ALL2005MAP.bin & GalleryTop2005MAP.bin header/structure
    print("\n=== Menu *2005MAP.bin palette/tile check ===")
    for fn in ["ALL2005MAP.bin", "GalleryTop2005MAP.bin", "CourseRecord2005MAP.bin", "Goods2005MAP.bin"]:
        p = os.path.join(WORK, "fs", "data", "menu", fn)
        with open(p, "rb") as f:
            d = f.read()
        print(f"  {fn:28s}: sz={len(d):6d} (0x{len(d):X})  @0x200={d[0x200:0x210].hex()}  @end-32={d[-32:].hex()}")


if __name__ == "__main__":
    export_all()
