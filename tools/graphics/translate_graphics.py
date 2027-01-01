"""Generate clean, source-faithful, reproducible English UI graphics using bundled DejaVu Sans v2.37."""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from narc_utils import parse_narc, pack_narc, decode_n2bg, rgb555_to_rgba, lz10_compress, lz10_decompress

WORK = os.path.join(ROOT, "work")
EN_DIR = os.path.join(ROOT, "assets", "graphics_en")
PACKED_DIR = os.path.join(WORK, "gfx_en_packed")
FONT_DIR = os.path.join(ROOT, "assets", "fonts", "dejavu-2.37")
FONT_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")
FONT_REG = os.path.join(FONT_DIR, "DejaVuSans.ttf")
_FONT_CACHE = {}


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


def draw_bitmap_text(img, x, y, text, color, scale=1, center_x=None, shadow_color=None, font_size=10, bold=True):
    """Draw crisp pixel-aligned text using strictly the bundled DejaVu Sans v2.37 font."""
    font_path = FONT_BOLD if bold else FONT_REG
    if not os.path.isfile(font_path):
        raise FileNotFoundError(
            f"Bundled font missing: {font_path}. "
            "Refusing to fall back to OS fonts so builds stay reproducible."
        )
    key = (font_path, font_size)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ImageFont.truetype(font_path, font_size)
        _FONT_CACHE[key] = font
    draw = ImageDraw.Draw(img)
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
        with open(p, "rb") as f:
            orig_narc = f.read()
        tiles, scr, pal_raw = parse_narc(orig_narc)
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

        packed = pack_narc([bytes(new_tiles), scr, pal_raw], orig_narc=orig_narc)
        with open(os.path.join(PACKED_DIR, "shop", fn), "wb") as f:
            f.write(packed)
        print(f"  Shop dialog translated: {fn} ({len(packed)}B)")


def translate_title_narc():
    """Translate title_03 (Credit Splash) and title_11 (Copyright line) in title.narc."""
    os.makedirs(os.path.join(EN_DIR, "title"), exist_ok=True)
    with open(os.path.join(WORK, "fs", "data", "title", "title.narc"), "rb") as f:
        orig_narc = f.read()
    subs = parse_narc(orig_narc)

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
    draw_bitmap_text(im11, 0, 164, "(C) T. Konomi / TK WORKS / Shueisha / TV Tokyo / NAS", (255, 255, 255, 255), center_x=128, shadow_color=(20, 20, 40, 255), font_size=8, bold=False)
    draw_bitmap_text(im11, 0, 177, "(C) 2004 KONAMI & Konami Computer Entertainment Japan", (255, 255, 255, 255), center_x=128, shadow_color=(20, 20, 40, 255), font_size=8, bold=False)
    im11.save(os.path.join(EN_DIR, "title", "title_11.png"))
    subs[11] = quantize_to_n2bg(im11, subs[11], info11["is_8bpp"])

    os.makedirs(os.path.join(PACKED_DIR, "title"), exist_ok=True)
    packed = pack_narc(subs, orig_narc=orig_narc)
    with open(os.path.join(PACKED_DIR, "title", "title.narc"), "wb") as f:
        f.write(packed)
    print(f"  title.narc translated: title_03 + title_11 ({len(packed)}B)")


def translate_wlink_narc():
    """Translate the Japanese N2BG info boxes in data/wlink/wlink.narc."""
    os.makedirs(os.path.join(EN_DIR, "wlink"), exist_ok=True)
    with open(os.path.join(WORK, "fs", "data", "wlink", "wlink.narc"), "rb") as f:
        orig_narc = f.read()
    subs = parse_narc(orig_narc)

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
    packed = pack_narc(subs, orig_narc=orig_narc)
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


def draw_outlined_text(img, x, y, text, color, outline_color, center_x=None, font_size=9, bold=True):
    """Draw crisp 1px 8-neighbor outlined text using strictly bundled DejaVu Sans v2.37."""
    font_path = FONT_BOLD if bold else FONT_REG
    if not os.path.isfile(font_path):
        raise FileNotFoundError(
            f"Bundled font missing: {font_path}. "
            "Refusing to fall back to OS fonts so builds stay reproducible."
        )
    key = (font_path, font_size)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ImageFont.truetype(font_path, font_size)
        _FONT_CACHE[key] = font
    draw = ImageDraw.Draw(img)
    if font_size <= 11:
        draw.fontmode = "1"
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    tx = int(center_x - tw / 2) if center_x is not None else x
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx != 0 or dy != 0:
                draw.text((tx + dx, y + dy), text, font=font, fill=outline_color)
    draw.text((tx, y), text, font=font, fill=color)
    return tx, tx + tw


def _pal_from_buf(buf, pal_off, count=16):
    raw = [struct.unpack_from("<H", buf, pal_off + i * 2)[0] for i in range(count)]
    return [rgb555_to_rgba(v, False)[:3] for v in raw]


def _decode_4bpp_linear(buf, pal_off, tile_off, wt, ht, transparent_zero=True):
    pal_rgb = _pal_from_buf(buf, pal_off, 16)
    im = Image.new("RGBA", (wt * 8, ht * 8), (0, 0, 0, 0))
    px = im.load()
    for ti in range(wt * ht):
        toff = tile_off + ti * 32
        tx, ty = (ti % wt) * 8, (ti // wt) * 8
        for r in range(8):
            for c in range(4):
                b = buf[toff + r * 4 + c]
                c0, c1 = b & 0xF, (b >> 4) & 0xF
                if c0 > 0 or not transparent_zero:
                    px[tx + c * 2, ty + r] = pal_rgb[c0] + (255,)
                if c1 > 0 or not transparent_zero:
                    px[tx + c * 2 + 1, ty + r] = pal_rgb[c1] + (255,)
    return im, pal_rgb


def _encode_4bpp_linear(img, pal_rgb, transparent_zero=True):
    wt, ht = img.width // 8, img.height // 8
    px = img.load()
    out = bytearray(wt * ht * 32)
    for ti in range(wt * ht):
        tx, ty = (ti % wt) * 8, (ti // wt) * 8
        off = ti * 32
        for r in range(8):
            for c in range(4):
                c0 = nearest_pal_index(px[tx + c * 2, ty + r], pal_rgb, allow_zero=not transparent_zero)
                c1 = nearest_pal_index(px[tx + c * 2 + 1, ty + r], pal_rgb, allow_zero=not transparent_zero)
                out[off + r * 4 + c] = (c0 & 0xF) | ((c1 & 0xF) << 4)
    return bytes(out)


def _decode_4bpp_tilemap(buf, pal_off, tile_off, map_off, wt=32, ht=24):
    pal_rgb = _pal_from_buf(buf, pal_off, 16)
    im = Image.new("RGBA", (wt * 8, ht * 8), (0, 0, 0, 0))
    px = im.load()
    for idx in range(wt * ht):
        e = struct.unpack_from("<H", buf, map_off + idx * 2)[0]
        ti, hf, vf = e & 0x3FF, bool(e & 0x400), bool(e & 0x800)
        tx, ty = (idx % wt) * 8, (idx // wt) * 8
        toff = tile_off + ti * 32
        for r in range(8):
            sr = 7 - r if vf else r
            for c in range(8):
                sc = 7 - c if hf else c
                b = buf[toff + sr * 4 + (sc >> 1)]
                ci = ((b >> 4) if (sc & 1) else b) & 0xF
                if ci > 0:
                    px[tx + c, ty + r] = pal_rgb[ci] + (255,)
    return im, pal_rgb


def _flip_tile_4bpp(tb, hf, vf):
    out = bytearray(32)
    for r in range(8):
        sr = 7 - r if vf else r
        for c in range(8):
            sc = 7 - c if hf else c
            b = tb[sr * 4 + (sc >> 1)]
            ci = ((b >> 4) if (sc & 1) else b) & 0xF
            di = r * 4 + (c >> 1)
            if c & 1:
                out[di] = (out[di] & 0x0F) | (ci << 4)
            else:
                out[di] = (out[di] & 0xF0) | ci
    return bytes(out)


def _encode_4bpp_tilemap_inplace(img, pal_rgb, orig_tile_len, wt=32, ht=24):
    """Encode 4bpp tilemap with H/V-flip deduplication strictly within orig_tile_len."""
    px = img.load()
    tile_map = {}
    tiles_out = bytearray()
    scr_out = bytearray(wt * ht * 2)
    max_tiles = orig_tile_len // 32

    for ty in range(ht):
        for tx in range(wt):
            tb = bytearray(32)
            for r in range(8):
                for c in range(4):
                    c0 = nearest_pal_index(px[tx * 8 + c * 2, ty * 8 + r], pal_rgb, allow_zero=False)
                    c1 = nearest_pal_index(px[tx * 8 + c * 2 + 1, ty * 8 + r], pal_rgb, allow_zero=False)
                    tb[r * 4 + c] = (c0 & 0xF) | ((c1 & 0xF) << 4)
            tb_b = bytes(tb)
            entry = tile_map.get(tb_b)
            if entry is None:
                ti = len(tiles_out) // 32
                tiles_out.extend(tb_b)
                entry = ti
                # Register all 4 flip variants pointing to this tile
                for hf, vf, flag in ((False, False, 0), (True, False, 0x400), (False, True, 0x800), (True, True, 0xC00)):
                    key = _flip_tile_4bpp(tb_b, hf, vf)
                    if key not in tile_map:
                        tile_map[key] = ti | flag
            struct.pack_into("<H", scr_out, (ty * wt + tx) * 2, entry)

    n_used = len(tiles_out) // 32
    if len(tiles_out) > orig_tile_len:
        raise ValueError(f"Tilemap overflow: {n_used} tiles ({len(tiles_out)}B) > budget {max_tiles} tiles ({orig_tile_len}B)")
    tiles_out.extend(b"\x00" * (orig_tile_len - len(tiles_out)))
    return bytes(tiles_out), bytes(scr_out), n_used


def _decode_oam_pieces(buf, pal_off, base_off, pieces, w, h):
    """pieces: list of (rel_off, pw, ph, dx, dy)."""
    pal_rgb = _pal_from_buf(buf, pal_off, 16)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for rel_off, pw, ph, dx, dy in pieces:
        tw, th = pw // 8, ph // 8
        for ti in range(tw * th):
            toff = base_off + rel_off + ti * 32
            tx, ty = dx + (ti % tw) * 8, dy + (ti // tw) * 8
            for r in range(8):
                for c in range(4):
                    b = buf[toff + r * 4 + c]
                    c0, c1 = b & 0xF, (b >> 4) & 0xF
                    if c0 > 0:
                        px[tx + c * 2, ty + r] = pal_rgb[c0] + (255,)
                    if c1 > 0:
                        px[tx + c * 2 + 1, ty + r] = pal_rgb[c1] + (255,)
    return im, pal_rgb


def _encode_oam_pieces(img, pal_rgb, base_off, buf, pieces):
    px = img.load()
    for rel_off, pw, ph, dx, dy in pieces:
        tw, th = pw // 8, ph // 8
        for ti in range(tw * th):
            toff = base_off + rel_off + ti * 32
            tx, ty = dx + (ti % tw) * 8, dy + (ti // tw) * 8
            for r in range(8):
                for c in range(4):
                    c0 = nearest_pal_index(px[tx + c * 2, ty + r], pal_rgb, allow_zero=False)
                    c1 = nearest_pal_index(px[tx + c * 2 + 1, ty + r], pal_rgb, allow_zero=False)
                    buf[toff + r * 4 + c] = (c0 & 0xF) | ((c1 & 0xF) << 4)


def _draw_teal_card(buf, pal_off, tile_off, header, lines, has_graphic=True):
    im, pal_rgb = _decode_4bpp_linear(buf, pal_off, tile_off, 32, 9, transparent_zero=True)
    dark = pal_rgb[1] + (255,)
    draw = ImageDraw.Draw(im)
    # Header pill interior
    hdr_bg = max((im.getpixel((66, 10)), im.getpixel((189, 10))), key=sum)
    draw.rectangle([64, 6, 191, 16], fill=hdr_bg)
    draw_bitmap_text(im, 0, 6, header, dark, center_x=128, font_size=10, bold=True)
    if lines is not None:
        if has_graphic:
            # Sample corners of the right body box so old JP text never pollutes fill color
            body_bg = max(
                (im.getpixel((230, 29)), im.getpixel((230, 59)), im.getpixel((102, 59))),
                key=sum,
            )
            draw.rectangle([98, 27, 234, 62], fill=body_bg)
            y0 = 28 if len(lines) >= 3 else 34
            for li, line in enumerate(lines):
                draw_bitmap_text(im, 103, y0 + li * 11, line, dark, font_size=9, bold=False)
        else:
            body_bg = max(
                (im.getpixel((188, 29)), im.getpixel((188, 59)), im.getpixel((68, 59))),
                key=sum,
            )
            draw.rectangle([64, 26, 191, 62], fill=body_bg)
            y0 = 29 if len(lines) >= 3 else 35
            for li, line in enumerate(lines):
                draw_bitmap_text(im, 0, y0 + li * 11, line, dark, center_x=128, font_size=9, bold=False)
    buf[tile_off : tile_off + 0x2400] = _encode_4bpp_linear(im, pal_rgb, transparent_zero=True)
    return im


def translate_option_and_rule_maps():
    """Translate Option menu, Data Clear, Unlock popups, and Rule cards strictly in-place."""
    opt_dir = os.path.join(EN_DIR, "option")
    packed_menu = os.path.join(PACKED_DIR, "menu")
    os.makedirs(opt_dir, exist_ok=True)
    os.makedirs(packed_menu, exist_ok=True)

    with open(os.path.join(WORK, "fs", "data", "menu", "OPTION2005MAP.bin"), "rb") as f:
        opt_orig = f.read()
    opt = bytearray(opt_orig)

    # 1. Six Purple Touch Screen Category Panels (32x24 4bpp tilemaps)
    panel_specs = [
        ("P0", 0x00000, 0x00020, 0x00AA0, "GAME LEVEL"),
        ("P1", 0x010A0, 0x010C0, 0x01C80, "C.GAUGE SPEED"),
        ("P2", 0x02280, 0x022A0, 0x02BC0, "SURRENDER"),
        ("P3", 0x031C0, 0x031E0, 0x03CC0, "RACKET COUNT"),
        ("P4", 0x042C0, 0x042E0, 0x04D40, "S.SHOT CUT-IN"),
        ("P5", 0x2AC00, 0x2AC20, 0x2B580, "BACK LIGHT"),
    ]
    panel_imgs = []
    for lbl, po, to, mo, title in panel_specs:
        im, pal_rgb = _decode_4bpp_tilemap(opt, po, to, mo, 32, 24)
        bar_bg = im.getpixel((200, 10))
        ImageDraw.Draw(im).rectangle([36, 3, 218, 18], fill=bar_bg)
        draw_bitmap_text(im, 40, 5, title, (255, 255, 255, 255), font_size=10, bold=True)
        tiles_out, scr_out, n_used = _encode_4bpp_tilemap_inplace(im, pal_rgb, mo - to, 32, 24)
        opt[to:mo] = tiles_out
        opt[mo : mo + 0x600] = scr_out
        im.save(os.path.join(opt_dir, f"panel_{lbl}.png"))
        panel_imgs.append((lbl, im, n_used, (mo - to) // 32))
        print(f"  Option panel {lbl}: {title!r} ({n_used}/{(mo - to) // 32} tiles)")

    # 2. Red CAUTION Box (0x0E240, 80x48 split into 4 OAM pieces)
    caution_pieces = [
        (0 * 32, 64, 32, 0, 0),
        (32 * 32, 64, 16, 0, 32),
        (52 * 32, 16, 32, 64, 0),
        (60 * 32, 16, 16, 64, 32),
    ]
    c_im, c_pal = _decode_oam_pieces(opt, 0x0CFA0, 0x0E240, caution_pieces, 80, 48)
    c_red = c_im.getpixel((10, 27))
    ImageDraw.Draw(c_im).rectangle([5, 19, 71, 26], fill=c_red)
    draw_outlined_text(c_im, 0, 18, "DATA CLEAR", (255, 255, 255, 255), (32, 32, 32, 255), center_x=38, font_size=8, bold=True)
    _encode_oam_pieces(c_im, c_pal, 0x0E240, opt, caution_pieces)
    c_im.save(os.path.join(opt_dir, "caution_box.png"))

    # 3. 15 Choice Button Labels (112x16 split into 4 OAM pieces; keep left sprites intact)
    btn_pieces = [
        (0x000, 16, 16, 0, 0),
        (0x080, 32, 16, 16, 0),
        (0x180, 32, 16, 48, 0),
        (0x280, 32, 16, 80, 0),
    ]
    btn_specs = [
        ("GL0", 0x0EA40, 0x0EA60, 52, ":Beginner"),
        ("GL1", 0x0EA40, 0x0EDE0, 53, ":Medium"),
        ("GL2", 0x0EA40, 0x0F160, 48, ":Advanced"),
        ("CG0", 0x0EA40, 0x0F4E0, 53, ":1x Speed"),
        ("CG1", 0x0EA40, 0x0F860, 53, ":2x Speed"),
        ("CG2", 0x0EA40, 0x0FBE0, 45, ":Max Speed"),
        ("SU0", 0x0EA40, 0x0FF60, 45, ":Allow"),
        ("SU1", 0x0EA40, 0x102E0, 45, ":Disabled"),
        ("RK0", 0x10660, 0x10680, 30, "Racket"),
        ("RK1", 0x10660, 0x10A00, 30, "Rackets"),
        ("RK2", 0x10660, 0x10D80, 30, "Rackets"),
        ("RK3", 0x10660, 0x11100, 30, "Rackets"),
        ("RK4", 0x10660, 0x11480, 30, "Rackets"),
        ("SC0", 0x10660, 0x11800, 45, ":Cut-in On"),
        ("SC1", 0x10660, 0x11B80, 45, ":Cut-in Off"),
    ]
    btn_imgs = []
    for lbl, po, bo, cut_x, text in btn_specs:
        bim, bpal = _decode_oam_pieces(opt, po, bo, btn_pieces, 112, 16)
        ImageDraw.Draw(bim).rectangle([cut_x, 0, 111, 15], fill=(0, 0, 0, 0))
        x0, x1 = draw_outlined_text(bim, cut_x + 1, 3, text, (255, 255, 255, 255), (0, 0, 0, 255), font_size=9, bold=True)
        if x1 > 111:
            # Retry with slightly smaller font so label never clips at right edge
            bim, bpal = _decode_oam_pieces(opt, po, bo, btn_pieces, 112, 16)
            ImageDraw.Draw(bim).rectangle([cut_x, 0, 111, 15], fill=(0, 0, 0, 0))
            x0, x1 = draw_outlined_text(bim, cut_x + 1, 4, text, (255, 255, 255, 255), (0, 0, 0, 255), font_size=8, bold=True)
        assert x1 <= 112, f"Button {lbl} text overflow: {text!r} ends at {x1}"
        _encode_oam_pieces(bim, bpal, bo, opt, btn_pieces)
        btn_imgs.append((lbl, bim))
        bim.save(os.path.join(opt_dir, f"btn_{lbl}.png"))

    # 4. Data Clear Screens & Top Boxes (linear 4bpp)
    dc0, dc0_pal = _decode_4bpp_linear(opt, 0x06220, 0x06240, 32, 9, transparent_zero=True)
    dark_red = dc0_pal[1] + (255,)
    d0 = ImageDraw.Draw(dc0)
    d0.rectangle([85, 6, 187, 16], fill=dc0.getpixel((175, 10)))
    draw_bitmap_text(dc0, 0, 6, "DATA CLEAR", dark_red, center_x=136, font_size=10, bold=True)
    warn_bg = max((dc0.getpixel((28, 22)), dc0.getpixel((226, 22)), dc0.getpixel((28, 34))), key=sum)
    d0.rectangle([28, 20, 227, 36], fill=warn_bg)
    draw_bitmap_text(dc0, 0, 22, "WARNING!", dark_red, center_x=128, font_size=11, bold=True)
    dc0_body_bg = max((dc0.getpixel((28, 42)), dc0.getpixel((226, 42)), dc0.getpixel((28, 60))), key=sum)
    d0.rectangle([28, 39, 227, 62], fill=dc0_body_bg)
    draw_bitmap_text(dc0, 0, 41, "All saved data will be erased.", dark_red, center_x=128, font_size=9, bold=False)
    draw_bitmap_text(dc0, 0, 51, "Are you sure?", dark_red, center_x=128, font_size=9, bold=False)
    opt[0x06240 : 0x06240 + 0x2400] = _encode_4bpp_linear(dc0, dc0_pal, transparent_zero=True)
    dc0.save(os.path.join(opt_dir, "dc0_confirm.png"))

    dc1, dc1_pal = _decode_4bpp_linear(opt, 0x08640, 0x08660, 32, 9, transparent_zero=True)
    dark_red1 = dc1_pal[1] + (255,)
    d1 = ImageDraw.Draw(dc1)
    d1.rectangle([85, 6, 191, 16], fill=dc1.getpixel((182, 10)))
    draw_bitmap_text(dc1, 0, 6, "DATA CLEARED", dark_red1, center_x=138, font_size=10, bold=True)
    d1.rectangle([30, 22, 226, 60], fill=dc1.getpixel((30, 40)))
    draw_bitmap_text(dc1, 0, 36, "All saved data has been erased.", dark_red1, center_x=128, font_size=9, bold=False)
    opt[0x08660 : 0x08660 + 0x2400] = _encode_4bpp_linear(dc1, dc1_pal, transparent_zero=True)
    dc1.save(os.path.join(opt_dir, "dc1_done.png"))

    aa, aa_pal = _decode_4bpp_linear(opt, 0x0AA60, 0x0AA80, 17, 8, transparent_zero=True)
    ImageDraw.Draw(aa).rectangle([12, 22, 123, 35], fill=aa.getpixel((14, 24)))
    draw_outlined_text(aa, 0, 24, "DATA CLEAR", (255, 255, 255, 255), (0, 0, 0, 255), center_x=68, font_size=9, bold=True)
    opt[0x0AA80 : 0x0AA80 + 17 * 8 * 32] = _encode_4bpp_linear(aa, aa_pal, transparent_zero=True)
    aa.save(os.path.join(opt_dir, "dc_top_confirm.png"))

    bb, bb_pal = _decode_4bpp_linear(opt, 0x0BB80, 0x0BBA0, 17, 8, transparent_zero=True)
    ImageDraw.Draw(bb).rectangle([12, 22, 123, 39], fill=bb.getpixel((14, 30)))
    draw_outlined_text(bb, 0, 26, "DATA CLEARED", (255, 255, 255, 255), (0, 0, 0, 255), center_x=68, font_size=9, bold=True)
    opt[0x0BBA0 : 0x0BBA0 + 17 * 8 * 32] = _encode_4bpp_linear(bb, bb_pal, transparent_zero=True)
    bb.save(os.path.join(opt_dir, "dc_top_done.png"))

    # 5. Five Teal 256x72 Cards inside OPTION2005MAP.bin
    opt_teal_specs = [
        ("adj_game_level", 0x1B2A0, "GAME LEVEL", ["Sets the difficulty", "level during gameplay."], True),
        ("adj_back_light", 0x1D6C0, "BACK LIGHT", ["Changes the screen", "backlight setting."], True),
        ("unlock_char",    0x14640, "NEW CHARACTER", ["A new character", "has been unlocked!"], False),
        ("unlock_coach",   0x16A60, "NEW COACH", ["A new coach", "has been unlocked!"], False),
        ("unlock_team",    0x18E80, "NEW TEAM", ["A new team", "has been unlocked!"], False),
    ]
    opt_cards = []
    for name, off, hdr, lines, has_gfx in opt_teal_specs:
        cim = _draw_teal_card(opt, off, off + 0x20, hdr, lines, has_gfx)
        cim.save(os.path.join(opt_dir, f"{name}.png"))
        opt_cards.append((name, cim))

    assert len(opt) == len(opt_orig) == 202688, f"OPTION2005MAP size changed: {len(opt)}"
    opt_bytes = bytes(opt)
    lz_opt = lz10_compress(opt_bytes)
    assert lz10_decompress(lz_opt) == opt_bytes, "LzOPTION2005MAP round-trip mismatch!"
    with open(os.path.join(packed_menu, "OPTION2005MAP.bin"), "wb") as f:
        f.write(opt_bytes)
    with open(os.path.join(packed_menu, "LzOPTION2005MAP.bin"), "wb") as f:
        f.write(lz_opt)
    print(f"  OPTION2005MAP.bin saved ({len(opt_bytes)}B) + LzOPTION2005MAP.bin ({len(lz_opt)}B)")

    # 6. Eight Teal 256x72 Cards inside Rule2005MAP.bin (+ LzRule2005MAP.bin)
    with open(os.path.join(WORK, "fs", "data", "menu", "Rule2005MAP.bin"), "rb") as f:
        rule_orig = f.read()
    rule = bytearray(rule_orig)

    rule_teal_specs = [
        ("rule_games",     0x11F00, "GAMES TO WIN", ["Changes the number of", "games per set."], True),
        ("rule_sets",      0x14320, "SETS TO WIN", ["Changes the number of", "sets per match."], True),
        ("rule_cgauge",    0x16740, "C.GAUGE SPEED", ["Changes how fast the", "C-Gauge fills up."], True),
        ("rule_cutin",     0x18B60, "S.SHOT CUT-IN", ["Toggles special shot", "cut-in graphics on", "or off."], True),
        ("rule_surrender", 0x1AF80, "SURRENDER", ["Changes the R.K.O.", "match victory rule."], True),
        ("rule_racket",    0x1D3A0, "RACKET COUNT", ["Racket limit per match.", "Losing all rackets", "results in a loss."], True),
        ("rule_court",     0x1F7C0, "COURT TYPE", None, True),
        ("rule_confirm",   0x21BE0, "CONFIRM", ["Confirm rule and court", "settings and continue", "to the next screen."], False),
    ]
    rule_cards = []
    for name, off, hdr, lines, has_gfx in rule_teal_specs:
        cim = _draw_teal_card(rule, off, off + 0x20, hdr, lines, has_gfx)
        cim.save(os.path.join(opt_dir, f"{name}.png"))
        rule_cards.append((name, cim))

    from translate_menus import patch_rule_oam_labels_and_dojos
    patch_rule_oam_labels_and_dojos(rule, 0xC620, 0xC660, 0xA440, 0xC120)

    assert len(rule) == len(rule_orig) == 180416, f"Rule2005MAP size changed: {len(rule)}"
    rule_bytes = bytes(rule)
    lz_rule = lz10_compress(rule_bytes)
    assert lz10_decompress(lz_rule) == rule_bytes, "LzRule2005MAP round-trip mismatch!"
    with open(os.path.join(packed_menu, "Rule2005MAP.bin"), "wb") as f:
        f.write(rule_bytes)
    with open(os.path.join(packed_menu, "LzRule2005MAP.bin"), "wb") as f:
        f.write(lz_rule)
    print(f"  Rule2005MAP.bin saved ({len(rule_bytes)}B) + LzRule2005MAP.bin ({len(lz_rule)}B)")

    # Preview sheets for visual inspection
    os_sheet = Image.new("RGBA", (264 * 3, 206 * 2 + 210 + 185), (20, 24, 34, 255))
    dr_o = ImageDraw.Draw(os_sheet)
    for i, (lbl, im, used, cap) in enumerate(panel_imgs):
        x, y = (i % 3) * 264 + 4, (i // 3) * 206 + 14
        dr_o.text((x, y - 12), f"{lbl} ({used}/{cap}t)", fill=(220, 220, 220))
        os_sheet.alpha_composite(im, (x, y))
    y_mid = 206 * 2 + 6
    dr_o.text((4, y_mid), "CAUTION + DC Top Boxes + Choice Buttons", fill=(255, 220, 120))
    os_sheet.alpha_composite(c_im, (4, y_mid + 16))
    os_sheet.alpha_composite(aa, (92, y_mid + 16))
    os_sheet.alpha_composite(bb, (236, y_mid + 16))
    os_sheet.alpha_composite(dc0, (4, y_mid + 92))
    os_sheet.alpha_composite(dc1, (4, y_mid + 170 - 6))
    # Wait: put dc1 beside dc0 (x=268) and place buttons cleanly at x=536? 15 buttons in 2 cols need ~320px -> widen sheet or stack dc0/dc1 at left!
    os_sheet = Image.new("RGBA", (860, 206 * 2 + 240 + 185), (20, 24, 34, 255))
    dr_o = ImageDraw.Draw(os_sheet)
    for i, (lbl, im, used, cap) in enumerate(panel_imgs):
        x, y = (i % 3) * 264 + 4, (i // 3) * 206 + 14
        dr_o.text((x, y - 12), f"{lbl} ({used}/{cap}t)", fill=(220, 220, 220))
        os_sheet.alpha_composite(im, (x, y))
    dr_o.text((4, y_mid), "CAUTION + DC Top Boxes + DC Screens", fill=(255, 220, 120))
    os_sheet.alpha_composite(c_im, (4, y_mid + 16))
    os_sheet.alpha_composite(aa, (92, y_mid + 16))
    os_sheet.alpha_composite(bb, (236, y_mid + 16))
    os_sheet.alpha_composite(dc0, (4, y_mid + 90))
    os_sheet.alpha_composite(dc1, (268, y_mid + 90))
    dr_o.text((536, y_mid), "15 Choice Buttons", fill=(200, 220, 255))
    for i, (lbl, bim) in enumerate(btn_imgs):
        bx = 536 + (i // 8) * 158
        by = y_mid + 16 + (i % 8) * 20
        dr_o.text((bx, by + 2), lbl, fill=(200, 220, 255))
        os_sheet.alpha_composite(bim, (bx + 26, by))
    y_cards = y_mid + 190
    for i, (name, cim) in enumerate(opt_cards):
        cx = (i % 3) * 264 + 4
        cy = y_cards + (i // 3) * 88 + 12
        dr_o.text((cx, cy - 11), name, fill=(180, 230, 210))
        os_sheet.alpha_composite(cim, (cx, cy))
    os_sheet.save(os.path.join(WORK, "gfx_en_option_preview.png"))

    rs = Image.new("RGBA", (264 * 2, 92 * 4 + 8), (20, 24, 34, 255))
    dr_r = ImageDraw.Draw(rs)
    for i, (name, cim) in enumerate(rule_cards):
        rx = (i % 2) * 264 + 4
        ry = (i // 2) * 92 + 14
        dr_r.text((rx, ry - 12), name, fill=(180, 230, 210))
        rs.alpha_composite(cim, (rx, ry))
    rs.save(os.path.join(WORK, "gfx_en_rule_preview.png"))
    print("Saved gfx_en_option_preview.png and gfx_en_rule_preview.png!")


if __name__ == "__main__":
    translate_shop_dialogs()
    translate_title_narc()
    translate_wlink_narc()
    translate_option_and_rule_maps()
    from translate_menus import translate_team_tactics_solo_maps
    translate_team_tactics_solo_maps()
    from translate_shop_gfx import translate_all_shop_extra_gfx
    translate_all_shop_extra_gfx()
    make_preview_sheets()
