"""Generate clean, source-faithful English UI graphics and pack them into N2BG / shop NARC archives."""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(ROOT, "tools"))
from inspect_graphics import parse_narc, decode_n2bg, rgb555_to_rgba

WORK = os.path.join(ROOT, "work")
EN_DIR = os.path.join(ROOT, "assets", "graphics_en")
PACKED_DIR = os.path.join(WORK, "gfx_en_packed")


def pack_narc(subfiles):
    """Build valid NARC archive from a list of byte buffers (4-byte aligned)."""
    nfiles = len(subfiles)
    # BTAF
    btaf = bytearray(12 + nfiles * 8)
    struct.pack_into("<4sII", btaf, 0, b"BTAF", len(btaf), nfiles)
    gmif_body = bytearray()
    for i, sf in enumerate(subfiles):
        start = len(gmif_body)
        gmif_body.extend(sf)
        end = len(gmif_body)
        while len(gmif_body) % 4 != 0:
            gmif_body.append(0xFF)
        struct.pack_into("<II", btaf, 12 + i * 8, start, end)
    # BTNT (empty minimal FNT)
    btnt = struct.pack("<4sIIHH", b"BTNT", 16, 8, 0, 1)
    # GMIF
    gmif = bytearray(8)
    gmif.extend(gmif_body)
    struct.pack_into("<4sI", gmif, 0, b"GMIF", len(gmif))
    total = 16 + len(btaf) + len(btnt) + len(gmif)
    hdr = struct.pack("<4sHHIHH", b"NARC", 0xFEFF, 0x0100, total, 16, 3)
    return hdr + bytes(btaf) + btnt + bytes(gmif)


def nearest_pal_index(rgba, pal_rgb, allow_zero=False):
    r, g, b, a = rgba
    if a < 64:
        return 0
    best_i = 1 if (not allow_zero and len(pal_rgb) > 1) else 0
    best_d = 1 << 30
    start = 0 if allow_zero else 1
    for i in range(start, len(pal_rgb)):
        pr, pg, pb = pal_rgb[i]
        d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


def quantize_to_n2bg(img, orig_n2bg, is_8bpp):
    """Re-encode modified RGBA image back to N2BG keeping original palette & deduplicating tiles."""
    pal_off, pal_len, tile_off, tile_len, map_off, map_len = struct.unpack_from("<IIIIII", orig_n2bg, 4)
    pal_raw = orig_n2bg[pal_off : pal_off + pal_len]
    pal = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]
    pal_rgb = [rgb555_to_rgba(v, False)[:3] for v in pal]

    w_t = 32
    h_t = (map_len // 2) // 32
    px = img.load()

    # Preserve exact original tile 0 (usually blank/transparent) for compactness
    tile_map = {}
    tiles_out = bytearray()
    scr_out = bytearray(map_len)

    def add_tile(tb):
        if tb in tile_map:
            return tile_map[tb]
        idx = len(tile_map)
        tile_map[tb] = idx
        tiles_out.extend(tb)
        return idx

    if is_8bpp:
        blank = bytes(64)
        add_tile(blank)
        for ty in range(h_t):
            for tx in range(w_t):
                tb = bytearray(64)
                for r in range(8):
                    for c in range(8):
                        ci = nearest_pal_index(px[tx * 8 + c, ty * 8 + r], pal_rgb, allow_zero=False)
                        tb[r * 8 + c] = ci
                t_idx = add_tile(bytes(tb))
                assert t_idx < 1024, f"Too many unique tiles in N2BG: {t_idx}"
                struct.pack_into("<H", scr_out, (ty * w_t + tx) * 2, t_idx)
    else:
        # Preserve original 4bpp bank 0 (title_11 uses 4bpp with single palette bank 0)
        blank = bytes(32)
        add_tile(blank)
        for ty in range(h_t):
            for tx in range(w_t):
                tb = bytearray(32)
                for r in range(8):
                    for c in range(4):
                        c0 = nearest_pal_index(px[tx * 8 + c * 2, ty * 8 + r], pal_rgb[:16], allow_zero=False)
                        c1 = nearest_pal_index(px[tx * 8 + c * 2 + 1, ty * 8 + r], pal_rgb[:16], allow_zero=False)
                        tb[r * 4 + c] = (c0 & 0xF) | ((c1 & 0xF) << 4)
                t_idx = add_tile(bytes(tb))
                assert t_idx < 1024, f"Too many unique 4bpp tiles: {t_idx}"
                struct.pack_into("<H", scr_out, (ty * w_t + tx) * 2, t_idx)

    # Assemble N2BG (keep tile/map padded to 4B)
    new_pal_off = 0x1C
    new_tile_off = new_pal_off + len(pal_raw)
    new_map_off = new_tile_off + len(tiles_out)
    hdr = struct.pack("<4sIIIIII", b"N2BG", new_pal_off, len(pal_raw), new_tile_off, len(tiles_out), new_map_off, len(scr_out))
    return hdr + pal_raw + bytes(tiles_out) + bytes(scr_out)


def draw_bitmap_text(img, x, y, text, color, scale=1, center_x=None, shadow_color=None, font_size=10):
    """Draw crisp pixel-aligned text using Windows TTF (or clean bitmap fallback)."""
    draw = ImageDraw.Draw(img)
    font = None
    for cand in [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\verdanab.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
    ]:
        if os.path.exists(cand):
            font = ImageFont.truetype(cand, font_size)
            break
    if font is None:
        font = ImageFont.load_default()
    # Disable AA for super crisp DS pixel look on small sizes
    if font_size <= 11:
        draw.fontmode = "1"
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    tx = int(center_x - tw / 2) if center_x is not None else x
    if shadow_color is not None:
        draw.text((tx + 1, y + 1), text, font=font, fill=shadow_color)
    draw.text((tx, y), text, font=font, fill=color)


def translate_shop_dialogs():
    """Translate はい/いいえ buttons inside BUY, EXIT, OK, WC, YES NARCs (exact original palette!)."""
    os.makedirs(os.path.join(EN_DIR, "shop"), exist_ok=True)
    os.makedirs(os.path.join(PACKED_DIR, "shop"), exist_ok=True)

    for fn in ["BUY.narc", "EXIT.narc", "OK.narc", "WC.narc", "YES.narc"]:
        p = os.path.join(WORK, "fs", "data", "shop", fn)
        tiles, scr, pal_raw = parse_narc(open(p, "rb").read())
        pal = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]
        pal_rgb = [rgb555_to_rgba(v, False)[:3] for v in pal]

        # Decode 16x7 exact layout
        w_t, h_t = 16, 7
        img = Image.new("RGBA", (w_t * 8, h_t * 8), (0, 0, 0, 0))
        px = img.load()
        for i in range(len(scr) // 2):
            e = struct.unpack_from("<H", scr, i * 2)[0]
            ti, hf, vf = e & 0x3FF, bool(e & 0x400), bool(e & 0x800)
            tx, ty = (i % w_t) * 8, (i // w_t) * 8
            if ti * 64 + 64 <= len(tiles):
                for r in range(8):
                    sr = 7 - r if vf else r
                    for c in range(8):
                        sc = 7 - c if hf else c
                        ci = tiles[ti * 64 + sr * 8 + sc]
                        if ci > 0 and ci < len(pal):
                            px[tx + c, ty + r] = rgb555_to_rgba(pal[ci], False)

        # Sample solid interior color of blue YES box and red NO box directly from original pixels!
        if fn == "YES.narc":
            # Measured blue box interior: (50, 10, 77, 37)
            blue_col = px[64, 14]
            ImageDraw.Draw(img).rectangle([51, 11, 76, 36], fill=blue_col)
            draw_bitmap_text(img, 0, 20, "YES", (255, 255, 255, 255), center_x=64, font_size=9)
        else:
            # Measured blue YES interior: (18, 10, 45, 37); symmetric red NO interior: (82, 10, 109, 37)
            blue_col = px[32, 14]
            red_col = px[96, 14]
            draw = ImageDraw.Draw(img)
            draw.rectangle([19, 11, 44, 36], fill=blue_col)
            draw.rectangle([83, 11, 108, 36], fill=red_col)
            draw_bitmap_text(img, 0, 20, "YES", (255, 255, 255, 255), center_x=32, font_size=9)
            draw_bitmap_text(img, 0, 20, "NO", (255, 255, 255, 255), center_x=96, font_size=9)

        img.save(os.path.join(EN_DIR, "shop", fn.replace(".narc", ".png")))

        # Repack ONLY the modified pixels back into the existing tile indices (exact 1:1 map & size!)
        new_tiles = bytearray(tiles)
        for i in range(len(scr) // 2):
            e = struct.unpack_from("<H", scr, i * 2)[0]
            ti, hf, vf = e & 0x3FF, bool(e & 0x400), bool(e & 0x800)
            tx, ty = (i % w_t) * 8, (i // w_t) * 8
            if ti * 64 + 64 <= len(new_tiles):
                for r in range(8):
                    sr = 7 - r if vf else r
                    for c in range(8):
                        sc = 7 - c if hf else c
                        ci = nearest_pal_index(px[tx + c, ty + r], pal_rgb, allow_zero=False)
                        new_tiles[ti * 64 + sr * 8 + sc] = ci

        packed = pack_narc([bytes(new_tiles), scr, pal_raw])
        with open(os.path.join(PACKED_DIR, "shop", fn), "wb") as f:
            f.write(packed)
        print(f"  Shop dialog translated: {fn} ({len(packed)}B)")


def translate_title_narc():
    """Translate title_03 (Credit Splash) and title_11 (Copyright line) in title.narc."""
    os.makedirs(os.path.join(EN_DIR, "title"), exist_ok=True)
    subs = parse_narc(open(os.path.join(WORK, "fs", "data", "title", "title.narc"), "rb").read())

    # 1. title_03: Original Work / Takeshi Konomi / Shueisha Weekly Shonen Jump / From "The Prince of Tennis"
    im3, info3 = decode_n2bg(subs[3])
    bg3 = im3.getpixel((4, 4))
    d3 = ImageDraw.Draw(im3)
    d3.rectangle([0, 32, 255, 160], fill=bg3)
    draw_bitmap_text(im3, 0, 56, "Original Work / Takeshi Konomi", (0, 0, 0, 255), center_x=128, font_size=12)
    draw_bitmap_text(im3, 0, 82, "Shueisha Weekly Shonen Jump", (0, 0, 0, 255), center_x=128, font_size=12)
    draw_bitmap_text(im3, 0, 108, 'From "The Prince of Tennis"', (0, 0, 0, 255), center_x=128, font_size=12)
    im3.save(os.path.join(EN_DIR, "title", "title_03.png"))
    subs[3] = quantize_to_n2bg(im3, subs[3], info3["is_8bpp"])

    # 2. title_11: Copyright line (4bpp)
    im11, info11 = decode_n2bg(subs[11])
    d11 = ImageDraw.Draw(im11)
    d11.rectangle([0, 160, 255, 191], fill=(0, 0, 0, 0))
    draw_bitmap_text(im11, 0, 164, "(C) T. Konomi / TK WORKS / Shueisha / TV Tokyo / NAS", (255, 255, 255, 255), center_x=128, shadow_color=(20, 20, 40, 255), font_size=8)
    draw_bitmap_text(im11, 0, 177, "(C) 2004 KONAMI & Konami Computer Entertainment Japan", (255, 255, 255, 255), center_x=128, shadow_color=(20, 20, 40, 255), font_size=8)
    im11.save(os.path.join(EN_DIR, "title", "title_11.png"))
    subs[11] = quantize_to_n2bg(im11, subs[11], info11["is_8bpp"])

    os.makedirs(os.path.join(PACKED_DIR, "title"), exist_ok=True)
    packed = pack_narc(subs)
    with open(os.path.join(PACKED_DIR, "title", "title.narc"), "wb") as f:
        f.write(packed)
    print(f"  title.narc translated: title_03 + title_11 ({len(packed)}B)")


def translate_wlink_narc():
    """Translate the Japanese N2BG info boxes in data/wlink/wlink.narc."""
    os.makedirs(os.path.join(EN_DIR, "wlink"), exist_ok=True)
    subs = parse_narc(open(os.path.join(WORK, "fs", "data", "wlink", "wlink.narc"), "rb").read())

    # Specs: idx -> (clear_rect, header_text, body_lines)
    # Match exact source teal box & dark banner aesthetic!
    teal_boxes = {
        0: ("GROUP SELECT", [
            "Choose to join a leader's group,",
            "or create a new group of your own.",
        ]),
        1: (None, [
            "Could not join the match",
            "members.",
        ]),
        12: (None, [
            "An opponent has been found!",
        ]),
        13: ("SINGLES", [
            "Standard 1-on-1 singles",
            "match mode.",
        ]),
        14: ("DOUBLES", [
            "Standard 2-on-2 doubles",
            "match mode.",
        ]),
        15: ("TR SINGLES", [
            "3-on-3 single match. Swap",
            "players mid-match freely",
            "(not during specials).",
        ]),
        16: ("SV SINGLES", [
            "3-on-3 elimination. Loser",
            "swaps to next player. Win",
            "by defeating all 3!",
        ]),
        17: ("MIX MATCH", [
            "4-player team event: 1",
            "Doubles & 2 Singles (best",
            "of 3 team match).",
        ]),
    }

    for idx, (hdr, lines) in teal_boxes.items():
        im, info = decode_n2bg(subs[idx])
        px = im.load()
        # Verified bbox for wl_00/01/12..17 is (16, 186, 240, 254)!
        bg = px[24, 212]
        draw = ImageDraw.Draw(im)
        if hdr is not None:
            # Sample bright cyan interior of header pill (wl_00: x=41..212, wl_13..17: x=60..195 at y=193)
            px_lo, px_hi = (48, 206) if idx == 0 else (64, 191)
            hdr_bg = px[70, 193]
            draw.rectangle([px_lo, 189, px_hi, 199], fill=hdr_bg)
            draw_bitmap_text(im, 0, 190, hdr, (0, 0, 0, 255), center_x=128, font_size=9)
            # Body area sits at x=22..234, y=204..248
            draw.rectangle([22, 204, 234, 248], fill=bg)
            y0 = 207 if len(lines) == 3 else 214
        else:
            draw.rectangle([22, 196, 234, 248], fill=bg)
            y0 = 218 if len(lines) == 1 else 210
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 28, y0 + li * 12, line, (0, 0, 0, 255), font_size=9)
        im.save(os.path.join(EN_DIR, "wlink", f"wl_{idx:02d}.png"))
        subs[idx] = quantize_to_n2bg(im, subs[idx], info["is_8bpp"])

    # Dark status banners (9, 10, 11) — verified bbox (0, 240, 256, 256)
    banners = {
        9: "Searching for a group to join...",
        10: "Sending request to join...",
        11: "Recruiting members to join...",
    }
    for idx, msg in banners.items():
        im, info = decode_n2bg(subs[idx])
        px = im.load()
        bg = px[240, 248]
        draw = ImageDraw.Draw(im)
        draw.rectangle([20, 242, 250, 254], fill=bg)
        draw_bitmap_text(im, 24, 244, msg, (255, 220, 80, 255), font_size=9)
        im.save(os.path.join(EN_DIR, "wlink", f"wl_{idx:02d}.png"))
        subs[idx] = quantize_to_n2bg(im, subs[idx], info["is_8bpp"])

    # wl_05: dark header bar verified at y=110..124 (color (32, 32, 32, 255))
    im5, info5 = decode_n2bg(subs[5])
    draw5 = ImageDraw.Draw(im5)
    bg5 = im5.getpixel((50, 118))
    draw5.rectangle([42, 111, 238, 123], fill=bg5)
    draw_bitmap_text(im5, 0, 112, "CREATE A GROUP", (255, 255, 255, 255), center_x=140, font_size=10)
    im5.save(os.path.join(EN_DIR, "wlink", "wl_05.png"))
    subs[5] = quantize_to_n2bg(im5, subs[5], info5["is_8bpp"])

    os.makedirs(os.path.join(PACKED_DIR, "wlink"), exist_ok=True)
    packed = pack_narc(subs)
    with open(os.path.join(PACKED_DIR, "wlink", "wlink.narc"), "wb") as f:
        f.write(packed)
    print(f"  wlink.narc translated: 12 N2BG screens ({len(packed)}B)")


def make_preview_sheets():
    # Preview all modified shop dialogs
    s_imgs = [Image.open(os.path.join(EN_DIR, "shop", f"{n}.png")) for n in ["BUY", "EXIT", "OK", "WC", "YES"]]
    sheet = Image.new("RGBA", (144 * 3, 68 * 2), (32, 36, 48, 255))
    for i, im in enumerate(s_imgs):
        sheet.alpha_composite(im, ((i % 3) * 144 + 8, (i // 3) * 68 + 6))
    sheet.save(os.path.join(WORK, "gfx_en_shop_preview.png"))

    # Preview title_03 + title_11
    t3 = Image.open(os.path.join(EN_DIR, "title", "title_03.png"))
    t11 = Image.open(os.path.join(EN_DIR, "title", "title_11.png"))
    ts = Image.new("RGBA", (528, 264), (24, 30, 44, 255))
    ts.alpha_composite(t3, (4, 4))
    ts.alpha_composite(t11, (268, 4))
    ts.save(os.path.join(WORK, "gfx_en_title_preview.png"))

    # Preview wlink (crop exact visible bottom regions)
    w_ids = [0, 1, 5, 9, 10, 11, 12, 13, 14, 15, 16, 17]
    ws = Image.new("RGBA", (4 * 264, 3 * 168), (24, 30, 44, 255))
    for i, idx in enumerate(w_ids):
        im = Image.open(os.path.join(EN_DIR, "wlink", f"wl_{idx:02d}.png"))
        y0 = 96 if idx == 5 else (180 if idx in (0, 1, 12, 13, 14, 15, 16, 17) else 224)
        crop = im.crop((0, y0, 256, 256))
        ws.alpha_composite(crop, ((i % 4) * 264 + 4, (i // 4) * 168 + 4))
    ws.save(os.path.join(WORK, "gfx_en_wlink_preview.png"))
    print("Saved gfx_en_*_preview.png sheets!")


if __name__ == "__main__":
    translate_shop_dialogs()
    translate_title_narc()
    translate_wlink_narc()
    make_preview_sheets()
