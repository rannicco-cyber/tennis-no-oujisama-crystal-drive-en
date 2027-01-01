"""Translate Team Edit, Tactics Edit, Solo Play, and shared team-name menu graphics strictly in-place.

Uses bundled DejaVu Sans v2.37 via translate_graphics helpers and preserves exact
file sizes and byte offsets (since OVL_03 hardcodes offsets into every *2005MAP.bin).
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont

from narc_utils import lz10_compress, lz10_decompress
from translate_graphics import (
    EN_DIR,
    FONT_BOLD,
    FONT_REG,
    PACKED_DIR,
    WORK,
    _FONT_CACHE,
    _decode_4bpp_linear,
    _decode_4bpp_tilemap,
    _decode_oam_pieces,
    _encode_4bpp_linear,
    _encode_4bpp_tilemap_inplace,
    _encode_oam_pieces,
    _pal_from_buf,
    draw_bitmap_text,
    draw_outlined_text,
    nearest_pal_index,
)


def _dark_ink(pal_rgb):
    """Return the darkest non-zero palette entry as RGBA (never assume pal[1] is dark)."""
    return min(pal_rgb[1:], key=sum) + (255,)


def _bright_bg(samples):
    return max(samples, key=sum)


def _decode_scanline_4bpp(buf, pal_off, dat_off, w, h):
    pal_rgb = _pal_from_buf(buf, pal_off, 16)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    px = im.load()
    for y in range(h):
        for x in range(w):
            b = buf[dat_off + (y * w + x) // 2]
            ci = (b >> 4) if (x & 1) else (b & 0xF)
            px[x, y] = pal_rgb[ci] + (255,)
    return im, pal_rgb


def _encode_scanline_4bpp(img, pal_rgb):
    w, h = img.size
    px = img.load()
    out = bytearray((w * h) // 2)
    for y in range(h):
        for x in range(0, w, 2):
            c0 = nearest_pal_index(px[x, y], pal_rgb, allow_zero=True)
            c1 = nearest_pal_index(px[x + 1, y], pal_rgb, allow_zero=True)
            out[(y * w + x) // 2] = (c0 & 0xF) | ((c1 & 0xF) << 4)
    return bytes(out)


def _get_font(font_size, bold=True):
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
    return font


def _measure_text(text, font_size, bold=True):
    font = _get_font(font_size, bold)
    mask = Image.new("L", (256, 32), 0)
    dr = ImageDraw.Draw(mask)
    if font_size <= 11:
        dr.fontmode = "1"
    dr.text((4, 4), text, fill=255, font=font)
    bbox = mask.getbbox()
    return (bbox[2] - bbox[0]) if bbox else 0


def _draw_text_centered_box(img, cx, cy, text, color, font_size=9, bold=True):
    """Draw non-outlined text mathematically centered on (cx, cy) using inked glyph bbox."""
    font = _get_font(font_size, bold)
    dr = ImageDraw.Draw(img)
    if font_size <= 11:
        dr.fontmode = "1"
    bb = dr.textbbox((0, 0), text, font=font)
    tx = round(cx - (bb[0] + bb[2]) / 2.0)
    ty = round(cy - (bb[1] + bb[3]) / 2.0)
    dr.text((tx, ty), text, font=font, fill=color)
    return (tx + bb[0], tx + bb[2], ty + bb[1], ty + bb[3])


def _draw_outlined_centered_box(img, cx, cy, text, fill, outline, font_size=8, bold=True):
    """Draw 1px-outlined text mathematically centered on (cx, cy) using inked glyph bbox."""
    font = _get_font(font_size, bold)
    dr = ImageDraw.Draw(img)
    if font_size <= 11:
        dr.fontmode = "1"
    bb = dr.textbbox((0, 0), text, font=font)
    tx = round(cx - (bb[0] + bb[2]) / 2.0)
    ty = round(cy - (bb[1] + bb[3]) / 2.0)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx != 0 or dy != 0:
                dr.text((tx + dx, ty + dy), text, font=font, fill=outline)
    dr.text((tx, ty), text, font=font, fill=fill)
    return (tx + bb[0] - 1, tx + bb[2] + 1, ty + bb[1] - 1, ty + bb[3] + 1)


def _draw_outlined_fit(img, x, y, text, fill, outline, max_x, font_sizes=(9, 8, 7), center_x=None, bold=True):
    """Draw outlined text trying descending font sizes so it strictly fits within max_x."""
    w_lim = max_x - x if center_x is None else max_x
    for idx, fs in enumerate(font_sizes):
        tw = _measure_text(text, fs, bold=bold) + 2
        if tw <= w_lim or idx == len(font_sizes) - 1:
            # Half-up offset keeps fs=9/8/7 baselines locked on the same horizontal line
            x0, x1 = draw_outlined_text(
                img, x, y + (font_sizes[0] - fs + 1) // 2, text, fill, outline,
                center_x=center_x, font_size=fs, bold=bold,
            )
            return x0, x1, fs
    return x, x, font_sizes[-1]


def _draw_edit_card(buf, off, header, lines, has_gfx):
    im, pal_rgb = _decode_4bpp_linear(buf, off, off + 0x20, 32, 9, transparent_zero=True)
    dark = _dark_ink(pal_rgb)
    dr = ImageDraw.Draw(im)

    if has_gfx:
        # Right teal box x=108..236; hollow digit at x=112..124
        body_bg = _bright_bg([im.getpixel((230, 58)), im.getpixel((230, 29)), im.getpixel((114, 58))])
        if header is not None:
            dr.rectangle([126, 5, 232, 21], fill=body_bg)
            _draw_outlined_fit(
                im, 128, 7, header, (255, 255, 255, 255), dark,
                max_x=104, font_sizes=(9, 8), center_x=179, bold=True,
            )
        dr.rectangle([111, 24, 233, 62], fill=body_bg)
        y0 = 26 if len(lines) >= 3 else 33
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 114, y0 + li * 11, line, dark, font_size=8, bold=False)
    else:
        # Centered full teal box x=40..216; hollow digit at x=46..58
        body_bg = _bright_bg([im.getpixel((205, 58)), im.getpixel((205, 29)), im.getpixel((48, 58))])
        if header is not None:
            dr.rectangle([62, 5, 210, 21], fill=body_bg)
            _draw_outlined_fit(
                im, 64, 7, header, (255, 255, 255, 255), dark,
                max_x=144, font_sizes=(10, 9, 8), center_x=136, bold=True,
            )
        dr.rectangle([45, 24, 211, 62], fill=body_bg)
        y0 = 27 if len(lines) >= 3 else 33
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 0, y0 + li * 11, line, dark, center_x=128, font_size=9, bold=False)

    buf[off + 0x20 : off + 0x2420] = _encode_4bpp_linear(im, pal_rgb, transparent_zero=True)
    return im


def _translate_edit_map(out_dir, packed_menu):
    with open(os.path.join(WORK, "fs", "data", "menu", "Edit2005MAP.bin"), "rb") as f:
        orig = f.read()
    buf = bytearray(orig)

    # 1. 15 Touch Screen Category Panels (3 color sets x 5 categories)
    pal_offs = [
        0x57C0, 0x68C0, 0x7900, 0x89E0, 0x9AC0,
        0xAAE0, 0xBBE0, 0xCC20, 0xDD00, 0xEDE0,
        0xFE00, 0x10F00, 0x11F40, 0x13020, 0x14100,
    ]
    map_offs = [
        0x62C0, 0x7300, 0x83E0, 0x94C0, 0xA4E0,
        0xB5E0, 0xC620, 0xD700, 0xE7E0, 0xF800,
        0x10900, 0x11940, 0x12A20, 0x13B00, 0x14B20,
    ]
    titles = ["FORMATION", "SHOT ANGLE", "C-GAUGE", "A-GAUGE", "VOICE"]
    color_names = ["B", "G", "Gr"]
    panel_imgs = []

    for i, (po, mo) in enumerate(zip(pal_offs, map_offs)):
        to = po + 0x20
        cap = (mo - to) // 32
        title = titles[i % 5]
        lbl = f"{color_names[i // 5]}{i % 5}"
        im, pal_rgb = _decode_4bpp_tilemap(buf, po, to, mo, 32, 24)
        bar_bg = im.getpixel((200, 10))
        # Clear Japanese top header AND small English subtitle row so tile budget stays minimal & clean
        # Align x start to 8px tile boundary (x=32..223) and try compact placement if needed
        dr = ImageDraw.Draw(im)
        dr.rectangle([34, 3, 221, 25], fill=bar_bg)
        draw_bitmap_text(im, 40, 7, title, (255, 255, 255, 255), font_size=10, bold=True)
        try:
            tiles_out, scr_out, n_used = _encode_4bpp_tilemap_inplace(im, pal_rgb, mo - to, 32, 24)
        except ValueError:
            # Retry snapped to 8px tile row y=8 and slightly tighter text
            im, pal_rgb = _decode_4bpp_tilemap(buf, po, to, mo, 32, 24)
            ImageDraw.Draw(im).rectangle([34, 3, 221, 25], fill=bar_bg)
            draw_bitmap_text(im, 40, 8, title, (255, 255, 255, 255), font_size=9, bold=True)
            tiles_out, scr_out, n_used = _encode_4bpp_tilemap_inplace(im, pal_rgb, mo - to, 32, 24)
        buf[to:mo] = tiles_out
        buf[mo : mo + 0x600] = scr_out
        panel_imgs.append((lbl, im, n_used, cap))
        print(f"  Edit panel {lbl}: {title!r} ({n_used}/{cap} tiles)")

    # 2. 21 Teal ADJUST Cards (0x15120..0x447C0, stride 0x2420)
    card_specs = [
        ("I-Form (No PC)",   ["Front/back formation", "with no position", "switching."], True),
        ("I-Form (PC On)",   ["Front/back formation", "with position", "switching enabled."], True),
        ("Parallel (No PC)", ["Side-by-side formation", "with no position", "switching."], True),
        ("Parallel (PC On)", ["Side-by-side formation", "with position", "switching enabled."], True),
        ("Straight Only",    ["Always aims returns", "straight regardless", "of player position."], True),
        ("Cross Only",       ["Always aims returns", "cross-court regardless", "of player position."], True),
        ("No Preference",    ["Does not restrict", "return direction based", "on player position."], True),
        (None,               ["Aims toward the", "player's side as", "much as possible."], True),
        (None,               ["Aims away from the", "player's side as", "much as possible."], True),
        (None,               ["Actively uses special shots", "as soon as enough gauge fills."], False),
        (None,               ["Fills the C-Gauge to MAX", "before using special shots."], False),
        (None,               ["Never uses the C-Gauge", "(special shots)."], False),
        (None,               ["Awakens as soon as A-Gauge fills", "and uses Super Shots right away."], False),
        (None,               ["Awakens as soon as A-Gauge fills,", "but never uses Super Shots."], False),
        (None,               ["Never uses the A-Gauge", "(Awakening / Super Shots)."], False),
        ("Taunt",            ["Uses 'Taunt' during", "mind-game rallies."], False),
        ("Focus",            ["Uses 'Focus' during", "mind-game rallies."], False),
        ("Praise",           ["Uses 'Praise' during", "mind-game rallies."], False),
        ("No Preference",    ["No specific choice during", "mind-game rallies."], False),
        ("Do Not Use",       ["Uses nothing during", "mind-game rallies."], False),
        ("No Preference",    ["No specific choice during", "mind-game rallies."], False),
    ]
    card_imgs = []
    for idx, (hdr, lines, has_gfx) in enumerate(card_specs):
        off = 0x15120 + idx * 0x2420
        cim = _draw_edit_card(buf, off, hdr, lines, has_gfx)
        card_imgs.append((f"C{idx:02d}", cim))

    # 3. 12 JP Top-Screen Value Sprites (48x16 = 16x16 + 32x16, pal 0x447C0, stride 0x180)
    # CRITICAL: T18 (0x462E0) is 不使用 (Off) and T19 (0x46460) is 指定なし (Any) — swapped vs B18/B19!
    t_pieces = [(0x000, 16, 16, 0, 0), (0x080, 32, 16, 16, 0)]
    t_badge_specs = [
        ("T00", 0x447E0, "I", "NoPC"),
        ("T01", 0x44960, "I", "PC"),
        ("T02", 0x44AE0, "P", "NoPC"),
        ("T03", 0x44C60, "P", "PC"),
    ]
    t_text_specs = [
        ("T04", 0x44DE0, "Straight"),
        ("T05", 0x44F60, "Cross"),
        ("T06", 0x450E0, "Any"),
        ("T15", 0x45E60, "Taunt"),
        ("T16", 0x45FE0, "Focus"),
        ("T17", 0x46160, "Praise"),
        ("T18", 0x462E0, "Off"),
        ("T19", 0x46460, "Any"),
    ]
    t_imgs = []
    for lbl, bo, badge_ch, txt in t_badge_specs:
        im, pal_rgb = _decode_oam_pieces(buf, 0x447C0, bo, t_pieces, 48, 16)
        dr = ImageDraw.Draw(im)
        # Preserve yellow/cyan colored square bevel at x=0..15; replace interior kanji with 'I'/'P'
        badge_fill = im.getpixel((3, 3))
        if badge_fill[3] == 0:
            badge_fill = im.getpixel((4, 4))
        dr.rectangle([2, 2, 12, 12], fill=badge_fill)
        draw_bitmap_text(im, 0, 2, badge_ch, (0, 0, 0, 255), center_x=7, font_size=9, bold=True)
        dr.rectangle([15, 0, 47, 15], fill=(0, 0, 0, 0))
        _, x1, _ = _draw_outlined_fit(
            im, 16, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
            max_x=32, font_sizes=(8, 7), center_x=31, bold=True,
        )
        assert x1 <= 48, f"{lbl} overflow: {txt!r} ends at {x1}"
        _encode_oam_pieces(im, pal_rgb, bo, buf, t_pieces)
        t_imgs.append((lbl, im))

    for lbl, bo, txt in t_text_specs:
        im, pal_rgb = _decode_oam_pieces(buf, 0x447C0, bo, t_pieces, 48, 16)
        ImageDraw.Draw(im).rectangle([0, 0, 47, 15], fill=(0, 0, 0, 0))
        _, x1, _ = _draw_outlined_fit(
            im, 0, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
            max_x=46, font_sizes=(9, 8, 7), center_x=24, bold=True,
        )
        assert x1 <= 48, f"{lbl} overflow: {txt!r} ends at {x1}"
        _encode_oam_pieces(im, pal_rgb, bo, buf, t_pieces)
        t_imgs.append((lbl, im))

    # 4. 12 JP Touch-Screen Choice Buttons (104x16 = 32x16*3 + 8x16, stride 0x340)
    b_pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0), (0x200, 32, 16, 64, 0), (0x300, 8, 16, 96, 0)]
    b_specs = [
        ("B00", 0x47E40, 0x47E60, "I-Form (No PC)"),
        ("B01", 0x47E40, 0x481A0, "I-Form (PC On)"),
        ("B02", 0x47E40, 0x484E0, "Parallel (No PC)"),
        ("B03", 0x47E40, 0x48820, "Parallel (PC On)"),
        ("B04", 0x48B60, 0x48B80, "Straight Only"),
        ("B05", 0x48B60, 0x48EC0, "Cross Only"),
        ("B06", 0x48B60, 0x49200, "No Preference"),
        ("B15", 0x4AF80, 0x4AFA0, "Taunt"),
        ("B16", 0x4AF80, 0x4B2E0, "Focus"),
        ("B17", 0x4AF80, 0x4B620, "Praise"),
        ("B18", 0x4AF80, 0x4B960, "No Preference"),
        ("B19", 0x4AF80, 0x4BCA0, "Do Not Use"),
    ]
    b_imgs = []
    for lbl, po, bo, txt in b_specs:
        im, pal_rgb = _decode_oam_pieces(buf, po, bo, b_pieces, 104, 16)
        ImageDraw.Draw(im).rectangle([16, 0, 103, 15], fill=(0, 0, 0, 0))
        _, x1, _ = _draw_outlined_fit(
            im, 18, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
            max_x=103, font_sizes=(9, 8, 7), bold=True,
        )
        assert x1 <= 104, f"{lbl} overflow: {txt!r} ends at {x1}"
        _encode_oam_pieces(im, pal_rgb, bo, buf, b_pieces)
        b_imgs.append((lbl, im))

    assert len(buf) == len(orig) == 326880
    out_bytes = bytes(buf)
    lz_bytes = lz10_compress(out_bytes)
    assert lz10_decompress(lz_bytes) == out_bytes, "LzEdit2005MAP round-trip mismatch!"
    with open(os.path.join(packed_menu, "Edit2005MAP.bin"), "wb") as f:
        f.write(out_bytes)
    with open(os.path.join(packed_menu, "LzEdit2005MAP.bin"), "wb") as f:
        f.write(lz_bytes)
    print(f"  Edit2005MAP.bin saved ({len(out_bytes)}B) + LzEdit2005MAP.bin ({len(lz_bytes)}B)")

    # Preview sheet
    sh = Image.new("RGBA", (264 * 3, 198 * 5 + 88 * 7 + 140), (20, 24, 34, 255))
    dr = ImageDraw.Draw(sh)
    # 5 Blue panels + row 1 of Gold & Green samples? Show all 15 in 3 cols x 5 rows!
    for i, (lbl, im, used, cap) in enumerate(panel_imgs):
        x, y = (i // 5) * 264 + 4, (i % 5) * 198 + 14
        dr.text((x, y - 12), f"{lbl} ({used}/{cap}t)", fill=(220, 220, 220))
        sh.alpha_composite(im, (x, y))
    yc = 198 * 5 + 8
    for i, (lbl, cim) in enumerate(card_imgs):
        x, y = (i % 3) * 264 + 4, yc + (i // 3) * 88 + 12
        dr.text((x, y - 11), lbl, fill=(180, 230, 210))
        sh.alpha_composite(cim, (x, y))
    yb = yc + 88 * 7 + 8
    dr.text((4, yb), "Top Value Sprites (T00..T19, note T18=Off T19=Any)", fill=(255, 220, 120))
    for i, (lbl, tim) in enumerate(t_imgs):
        x, y = (i % 4) * 90 + 4, yb + 14 + (i // 4) * 22
        dr.text((x, y + 3), lbl, fill=(200, 220, 255))
        sh.alpha_composite(tim, (x + 26, y))
    dr.text((380, yb), "Choice Buttons (B00..B19)", fill=(255, 220, 120))
    for i, (lbl, bim) in enumerate(b_imgs):
        x, y = 380 + (i // 6) * 145, yb + 14 + (i % 6) * 19
        dr.text((x, y + 3), lbl, fill=(200, 220, 255))
        sh.alpha_composite(bim, (x + 26, y))
    sh.save(os.path.join(WORK, "gfx_en_edit_preview.png"))


def _clean_hex_kanji_indexed(buf, pal_off, dat_off):
    """Remove JP kanji and center native EN pixel art directly in 4bpp palette-index space (zero quantization)."""
    w, h = 128, 64
    grid = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            b = buf[dat_off + (y * w + x) // 2]
            ci = (b >> 4) if (x & 1) else (b & 0xF)
            grid[y][w - 1 - x] = ci

    hc_set = {7, 8, 9}
    hc_tile = [[None] * 20 for _ in range(12)]
    for y in range(4, 59):
        for x in range(w):
            ci = grid[y][x]
            if ci in hc_set:
                my, mx = y % 12, x % 20
                prev = hc_tile[my][mx]
                if prev is not None and prev != ci:
                    raise ValueError(f"Honeycomb tile conflict at ({mx},{my}) off=0x{dat_off:X}: {prev} vs {ci}")
                hc_tile[my][mx] = ci
    missing = [(mx, my) for my in range(12) for mx in range(20) if hc_tile[my][mx] is None]
    assert not missing, f"Honeycomb 12x20 tile missing cells at 0x{dat_off:X}: {missing[:10]}"

    # Replace JP kanji indices (10..15) strictly inside hex body (bevel uses 1, 2, 4, 5)
    kan_set = {10, 11, 12, 13, 14, 15}
    for y in range(19, 32):
        for x in range(74):
            if grid[y][x] in kan_set:
                grid[y][x] = hc_tile[y % 12][x % 20]

    # Shift native English pixel art (indices 3, 6 at y=32..44) up by 7px to dead-center (y=26..36)
    eng_set = {3, 6}
    eng_pixels = []
    for y in range(32, 45):
        for x in range(74):
            ci = grid[y][x]
            if ci in eng_set:
                eng_pixels.append((x, y, ci))
                grid[y][x] = hc_tile[y % 12][x % 20]
    for x, y, ci in eng_pixels:
        grid[y - 7][x] = ci

    # Flip back horizontally and write raw 4bpp nibbles directly
    for y in range(h):
        for x in range(0, w, 2):
            c0 = grid[y][w - 1 - x]
            c1 = grid[y][w - 1 - (x + 1)]
            buf[dat_off + (y * w + x) // 2] = (c0 & 0xF) | ((c1 & 0xF) << 4)

    pal_rgb = _pal_from_buf(buf, pal_off, 16)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = pal_rgb[grid[y][x]] + (255,)
    return im, f"eng={len(eng_pixels)}px,shift=-7"


def _draw_mode_card(buf, off, header, lines, has_footer=False, has_warn_icon=False, is_red=False):
    from collections import Counter

    im, pal_rgb = _decode_4bpp_linear(buf, off, off + 0x20, 32, 9, transparent_zero=True)
    dark = _dark_ink(pal_rgb)
    dr = ImageDraw.Draw(im)
    px = im.load()

    if header is not None:
        if has_warn_icon:
            hdr_bg = _bright_bg([im.getpixel((84, 10)), im.getpixel((196, 10))])
            dr.rectangle([77, 6, 202, 16], fill=hdr_bg)
            draw_bitmap_text(im, 0, 6, header, dark, center_x=140, font_size=9 if len(header) > 12 else 10, bold=True)
        else:
            hdr_bg = _bright_bg([im.getpixel((66, 10)), im.getpixel((189, 10))])
            dr.rectangle([64, 6, 191, 16], fill=hdr_bg)
            fs = 8 if len(header) > 15 else 9
            draw_bitmap_text(im, 0, 6 + (1 if fs == 8 else 0), header, dark, center_x=128, font_size=fs, bold=True)

    if is_red:
        # Auto-detect exact red warning banner (y=24..38) and pink body box (y=40..65)
        w_bg = Counter(px[x, y][:3] for y in range(25, 37) for x in range(22, 50)).most_common(1)[0][0]
        b_bg = Counter(px[x, y][:3] for y in range(42, 62) for x in range(22, 50)).most_common(1)[0][0]
        dr.rectangle([20, 24, 235, 38], fill=w_bg + (255,))
        draw_bitmap_text(im, 0, 25, "WARNING!", dark, center_x=128, font_size=11, bold=True)
        dr.rectangle([20, 40, 235, 65], fill=b_bg + (255,))
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 0, 42 + li * 11, line, dark, center_x=128, font_size=9, bold=False)
    elif has_footer:
        # Auto-detect exact body box bounds (works for both wide D.U.S. x=21..234 and narrow tour x=60..195!)
        c_body = Counter(px[x, y][:3] for y in range(26, 46) for x in range(80, 176)).most_common(1)[0][0]
        b_xs = [x for x in range(256) if px[x, 36][:3] == c_body]
        x0, x1 = b_xs[0], b_xs[-1]
        b_ys = [y for y in range(22, 58) if px[x0 + 1, y][:3] == c_body]
        y0_b, y1_b = b_ys[0], b_ys[-1]
        dr.rectangle([x0, y0_b, x1, y1_b], fill=c_body + (255,))
        y0 = y0_b + 1 if len(lines) >= 3 else y0_b + 4
        dy = 9 if len(lines) >= 3 else 11
        fs = 8 if len(lines) >= 3 else 9
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 0, y0 + li * dy, line, dark, center_x=128, font_size=fs, bold=False)

        # Auto-detect footer bar color & preserve rightmost 3 or 4 dots untouched
        c_foot = Counter(px[x, y][:3] for y in range(56, 65) for x in range(x0 + 2, x0 + 40)).most_common(1)[0][0]
        f_xs = [x for x in range(x0 + 2, x1 - 1) if any(px[x, y][:3] != c_foot for y in range(56, 65))]
        clusters = []
        for x in f_xs:
            if not clusters or x > clusters[-1][1] + 2:
                clusters.append([x, x])
            else:
                clusters[-1][1] = x
        # Leftmost wide cluster (>15px) is 難易度; remaining clusters to its right are the circular dots
        dots = [c for c in clusters if (c[1] - c[0] + 1) <= 10]
        first_dot_x = dots[0][0] if len(dots) >= 3 else (188 if off == 0x4CC20 else 160)
        fg_cands = [
            px[x, y]
            for x in range(x0 + 2, max(x0 + 3, first_dot_x - 2))
            for y in range(56, 65)
            if px[x, y][:3] != c_foot
        ]
        footer_fg = max(fg_cands, key=sum) if fg_cands else c_body + (255,)
        dr.rectangle([x0 + 2, 55, first_dot_x - 2, 65], fill=c_foot + (255,))
        draw_bitmap_text(im, first_dot_x - 22, 56, "LV.", footer_fg, font_size=8, bold=True)
    else:
        # Wide mode card (auto-detect body box x=21..234, y=25..65)
        c_body = Counter(px[x, y][:3] for y in range(26, 46) for x in range(80, 176)).most_common(1)[0][0]
        b_xs = [x for x in range(256) if px[x, 36][:3] == c_body]
        x0, x1 = b_xs[0], b_xs[-1]
        b_ys = [y for y in range(22, 68) if px[x0 + 1, y][:3] == c_body]
        y0_b, y1_b = b_ys[0], b_ys[-1]
        dr.rectangle([x0, y0_b, x1, y1_b], fill=c_body + (255,))
        y0 = y0_b + 3 if len(lines) >= 3 else y0_b + 9
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 0, y0 + li * 11, line, dark, center_x=128, font_size=9, bold=False)

    buf[off + 0x20 : off + 0x2420] = _encode_4bpp_linear(im, pal_rgb, transparent_zero=True)
    return im


def _translate_mode_map(packed_menu):
    with open(os.path.join(WORK, "fs", "data", "menu", "Mode2005MAP.bin"), "rb") as f:
        orig = f.read()
    buf = bytearray(orig)

    # 1. Four 3D Hex Textures (scanline 128x64, horizontally mirrored, edited directly in index space)
    hex_imgs = []
    for lbl, off in [
        ("prac_sel", 0x12FC0),
        ("prac_off", 0x13FE0),
        ("off_sel",  0x15000),
        ("off_off",  0x16020),
    ]:
        cleaned, info = _clean_hex_kanji_indexed(buf, off, off + 0x20)
        print(f"  Mode hex {lbl}: {info}")
        hex_imgs.append((lbl, cleaned))

    # 2. Top-Screen 試合形式 Bar (0x10340 pal + 0x10360 data, scanline 256x40, horizontally mirrored)
    bar_im, bar_pal = _decode_scanline_4bpp(buf, 0x10340, 0x10360, 256, 40)
    bar_up = bar_im.transpose(Image.FLIP_LEFT_RIGHT)
    pill_bg = bar_up.getpixel((12, 16))
    ImageDraw.Draw(bar_up).rectangle([12, 11, 61, 22], fill=pill_bg)
    _draw_outlined_centered_box(
        bar_up, 36.0, 16.5, "FORMAT", (255, 255, 255, 255), (0, 0, 0, 255),
        font_size=8, bold=True,
    )
    buf[0x10360 : 0x10360 + 0x1400] = _encode_scanline_4bpp(bar_up.transpose(Image.FLIP_LEFT_RIGHT), bar_pal)

    # 3. 45 Mode & Tournament List Sprites (128x16 = 4 x 32x16, stride 0x400)
    list_pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0), (0x200, 32, 16, 64, 0), (0x300, 32, 16, 96, 0)]
    list_groups = [
        (0x18BC0, ["Official", "Practice", "Singles", "Doubles", "TR Singles", "SV Singles", "Mix Match", "Wireless"]),
        (0x1AC00, ["Seigaku Ranking", "Tokyo Pref. Singles", "Kanto Singles", "Nationals Singles", "Jr. Select Tourney", "Top of Lefty", "Open Cup Singles", "Baku-Tei Fest: Solo"]),
        (0x1CC40, ["Ultimate Singles", "Iron Plate 1", "Maximum Overkill S", None, "Tokyo Pref. Doubles", "Kanto Doubles", "Nationals Doubles", "Open Cup Doubles"]),
        (0x1EC80, ["Baku-Tei Fest: Pair", "Ultimate Doubles", "Side by Side", "Iron Plate 2", "Maximum Overkill D", "T-1 Tournament", "R-1 Tournament", "U-1 Tournament", "I-1 Tournament", "M-1 Tournament", "King of Strokers"]),
        (0x218C0, ["Spirit of Hardcore", "Iron Plate 3", "Tokyo Pref. Team", "Kanto Team", "Nationals Team", "Open Cup Teams", "Baku-Tei Fest: Team", "Ultimate Teams"]),
        (0x23900, ["Iron Plate 4", "No Data"]),
    ]
    # Left-slot mode labels in the FORMAT bar share a 41px slot before Sprite 2 begins
    narrow_mode_offsets = {0x18C00, 0x19000, 0x1A800}
    list_imgs = []
    for po, labels in list_groups:
        for k, txt in enumerate(labels):
            bo = po + 0x40 + k * 0x400
            im, pal_rgb = _decode_oam_pieces(buf, po, bo, list_pieces, 128, 16)
            if txt is not None:
                ImageDraw.Draw(im).rectangle([0, 0, 127, 15], fill=(0, 0, 0, 0))
                if bo in narrow_mode_offsets:
                    _, _, _ = _draw_outlined_fit(
                        im, 1, 2, txt, (255, 255, 255, 255), (0, 0, 0, 255),
                        max_x=40, font_sizes=(9, 8), bold=True,
                    )
                    bb = im.getbbox()
                    assert bb is not None and bb[2] <= 41, (
                        f"Narrow mode sprite 0x{bo:05X} overflow: {txt!r} bbox={bb} (> 41px)"
                    )
                else:
                    _, x1, _ = _draw_outlined_fit(
                        im, 2, 2, txt, (255, 255, 255, 255), (0, 0, 0, 255),
                        max_x=127, font_sizes=(9, 8), bold=True,
                    )
                    assert x1 <= 128, f"Mode list sprite 0x{bo:05X} overflow: {txt!r} ends at {x1}"
                _encode_oam_pieces(im, pal_rgb, bo, buf, list_pieces)
            list_imgs.append((f"0x{bo:05X}", im))

    # 4. 43 Mode & Tournament Cards (0x241E0..0x85340, stride 0x2420) + Continue Card (0x8F3C0)
    card_specs = [
        ("OFFICIAL MATCH",     ["Win through tournaments", "under each set of rules."], False, False),
        ("PRACTICE MATCH",     ["Play freely with your own", "custom match rules."], False, False),
        ("SINGLES",            ["Standard 1-on-1 singles", "match mode."], False, False),
        ("DOUBLES",            ["Standard 2-on-2 doubles", "match mode."], False, False),
        ("TR SINGLES",         ["3-on-3 relay singles match.", "Swap players freely anytime", "(except during special shots)."], False, False),
        ("SV SINGLES",         ["3-on-3 elimination singles.", "Defeat all 3 opposing", "players to win."], False, False),
        ("MIX MATCH",          ["4-player team battle: 1 doubles", "& 2 singles matches. First", "team to 2 wins takes it."], False, False),
        ("SEIGAKU RANKING",    ["Win through a tournament", "against Seigaku members."], True, False),
        ("TOKYO SINGLES",      ["Win through a tournament", "against Tokyo Pref. rivals."], True, False),
        ("KANTO SINGLES",      ["Win through a tournament", "against Kanto rivals."], True, False),
        ("NATIONALS SINGLES",  ["Win through a tournament", "against Nationals rivals."], True, False),
        ("JR. SELECT TOURNEY", ["Win through a tournament", "against Jr. Select members."], True, False),
        ("TOP OF LEFTY",       ["A tournament exclusively", "for left-handed players."], True, False),
        ("OPEN CUP SINGLES",   ["An open tournament with no", "age or gender restrictions."], True, False),
        ("BAKU-TEI: SOLO",     ["Only 1 racket allowed;", "surrender rule is enabled."], True, False),
        ("ULTIMATE SINGLES",   ["A tournament locked to", "Hard difficulty."], True, False),
        ("IRON PLATE 1",       ["A tournament with special", "shot cut-ins turned OFF."], True, False),
        ("MAX OVERKILL S",     ["Gauge locked at MAX;", "surrender rule is disabled."], True, False),
        (None,                 ["High prize, but losing forfeits", "your player! You may quit", "between matches."], True, True),
        ("TOKYO DOUBLES",      ["Win through a tournament", "against Tokyo Pref. rivals."], True, False),
        ("KANTO DOUBLES",      ["Win through a tournament", "against Kanto rivals."], True, False),
        ("NATIONALS DOUBLES",  ["Win through a tournament", "against Nationals rivals."], True, False),
        ("OPEN CUP DOUBLES",   ["An open tournament with no", "age or gender restrictions."], True, False),
        ("BAKU-TEI: PAIR",     ["Only 1 racket allowed;", "surrender rule is enabled."], True, False),
        ("ULTIMATE DOUBLES",   ["A tournament locked to", "Hard difficulty."], True, False),
        ("SIDE BY SIDE",       ["Team up via wireless co-op", "to win the tournament."], True, False),
        ("IRON PLATE 2",       ["A tournament with special", "shot cut-ins turned OFF."], True, False),
        ("MAX OVERKILL D",     ["Gauge locked at MAX;", "surrender rule is disabled."], True, False),
        ("T-1 TOURNAMENT",     ["Win through a standard", "TR Singles tournament."], True, False),
        ("R-1 TOURNAMENT",     ["Only 1 racket allowed;", "surrender rule is enabled."], True, False),
        ("U-1 TOURNAMENT",     ["A tournament locked to", "Hard difficulty."], True, False),
        ("I-1 TOURNAMENT",     ["A tournament with special", "shot cut-ins turned OFF."], True, False),
        ("M-1 TOURNAMENT",     ["Gauge locked at MAX;", "surrender rule is disabled."], True, False),
        ("KING OF STROKERS",   ["Win through a standard", "SV Singles tournament."], True, False),
        ("SPIRIT OF HARDCORE", ["A tournament locked to", "Hard difficulty."], True, False),
        ("IRON PLATE 3",       ["A tournament with special", "shot cut-ins turned OFF."], True, False),
        ("TOKYO TEAM",         ["Win through a tournament", "against Tokyo Pref. rivals."], True, False),
        ("KANTO TEAM",         ["Win through a tournament", "against Kanto rivals."], True, False),
        ("NATIONALS TEAM",     ["Win through a tournament", "against Nationals rivals."], True, False),
        ("OPEN CUP TEAMS",     ["An open tournament with no", "age or gender restrictions."], True, False),
        ("BAKU-TEI: TEAM",     ["Only 1 racket allowed;", "surrender rule is enabled."], True, False),
        ("ULTIMATE TEAMS",     ["A tournament locked to", "Hard difficulty."], True, False),
        ("IRON PLATE 4",       ["A tournament with special", "shot cut-ins turned OFF."], True, False),
    ]
    card_imgs = []
    for i, (hdr, lines, has_footer, has_warn) in enumerate(card_specs):
        off = 0x241E0 + i * 0x2420
        cim = _draw_mode_card(buf, off, hdr, lines, has_footer=has_footer, has_warn_icon=has_warn)
        card_imgs.append((f"{i:02d}", cim))
    cont_im = _draw_mode_card(
        buf, 0x8F3C0, "CONTINUE",
        ["Choose to resume your", "saved data or start a", "new game."],
        has_footer=False, has_warn_icon=True,
    )
    card_imgs.append(("CONT", cont_im))

    # 5. Four Red Warning Cards
    red_specs = [
        (0x85340, None,              ["You cannot lose any more", "characters, so you cannot enter."]),
        (0x87760, "TOP OF LEFTY",    ["You do not have enough left-handed", "characters to enter."]),
        (0x89B80, None,              ["Cannot enter while Intrude", "setting is turned ON."]),
        (0x93580, "CANNOT CONTINUE", ["Cannot continue because your", "active character was lost."]),
    ]
    red_imgs = []
    for off, hdr, lines in red_specs:
        rim = _draw_mode_card(buf, off, hdr, lines, has_warn_icon=True, is_red=True)
        red_imgs.append((f"R{off:05X}", rim))

    # 6. 11 Continue / Save / Match Sprites (64x16 = 2 x 32x16, pal 0x917E0, stride 0x200)
    cs_pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    cs_specs = [
        (0x91800, "OVERWRITE",  True),
        (0x91A00, "CONTINUE",   True),
        (0x91C00, "MATCH 1",    False),
        (0x91E00, "MATCH 2",    False),
        (0x92000, "MATCH 3",    False),
        (0x92200, "MATCH 4",    False),
        (0x92400, "NEW GAME",   True),
        (0x92600, "CONTINUE",   True),
        (0x92800, "QUIT MATCH", True),
        (0x92A00, "CONTINUE",   True),
        (0x92C00, "WINS",       False),
    ]
    cs_imgs = []
    for bo, txt, is_pill in cs_specs:
        im, pal_rgb = _decode_oam_pieces(buf, 0x917E0, bo, cs_pieces, 64, 16)
        dr = ImageDraw.Draw(im)
        if is_pill:
            pill_bg = im.getpixel((2, 7))
            dr.rectangle([4, 3, 59, 12], fill=pill_bg)
            _, x1, _ = _draw_outlined_fit(
                im, 0, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
                max_x=54, font_sizes=(8, 7), center_x=32, bold=True,
            )
            assert x1 <= 62, f"Pill sprite 0x{bo:05X} overflow: {txt!r} ends at {x1}"
        else:
            dr.rectangle([0, 0, 63, 15], fill=(0, 0, 0, 0))
            _, x1, _ = _draw_outlined_fit(
                im, 0, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
                max_x=62, font_sizes=(9, 8, 7), center_x=32, bold=True,
            )
            assert x1 <= 64, f"Sprite 0x{bo:05X} overflow: {txt!r} ends at {x1}"
        _encode_oam_pieces(im, pal_rgb, bo, buf, cs_pieces)
        cs_imgs.append((f"0x{bo:05X}", im))

    assert len(buf) == len(orig) == 612768
    with open(os.path.join(packed_menu, "Mode2005MAP.bin"), "wb") as f:
        f.write(buf)
    print(f"  Mode2005MAP.bin saved ({len(buf)}B)")

    # Preview 1: hexes + bar + 45 list sprites + 11 continue/match sprites + 4 red cards
    sh = Image.new("RGBA", (620, 680), (20, 24, 34, 255))
    dr = ImageDraw.Draw(sh)
    dr.text((4, 2), "4 3D Hex Textures (upright view)", fill=(255, 220, 120))
    for i, (lbl, him) in enumerate(hex_imgs):
        sh.alpha_composite(him, (4 + i * 134, 16))
    dr.text((4, 84), "Top Bar (upright view)", fill=(255, 220, 120))
    sh.alpha_composite(bar_up, (4, 98))
    dr.text((276, 84), "11 Continue/Save/Match Sprites", fill=(255, 220, 120))
    for i, (lbl, cim) in enumerate(cs_imgs):
        sh.alpha_composite(cim, (276 + (i % 4) * 68, 98 + (i // 4) * 18))
    dr.text((4, 158), "45 Mode & Tournament List Sprites", fill=(255, 220, 120))
    for i, (lbl, lim) in enumerate(list_imgs):
        x, y = (i // 16) * 195 + 4, 172 + (i % 16) * 19
        dr.text((x, y + 3), lbl[2:], fill=(180, 200, 220))
        sh.alpha_composite(lim, (x + 42, y))
    dr.text((4, 488), "4 Red Warning Cards", fill=(255, 160, 160))
    for i, (lbl, rim) in enumerate(red_imgs):
        sh.alpha_composite(rim, (4 + (i % 2) * 268, 504 + (i // 2) * 82))
    sh.save(os.path.join(WORK, "gfx_en_mode_preview.png"))

    # Preview 2: all 44 teal/orange cards (4 cols x 11 rows)
    shc = Image.new("RGBA", (264 * 4, 86 * 11 + 8), (20, 24, 34, 255))
    drc = ImageDraw.Draw(shc)
    for i, (lbl, cim) in enumerate(card_imgs):
        x, y = (i % 4) * 264 + 4, (i // 4) * 86 + 14
        drc.text((x, y - 12), lbl, fill=(180, 230, 210))
        shc.alpha_composite(cim, (x, y))
    shc.save(os.path.join(WORK, "gfx_en_mode_cards_preview.png"))


CHAR_NAME_GROUPS = [
    (0x0000, ["R. Echizen", "K. Tezuka", "S. Inui", "K. Tachibana", "H. Mizuki", "T. Dan", "K. Atobe"]),
    (0x0E20, ["K. Aoi", "G. Sanada", "A. Tachibana", "T. Sakaki", "N. Echizen", "Smith"]),
    (0x1A40, ["Sumire R.", "Ojii", "M. Banda", "Y. Yamato", "S. Yukimura"]),
    (0x2460, ["R. Echizen", "K. Kaido", "T. Momoshiro", "T. Kawamura", "E. Kikumaru", "S. Oishi", "S. Fuji", "K. Tezuka", "S. Inui"]),
    (0x3680, ["A. Kamio", "S. Ibu", "T. Ishida", "M. Sakurai", "K. Tachibana"]),
    (0x40A0, ["Y. Akazawa", "A. Kisarazu", "S. Yanagisawa", "Y. Fuji", "H. Mizuki", "I. Kaneda"]),
    (0x4CC0, ["K. Sengoku", "J. Akutsu", "T. Dan", "K. Minami", "M. Higashikata", "T. Muromachi"]),
    (0x58E0, ["K. Atobe", "M. Kabaji", "G. Mukahi", "Y. Oshitari", "R. Shishido", "C. Otori", "J. Akutagawa", "W. Hiyoshi", "H. Taki"]),
    (0x6B00, ["H. Amane", "H. Kurobane", "K. Aoi", "K. Saeki", "M. Itsuki", "R. Kisarazu"]),
    (0x7720, ["A. Kirihara", "G. Sanada", "R. Yanagi", "J. Kuwahara", "H. Yagyu", "B. Marui", "M. Nio"]),
    (0x8540, ["A. Tachibana", "Sakuno R.", "R. Takeuchi", "N. Echizen", "T. Sakaki", "Smith", "M. Fukushi", "Y. Kiraku"]),
]


def _translate_74_char_names(buf, base_pal_off, capture=False, align="pill"):
    """Translate 74 64x16 OAM character/coach names in-place with fixed baseline.

    align="pill": center inside the Character Select oval pill (OAM at (144,162),
        pill interior NDS x=130..213 / y=163..174 -> sprite cx=28.0, capitals
        locked to sprite y=3..10, ascenders y=2, descenders y=11, outline y=1..12).
    align="left": left-align next to [P 1]/[C 2] on the VS nameplate with the
        same fixed baseline.
    """
    pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    font = _get_font(11, bold=True)
    max_w = 53 if align == "pill" else 60
    captured = []
    for rel_po, names in CHAR_NAME_GROUPS:
        po = base_pal_off + rel_po
        pal_u16 = struct.unpack_from("<16H", buf, po)
        assert pal_u16[0] == 0x76A0 and pal_u16[4] == 0x7FFF, (
            f"Unexpected char-name palette @ 0x{po:05X}: {[hex(v) for v in pal_u16[:8]]}"
        )
        for k, txt in enumerate(names):
            bo = po + 0x20 + k * 0x200
            _, pal_rgb = _decode_oam_pieces(buf, po, bo, pieces, 64, 16)
            # Render at fs=11 Bold AA on fixed y=4 origin; never vertically crop with getbbox()
            tmp = Image.new("L", (200, 24), 0)
            ImageDraw.Draw(tmp).text((8, 4), txt, font=font, fill=255)
            tpx = tmp.load()
            ink_xs = [x for x in range(200) if any(tpx[x, y] >= 65 for y in range(24))]
            assert ink_xs, f"No visible ink pixels rendered for {txt!r}"
            # Fixed typographic band for DejaVuSans-Bold fs=11 @ y=4:
            # y=6 ascenders, y=7..14 capitals & baseline, y=15..16 descenders
            crop = tmp.crop((ink_xs[0], 6, ink_xs[-1] + 1, 17))
            cw, ch = crop.size
            assert ch == 11
            if cw > max_w:
                crop = crop.resize((max_w, ch), Image.Resampling.LANCZOS)
                cw = max_w
            # Fold descender row 10 into row 9 so descenders stay at sprite y=11 (outline y=12)
            # while capitals stay strictly locked to sprite y=3..10 across all 74 characters.
            cpx = crop.load()
            for x in range(cw):
                if cpx[x, 10] > cpx[x, 9]:
                    cpx[x, 9] = cpx[x, 10]
                cpx[x, 10] = 0

            m = Image.new("L", (64, 16), 0)
            if align == "pill":
                px_x = max(1, min(64 - cw - 1, int(28.0 - cw / 2.0 + 0.5)))
            else:
                px_x = 1
            px_y = 2
            m.paste(crop, (px_x, px_y))
            mpx = m.load()

            im = Image.new("RGBA", (64, 16), (0, 0, 0, 0))
            px = im.load()
            for y in range(16):
                for x in range(64):
                    if mpx[x, y] >= 48:
                        for dy in (-1, 0, 1):
                            for dx in (-1, 0, 1):
                                nx, ny = x + dx, y + dy
                                if 0 <= nx < 64 and 0 <= ny < 16:
                                    px[nx, ny] = (0, 0, 0, 255)
            # Quantize fill onto native grayscale ramp pal_rgb[2..4]
            for y in range(16):
                for x in range(64):
                    v = mpx[x, y]
                    if v >= 180:
                        px[x, y] = pal_rgb[4] + (255,)
                    elif v >= 115:
                        px[x, y] = pal_rgb[3] + (255,)
                    elif v >= 65:
                        px[x, y] = pal_rgb[2] + (255,)

            im_bb = im.getbbox()
            if align == "pill":
                assert (
                    im_bb is not None
                    and im_bb[0] >= 0
                    and im_bb[1] >= 1
                    and im_bb[2] <= 57
                    and im_bb[3] <= 13
                ), f"Char sprite 0x{bo:05X} pill bounds overflow: {txt!r} bbox={im_bb}"
                ixs = [x for y in range(16) for x in range(64) if mpx[x, y] >= 65]
                ink_cx = (min(ixs) + max(ixs) + 1) / 2.0
                assert 27.5 <= ink_cx <= 28.5, (
                    f"Char sprite 0x{bo:05X} ink cx={ink_cx:.2f} outside [27.5, 28.5] for {txt!r}"
                )
            else:
                assert (
                    im_bb is not None
                    and im_bb[0] >= 0
                    and im_bb[1] >= 1
                    and im_bb[2] <= 64
                    and im_bb[3] <= 13
                ), f"Char sprite 0x{bo:05X} overflow: {txt!r} bbox={im_bb}"
            _encode_oam_pieces(im, pal_rgb, bo, buf, pieces)
            if capture:
                captured.append((txt, im))
    return captured


def _translate_intrude_buttons(packed_menu):
    # 1. MenuINTO2005MAP.bin (4 x 64x64 tiled buttons at 0x00020..0x01820)
    with open(os.path.join(WORK, "fs", "data", "menu", "MenuINTO2005MAP.bin"), "rb") as f:
        into_orig = f.read()
    into = bytearray(into_orig)
    into_imgs = []
    for idx, bo in enumerate([0x00020, 0x00820, 0x01020, 0x01820]):
        im, pal_rgb = _decode_oam_pieces(into, 0x00000, bo, [(0, 64, 64, 0, 0)], 64, 64)
        bg = im.getpixel((16, 16))
        dr = ImageDraw.Draw(im)
        dr.rectangle([15, 17, 25, 28], fill=bg)
        dr.rectangle([42, 17, 52, 28], fill=bg)
        _encode_oam_pieces(im, pal_rgb, bo, into, [(0, 64, 64, 0, 0)])
        into_imgs.append((f"INTO{idx}", im))
    assert len(into) == len(into_orig) == 21600
    with open(os.path.join(packed_menu, "MenuINTO2005MAP.bin"), "wb") as f:
        f.write(into)
    print(f"  MenuINTO2005MAP.bin saved ({len(into)}B)")

    # 2. ALL2005MAP.bin (2 x 64x64 tiled INTRUDE buttons at 0x20940 & 0x22940)
    with open(os.path.join(WORK, "fs", "data", "menu", "ALL2005MAP.bin"), "rb") as f:
        all_orig = f.read()
    all_b = bytearray(all_orig)
    all_imgs = []
    for idx, bo in enumerate([0x20940, 0x22940]):
        im, pal_rgb = _decode_oam_pieces(all_b, 0x1F120, bo, [(0, 64, 64, 0, 0)], 64, 64)
        bg = im.getpixel((16, 23))
        dr = ImageDraw.Draw(im)
        dr.rectangle([15, 27, 25, 36], fill=bg)
        dr.rectangle([42, 27, 52, 36], fill=bg)
        _encode_oam_pieces(im, pal_rgb, bo, all_b, [(0, 64, 64, 0, 0)])
        all_imgs.append((f"ALL{idx}", im))
    # Also translate all 74 character/coach name sprites inside ALL2005MAP.bin (0x23140..0x2C6A0)
    char_imgs = _translate_74_char_names(all_b, 0x23140, capture=True)
    assert len(all_b) == len(all_orig) == 314464
    with open(os.path.join(packed_menu, "ALL2005MAP.bin"), "wb") as f:
        f.write(all_b)
    print(f"  ALL2005MAP.bin saved ({len(all_b)}B, incl. 74 char names)")

    # Save dedicated 2x-zoomed preview sheet for all 74 character/coach names + pill centering simulation
    pill_names = ["T. Momoshiro", "T. Kawamura", "R. Echizen", "K. Tezuka", "M. Higashikata", "S. Fuji", "Smith", "Ojii"]
    by_name = {}
    for txt, cim in char_imgs:
        if txt not in by_name:
            by_name[txt] = cim
    pill_hdr_h = 132
    sh_ch = Image.new("RGBA", (160 * 4 + 8, pill_hdr_h + 38 * 19 + 24), (24, 26, 32, 255))
    dr_ch = ImageDraw.Draw(sh_ch)
    dr_ch.text(
        (4, 4),
        "Character Select Pill Centering Sim @ 2x (cx=28.0, fixed baseline y=10; red=center, green=baseline)",
        fill=(255, 220, 120),
    )
    # Build exact 86x14 rounded pill (1px gray border at x=0/85, y=0/13; sprite at offset (15, 0))
    for i, nm in enumerate(pill_names):
        px0 = (i % 3) * 208 + 12
        py0 = 24 + (i // 3) * 34
        sim = Image.new("RGBA", (86, 14), (32, 32, 32, 255))
        s_dr = ImageDraw.Draw(sim)
        s_dr.rounded_rectangle([0, 0, 85, 13], radius=5, fill=(32, 32, 32, 255), outline=(120, 120, 120, 255))
        sim.alpha_composite(by_name[nm].crop((0, 0, 64, 14)), (15, 0))
        dr_ch.line([(px0 + 86, py0 - 2), (px0 + 86, py0 - 1)], fill=(255, 100, 100))
        dr_ch.line([(px0 + 86, py0 + 28), (px0 + 86, py0 + 29)], fill=(255, 100, 100))
        # Horizontal baseline guide (sprite y=10 -> 2x y=20..21) outside left/right pill edges
        dr_ch.line([(px0 - 4, py0 + 21), (px0 - 1, py0 + 21)], fill=(90, 220, 120))
        dr_ch.line([(px0 + 173, py0 + 21), (px0 + 176, py0 + 21)], fill=(90, 220, 120))
        sh_ch.alpha_composite(sim.resize((172, 28), Image.Resampling.NEAREST), (px0, py0))

    y_list = pill_hdr_h
    dr_ch.text((4, y_list), "74 Character & Coach Name Sprites (64x16 @ 2x zoom, fixed baseline + cx=28.0)", fill=(255, 220, 120))
    for i, (txt, cim) in enumerate(char_imgs):
        x, y = (i // 19) * 160 + 4, y_list + 16 + (i % 19) * 38
        dr_ch.text((x, y + 10), f"{i:02d}", fill=(180, 200, 220))
        dr_ch.rectangle([x + 19, y - 1, x + 148, y + 32], fill=(22, 24, 28, 255), outline=(65, 72, 86))
        sh_ch.alpha_composite(cim.resize((128, 32), Image.Resampling.NEAREST), (x + 20, y))
    sh_ch.save(os.path.join(WORK, "gfx_en_char_names_preview.png"))

    # GalleryTop2005MAP.bin shares the exact same 74 char-name block at 0x26840
    with open(os.path.join(WORK, "fs", "data", "menu", "GalleryTop2005MAP.bin"), "rb") as f:
        gal_orig = f.read()
    gal_b = bytearray(gal_orig)
    assert len(gal_b) == 268352
    _translate_74_char_names(gal_b, 0x26840)
    with open(os.path.join(packed_menu, "GalleryTop2005MAP.bin"), "wb") as f:
        f.write(gal_b)
    print(f"  GalleryTop2005MAP.bin saved ({len(gal_b)}B, 74 char names)")
    return into_imgs, all_imgs


TEAM_NAME_GROUPS = [
    (0x0000, ["Seigaku A", "Seigaku B", "Seigaku C", "Fudomine", "St. Rudolph", "Yamabuki A", "Yamabuki B", "Hyotei A", "Hyotei B", "Rokkaku A", "Rokkaku B", "Rikkai A", "Rikkai B"]),
    (0x3420, ["Rising Rookies", "Jr. Select Team", "Jimi's", "TeniPuri Ladies", "Art of Tennis", "Cannonball Team", "Armored Scout", "Medium Tank"]),
    (0x5440, ["Heavy Tank 2", "Heavy Tank 1", "Gauge Hunters", "Tennis Ryozanpaku", "Speed Stars", "Captains Union", "2005 Dream Team", "2005 Adult Team"]),
    (0x7460, ["Flying Kids", "The Game Nothing", "Team Glasses", "2005 Bad Boys", "Club Lefty", "Ochibi-chan's", "Hat Club"]),
    (0x9080, ["Original Team", "Random Team", "Edit Team 1", "Edit Team 2", "Edit Team 3", "Edit Team 4", "Edit Team 5", "Edit Team 6", "Edit Team 7", "Edit Team 8", "Edit Team 9", "Edit Team 10"]),
]


def _translate_48_team_names(buf, base_pal_off, capture=False):
    pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0), (0x200, 32, 16, 64, 0), (0x300, 32, 16, 96, 0)]
    captured = []
    for rel_po, names in TEAM_NAME_GROUPS:
        po = base_pal_off + rel_po
        pal_u16 = struct.unpack_from("<16H", buf, po)
        assert pal_u16[0] == 0x7FE0 and 0x7FFF in pal_u16, (
            f"Unexpected team-name palette @ 0x{po:05X}: {pal_u16[:8]}"
        )
        for k, txt in enumerate(names):
            bo = po + 0x20 + k * 0x400
            im, pal_rgb = _decode_oam_pieces(buf, po, bo, pieces, 128, 16)
            ImageDraw.Draw(im).rectangle([0, 0, 127, 15], fill=(0, 0, 0, 0))
            _, x1, _ = _draw_outlined_fit(
                im, 2, 2, txt, (255, 255, 255, 255), (0, 0, 0, 255),
                max_x=127, font_sizes=(9, 8), bold=True,
            )
            assert x1 <= 128, f"Team sprite 0x{bo:05X} overflow: {txt!r} ends at {x1}"
            _encode_oam_pieces(im, pal_rgb, bo, buf, pieces)
            if capture:
                captured.append((txt, im))
    return captured


def _patch_nameentry_buffer(buf, capture=False):
    # 1. 3 Teal Tutorial Cards + 1 Red Warning Card
    ne_card_specs = [
        (0x1B220, "NAME ENTRY",   ["Register your player name.", "Enter up to 6 characters", "using the Touch Screen."], False),
        (0x1F8E0, "TEAM EDIT",    ["Create your own custom", "original teams here.", "Select a team to edit."], False),
        (0x21D00, "TEAM EDIT",    ["Create your own custom", "original teams here.", "Choose what to edit."], False),
        (0x24120, "DISBAND TEAM", ["Disband the selected", "custom team.", "Are you sure?"], True),
    ]
    ne_cards = []
    for off, hdr, lines, is_red in ne_card_specs:
        im, pal_rgb = _decode_4bpp_linear(buf, off, off + 0x20, 32, 9, transparent_zero=True)
        dark = _dark_ink(pal_rgb)
        dr = ImageDraw.Draw(im)
        hdr_bg = _bright_bg([im.getpixel((84, 10)), im.getpixel((196, 10))])
        dr.rectangle([76, 6, 203, 16], fill=hdr_bg)
        draw_bitmap_text(im, 0, 6, hdr, dark, center_x=140, font_size=10 if len(hdr) <= 10 else 9, bold=True)
        body_bg = _bright_bg([im.getpixel((218, 28)), im.getpixel((218, 58)), im.getpixel((38, 58))])
        dr.rectangle([34, 24, 222, 62], fill=body_bg)
        for li, line in enumerate(lines):
            draw_bitmap_text(im, 0, 26 + li * 11, line, dark, center_x=128, font_size=9, bold=False)
        buf[off + 0x20 : off + 0x2420] = _encode_4bpp_linear(im, pal_rgb, transparent_zero=True)
        if capture:
            ne_cards.append((f"NE 0x{off:05X}", im))

    # 2. 4 Team Edit Step-2 Menu Sprites (0x431C0 pal, 0x431E0..0x439E0, 64x16)
    s_pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    ne_sprites = []
    for bo, txt in [(0x431E0, "EDIT TEAM"), (0x433E0, "RENAME"), (0x435E0, "DISBAND")]:
        im, pal_rgb = _decode_oam_pieces(buf, 0x431C0, bo, s_pieces, 64, 16)
        ImageDraw.Draw(im).rectangle([0, 0, 63, 15], fill=(0, 0, 0, 0))
        _, x1, _ = _draw_outlined_fit(
            im, 0, 3, txt, (255, 255, 255, 255), (0, 0, 0, 255),
            max_x=62, font_sizes=(9, 8, 7), center_x=32, bold=True,
        )
        assert x1 <= 64, f"NE sprite 0x{bo:05X} overflow: {txt!r} ends at {x1}"
        _encode_oam_pieces(im, pal_rgb, bo, buf, s_pieces)
        if capture:
            ne_sprites.append((txt, im))
    # 0x437E0: separate left (はい -> YES) and right (いいえ -> NO) 32x16 OAM sprites
    im_yn, pal_yn = _decode_oam_pieces(buf, 0x431C0, 0x437E0, s_pieces, 64, 16)
    ImageDraw.Draw(im_yn).rectangle([0, 0, 63, 15], fill=(0, 0, 0, 0))
    draw_outlined_text(im_yn, 0, 3, "YES", (255, 255, 255, 255), (0, 0, 0, 255), center_x=16, font_size=9, bold=True)
    draw_outlined_text(im_yn, 0, 3, "NO", (255, 255, 255, 255), (0, 0, 0, 255), center_x=48, font_size=9, bold=True)
    _encode_oam_pieces(im_yn, pal_yn, 0x437E0, buf, s_pieces)
    if capture:
        ne_sprites.append(("YES / NO", im_yn))

    # 3. 2 64x64 Touch Buttons (0x4FAC0 pal, 0x4FAE0 orange & 0x502E0 blue)
    ne_btns = []
    for idx, bo in enumerate([0x4FAE0, 0x502E0]):
        im, pal_rgb = _decode_oam_pieces(buf, 0x4FAC0, bo, [(0, 64, 64, 0, 0)], 64, 64)
        fill = im.getpixel((16, 22))
        ImageDraw.Draw(im).rectangle([15, 23, 52, 31], fill=fill)
        _draw_text_centered_box(im, 33.5, 27.0, "SET", (255, 255, 255, 255), font_size=9, bold=True)
        _encode_oam_pieces(im, pal_rgb, bo, buf, [(0, 64, 64, 0, 0)])
        if capture:
            ne_btns.append((f"NE_BTN{idx}", im))

    # 4. 48 Team Name Sprites
    team_imgs = _translate_48_team_names(buf, 0x50AE0, capture=capture)
    return ne_cards, ne_sprites, ne_btns, team_imgs


def _translate_team_and_sibling_maps(packed_menu, into_imgs, all_imgs):
    # LzNameEntry2005MAP.bin (decompress, patch, recompress)
    with open(os.path.join(WORK, "fs", "data", "menu", "LzNameEntry2005MAP.bin"), "rb") as f:
        lz_ne_orig = f.read()
    ne_lz_buf = bytearray(lz10_decompress(lz_ne_orig))
    ne_cards, ne_sprites, ne_btns, team_imgs = _patch_nameentry_buffer(ne_lz_buf, capture=True)
    assert len(ne_lz_buf) == 388000
    lz_ne_out = lz10_compress(bytes(ne_lz_buf))
    assert lz10_decompress(lz_ne_out) == bytes(ne_lz_buf)
    with open(os.path.join(packed_menu, "LzNameEntry2005MAP.bin"), "wb") as f:
        f.write(lz_ne_out)

    # NameEntry2005MAP.bin (uncompressed)
    with open(os.path.join(WORK, "fs", "data", "menu", "NameEntry2005MAP.bin"), "rb") as f:
        ne_raw_buf = bytearray(f.read())
    _patch_nameentry_buffer(ne_raw_buf, capture=False)
    assert len(ne_raw_buf) == 388000
    with open(os.path.join(packed_menu, "NameEntry2005MAP.bin"), "wb") as f:
        f.write(ne_raw_buf)
    print(f"  NameEntry2005MAP.bin (388000B) + LzNameEntry2005MAP.bin ({len(lz_ne_out)}B)")

    # Sibling MAP files containing the 48 team-name sprite block (plus 74 char names & Vs/Score extras)
    with open(os.path.join(WORK, "fs", "data", "menu", "Mode2005MAP.bin"), "rb") as f:
        mode_orig_45 = f.read()[0x18BC0:0x24140]
    with open(os.path.join(packed_menu, "Mode2005MAP.bin"), "rb") as f:
        mode_en_45 = f.read()[0x18BC0:0x24140]
    assert len(mode_orig_45) == len(mode_en_45) == 0xB580

    siblings = [
        ("GroupSelect2005MAP.bin", "LzGroupSelect2005MAP.bin", 0x2C320, None,    230336),
        ("Score2005MAP.bin",       "LzScore2005MAP.bin",       0x63500, None,    456096),
        ("Vs2005MAP.bin",          "LzVs2005MAP.bin",          0x783C0, 0x6BF60, 541792),
    ]
    score_preview_data = None
    vs_ticker_img = None
    for raw_fn, lz_fn, base_po, char_po, exp_sz in siblings:
        with open(os.path.join(WORK, "fs", "data", "menu", raw_fn), "rb") as f:
            raw_buf = bytearray(f.read())
        assert len(raw_buf) == exp_sz, f"{raw_fn} size mismatch: {len(raw_buf)}"
        _translate_48_team_names(raw_buf, base_po)
        if char_po is not None:
            _translate_74_char_names(raw_buf, char_po, align="left")
        if raw_fn == "Score2005MAP.bin":
            score_preview_data = _translate_score_extras(raw_buf, mode_orig_45, mode_en_45, capture=True)
        elif raw_fn == "Vs2005MAP.bin":
            vs_ticker_img = _translate_vs_extras(raw_buf, mode_orig_45, mode_en_45, capture=True)
        with open(os.path.join(packed_menu, raw_fn), "wb") as f:
            f.write(raw_buf)
        if lz_fn is not None:
            with open(os.path.join(WORK, "fs", "data", "menu", lz_fn), "rb") as f:
                lz_buf = bytearray(lz10_decompress(f.read()))
            assert len(lz_buf) == exp_sz, f"{lz_fn} decomp size mismatch: {len(lz_buf)}"
            _translate_48_team_names(lz_buf, base_po)
            if char_po is not None:
                _translate_74_char_names(lz_buf, char_po, align="left")
            if raw_fn == "Score2005MAP.bin":
                _translate_score_extras(lz_buf, mode_orig_45, mode_en_45, capture=False)
            elif raw_fn == "Vs2005MAP.bin":
                _translate_vs_extras(lz_buf, mode_orig_45, mode_en_45, capture=False)
            lz_out = lz10_compress(bytes(lz_buf))
            assert lz10_decompress(lz_out) == bytes(lz_buf)
            with open(os.path.join(packed_menu, lz_fn), "wb") as f:
                f.write(lz_out)
            print(f"  {raw_fn} ({exp_sz}B) + {lz_fn} ({len(lz_out)}B)")
        else:
            print(f"  {raw_fn} ({exp_sz}B)")

    # Translate LzContinue2005MAP.bin (RULE PREVIEW panel, 8 mode strings, 8 shared rule labels, 2 dojos, WAIT card, buttons)
    _translate_continue_map(packed_menu)

    # Save dedicated 2x preview sheets for VS ticker and Score extras
    if vs_ticker_img is not None:
        sh_vs = Image.new("RGBA", (520, 60), (20, 24, 34, 255))
        dr_vs = ImageDraw.Draw(sh_vs)
        dr_vs.text((4, 3), "VS Bottom Ticker Bar (256x16 @ 2x zoom: [!] + 15 pieces)", fill=(255, 220, 120))
        sh_vs.alpha_composite(vs_ticker_img.resize((512, 32), Image.Resampling.NEAREST), (4, 20))
        sh_vs.save(os.path.join(WORK, "gfx_en_vs_ticker_preview.png"))

    if score_preview_data is not None:
        s_cards, s_labels = score_preview_data
        sh_sc = Image.new("RGBA", (1048, 480), (20, 24, 34, 255))
        dr_sc = ImageDraw.Draw(sh_sc)
        for i, (lbl, cim) in enumerate(s_cards):
            x = (i % 2) * 520 + 4
            y = (i // 2) * 164 + 18
            dr_sc.text((x, y - 13), f"{lbl} (@ 2x)", fill=(180, 230, 210))
            sh_sc.alpha_composite(cim.resize((cim.width * 2, cim.height * 2), Image.Resampling.NEAREST), (x, y))
        yl = 342
        dr_sc.text((4, yl), "11 Score Action/Match Labels (64x16 @ 2x zoom)", fill=(255, 220, 120))
        for i, (lbl, lim) in enumerate(s_labels):
            x = (i % 6) * 172 + 4
            y = yl + 16 + (i // 6) * 52
            dr_sc.text((x, y), lbl, fill=(180, 200, 220))
            sh_sc.alpha_composite(lim.resize((128, 32), Image.Resampling.NEAREST), (x, y + 12))
        sh_sc.save(os.path.join(WORK, "gfx_en_score_preview.png"))

    # Team/NameEntry/Intrude preview sheet
    sh = Image.new("RGBA", (548, 630), (20, 24, 34, 255))
    dr = ImageDraw.Draw(sh)
    for i, (lbl, cim) in enumerate(ne_cards):
        x, y = (i % 2) * 268 + 4, (i // 2) * 88 + 14
        dr.text((x, y - 12), lbl, fill=(180, 230, 210))
        sh.alpha_composite(cim, (x, y))
    dr.text((4, 184), "NE Step-2 Sprites", fill=(255, 220, 120))
    for i, (lbl, sim) in enumerate(ne_sprites):
        sh.alpha_composite(sim, (4 + i * 70, 198))
    dr.text((4, 224), "NE Buttons + MenuINTO + ALL Intrude", fill=(255, 220, 120))
    row_btns = ne_btns + into_imgs + all_imgs
    for i, (lbl, bim) in enumerate(row_btns):
        dr.text((4 + i * 67, 238), lbl, fill=(200, 220, 255))
        sh.alpha_composite(bim, (4 + i * 67, 248))
    dr.text((4, 316), "48 Shared Team Name Sprites", fill=(255, 220, 120))
    for i, (txt, tim) in enumerate(team_imgs):
        x, y = (i // 16) * 180 + 4, 330 + (i % 16) * 18
        dr.text((x, y + 2), f"{i:02d}", fill=(180, 200, 220))
        sh.alpha_composite(tim, (x + 20, y))
    sh.save(os.path.join(WORK, "gfx_en_team_preview.png"))


def _read_oam_idx_grid(buf, base_off, pieces, w, h):
    grid = [[0] * w for _ in range(h)]
    for rel_off, pw, ph, dx, dy in pieces:
        tw, th = pw // 8, ph // 8
        for ti in range(tw * th):
            toff = base_off + rel_off + ti * 32
            tx, ty = dx + (ti % tw) * 8, dy + (ti // tw) * 8
            for r in range(8):
                for c in range(4):
                    b = buf[toff + r * 4 + c]
                    grid[ty + r][tx + c * 2] = b & 0xF
                    grid[ty + r][tx + c * 2 + 1] = (b >> 4) & 0xF
    return grid


def _write_oam_idx_grid(buf, base_off, pieces, grid):
    for rel_off, pw, ph, dx, dy in pieces:
        tw, th = pw // 8, ph // 8
        for ti in range(tw * th):
            toff = base_off + rel_off + ti * 32
            tx, ty = dx + (ti % tw) * 8, dy + (ti // tw) * 8
            for r in range(8):
                for c in range(4):
                    c0 = grid[ty + r][tx + c * 2] & 0xF
                    c1 = grid[ty + r][tx + c * 2 + 1] & 0xF
                    buf[toff + r * 4 + c] = c0 | (c1 << 4)


def _grid_to_rgba(grid, pal_rgb, transparent_zero=True):
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            ci = grid[y][x]
            if ci > 0 or not transparent_zero:
                px[x, y] = pal_rgb[ci] + (255,)
    return im


def _draw_indexed_outlined_lines(grid, rect, fill_idx, text_idx, outline_idx, lines, font_sizes=(8, 7), center_x=None, center_y=None, bold=True):
    """Erase rect strictly to fill_idx and stamp 1px-outlined text strictly using exact palette indices."""
    x0, y0, x1, y1 = rect
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            grid[y][x] = fill_idx

    w, h = len(grid[0]), len(grid)
    cx = (x0 + x1) / 2.0 if center_x is None else center_x
    cy = (y0 + y1) / 2.0 if center_y is None else center_y
    max_w = (x1 - x0 + 1) - 2
    max_h = (y1 - y0 + 1) - 2

    chosen_fs = font_sizes[-1]
    line_masks = []
    line_by0s = []
    for fs in font_sizes:
        font = _get_font(fs, bold=bold)
        masks = []
        by0s = []
        ok = True
        for txt in lines:
            tmp = Image.new("L", (256, 32), 0)
            dr = ImageDraw.Draw(tmp)
            if fs <= 11:
                dr.fontmode = "1"
            dr.text((4, 4), txt, font=font, fill=255)
            bb = tmp.getbbox()
            assert bb is not None, f"Empty rendered glyph mask for {txt!r}"
            crop = tmp.crop(bb)
            if crop.width > max_w:
                ok = False
            masks.append(crop)
            by0s.append(bb[1])
        gap = 1
        total_h = sum(m.height for m in masks) + gap * (len(masks) - 1)
        if ok and total_h <= max_h:
            chosen_fs = fs
            line_masks = masks
            line_by0s = by0s
            break
        if fs == font_sizes[-1]:
            chosen_fs = fs
            line_masks = masks
            line_by0s = by0s

    gap = 1
    total_h = sum(m.height for m in line_masks) + gap * (len(line_masks) - 1)
    assert total_h <= max_h + 1, f"Indexed lines {lines!r} height {total_h} exceeds {max_h}"
    if len(line_masks) == 1:
        # Lock single-line vertical placement to font cap-height ('H') rather than word bbox
        h_font = _get_font(chosen_fs, bold=bold)
        h_tmp = Image.new("L", (64, 32), 0)
        h_dr = ImageDraw.Draw(h_tmp)
        if chosen_fs <= 11:
            h_dr.fontmode = "1"
        h_dr.text((4, 4), "H", font=h_font, fill=255)
        h_bb = h_tmp.getbbox()
        cap_mid_in_tmp = (h_bb[1] + h_bb[3] - 1) / 2.0
        y_cur = int(cy - (cap_mid_in_tmp - line_by0s[0]) + 0.5)
        y_cur = max(y0 + 1, min(y1 - line_masks[0].height, y_cur))
    else:
        y_cur = round(cy - total_h / 2.0)

    fg_pts = []
    for m in line_masks:
        mw, mh = m.size
        assert mw <= max_w, f"Indexed line {lines!r} width {mw} > {max_w} @ fs={chosen_fs}"
        lx = round(cx - mw / 2.0)
        mpx = m.load()
        for my in range(mh):
            for mx in range(mw):
                if mpx[mx, my] >= 128:
                    fg_pts.append((lx + mx, y_cur + my))
        y_cur += mh + gap

    # Stamp 8-neighbor outline first, then text fill on top so multi-line strokes merge cleanly
    for px_x, px_y in fg_pts:
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = px_x + dx, px_y + dy
                if x0 <= nx <= x1 and y0 <= ny <= y1:
                    grid[ny][nx] = outline_idx
    for px_x, px_y in fg_pts:
        assert x0 <= px_x <= x1 and y0 <= px_y <= y1, f"Text pixel ({px_x},{px_y}) out of {rect}"
        grid[px_y][px_x] = text_idx


def _translate_vs_extras(buf, mode_orig_45, mode_en_45, capture=False):
    # 1. Bottom black ticker bar: pal 0x5B080, piece 0 = yellow [!], pieces 1..15 = 240x16 text
    pal_rgb = _pal_from_buf(buf, 0x5B080, 16)
    gray_idxs = [1, 2, 3, 4, 5, 7, 8, 9, 11, 12, 13, 14, 15]
    gray_lums = [(i, (pal_rgb[i][0] + pal_rgb[i][1] + pal_rgb[i][2]) // 3) for i in gray_idxs]

    text = "Player 1, please select one."
    font = _get_font(12, bold=True)
    tmp = Image.new("L", (320, 24), 0)
    ImageDraw.Draw(tmp).text((4, 4), text, font=font, fill=255)
    bb = tmp.getbbox()
    assert bb is not None
    crop = tmp.crop(bb)
    if crop.height > 12:
        crop = crop.resize((crop.width, 12), Image.Resampling.LANCZOS)
    assert crop.width <= 228, f"VS ticker overflow: {crop.width}px > 228px"

    canvas = Image.new("L", (240, 16), 0)
    y_pos = round((16 - crop.height) / 2.0)
    canvas.paste(crop, (6, y_pos))
    cpx = canvas.load()

    # Map grayscale AA strictly onto grayscale indices (exclude yellow 6 and 10)
    bg_lum = gray_lums[0][1]
    fg_lum = gray_lums[-1][1]
    text_grid = [[1] * 240 for _ in range(16)]
    for y in range(16):
        for x in range(240):
            v = cpx[x, y]
            if v <= 16:
                text_grid[y][x] = 1
            elif v >= 240:
                text_grid[y][x] = 15
            else:
                target = bg_lum + (fg_lum - bg_lum) * (v / 255.0)
                text_grid[y][x] = min(gray_lums, key=lambda il: abs(il[1] - target))[0]

    pieces_15 = [(k * 0x80, 16, 16, k * 16, 0) for k in range(15)]
    _write_oam_idx_grid(buf, 0x5B120, pieces_15, text_grid)

    # 2. Copy translated 45 Mode & Tournament list sprites at 0x609E0
    assert bytes(buf[0x609E0 : 0x609E0 + 0xB580]) == mode_orig_45, (
        "Vs2005MAP 0x609E0 does not match original Mode2005MAP 0x18BC0!"
    )
    buf[0x609E0 : 0x609E0 + 0xB580] = mode_en_45

    if capture:
        full_pieces = [(k * 0x80, 16, 16, k * 16, 0) for k in range(16)]
        full_grid = _read_oam_idx_grid(buf, 0x5B0A0, full_pieces, 256, 16)
        return _grid_to_rgba(full_grid, pal_rgb, transparent_zero=False)
    return None


def _translate_score_extras(buf, mode_orig_45, mode_en_45, capture=False):
    cards = []
    # 1. Balance card (収支) @ 0x30080 pal, 0x300A0 tiles (256x72 linear 4bpp)
    im_bal, pal_bal = _decode_4bpp_linear(buf, 0x30080, 0x300A0, 32, 9, transparent_zero=True)
    dark_bal = pal_bal[1] + (255,)
    fill_bal = pal_bal[15] + (255,)
    dr = ImageDraw.Draw(im_bal)
    dr.rectangle([56, 6, 200, 17], fill=fill_bal)
    _draw_text_centered_box(im_bal, 128.0, 11.5, "Balance", dark_bal, font_size=10, bold=True)
    dr.rectangle([53, 21, 122, 33], fill=fill_bal)
    draw_bitmap_text(im_bal, 54, 24, "Points Earned", dark_bal, font_size=9, bold=False)
    assert 54 + _measure_text("Points Earned", 9, bold=False) <= 122, "Score Balance row 1 overflow"
    dr.rectangle([53, 35, 122, 46], fill=fill_bal)
    draw_bitmap_text(im_bal, 54, 37, "Points Spent", dark_bal, font_size=9, bold=False)
    assert 54 + _measure_text("Points Spent", 9, bold=False) <= 122, "Score Balance row 2 overflow"
    dr.rectangle([53, 52, 125, 64], fill=fill_bal)
    draw_bitmap_text(im_bal, 54, 54, "Total Points", dark_bal, font_size=9, bold=False)
    assert 54 + _measure_text("Total Points", 9, bold=False) <= 125, "Score Balance row 3 overflow"
    buf[0x300A0 : 0x300A0 + 0x2400] = _encode_4bpp_linear(im_bal, pal_bal, transparent_zero=True)
    if capture:
        cards.append(("Balance 0x30080", im_bal))

    # 2. Save Screen card ([!] セーブ画面) @ 0x4FD80 pal, 0x4FDA0 tiles (256x72)
    im_sv, pal_sv = _decode_4bpp_linear(buf, 0x4FD80, 0x4FDA0, 32, 9, transparent_zero=True)
    dark_sv = pal_sv[1] + (255,)
    fill_sv = pal_sv[12] + (255,)
    dr_sv = ImageDraw.Draw(im_sv)
    # Preserve yellow [!] triangle at x=56..69
    dr_sv.rectangle([76, 5, 206, 15], fill=fill_sv)
    _draw_text_centered_box(im_sv, 141.0, 10.0, "Save Screen", dark_sv, font_size=10, bold=True)
    dr_sv.rectangle([30, 23, 223, 64], fill=fill_sv)
    for li, line in enumerate(["Save your match record here.", "Overwriting will erase", "your previous save data."]):
        draw_bitmap_text(im_sv, 0, 26 + li * 12, line, dark_sv, center_x=127, font_size=9, bold=False)
    buf[0x4FDA0 : 0x4FDA0 + 0x2400] = _encode_4bpp_linear(im_sv, pal_sv, transparent_zero=True)
    if capture:
        cards.append(("Save Screen 0x4FD80", im_sv))

    # 3. Save Complete (0x521A0, 256x64) & Save Failed (0x541C0, 256x64) — keep SAVE O.K./ERROR intact
    for lbl, off, text in [
        ("Save Complete 0x521A0", 0x521A0, "Save Complete"),
        ("Save Failed 0x541C0",   0x541C0, "Save Failed"),
    ]:
        im_r, pal_r = _decode_4bpp_linear(buf, off, off + 0x20, 32, 8, transparent_zero=True)
        dark_r = _dark_ink(pal_r)
        fill_r = pal_r[11] + (255,)
        ImageDraw.Draw(im_r).rectangle([56, 18, 209, 36], fill=fill_r)
        _draw_text_centered_box(im_r, 132.5, 27.0, text, dark_r, font_size=11, bold=True)
        buf[off + 0x20 : off + 0x2020] = _encode_4bpp_linear(im_r, pal_r, transparent_zero=True)
        if capture:
            cards.append((lbl, im_r))

    # 4. 11 Paired 64x16 Score Action/Match Labels (0x561E0 pal, 0x56200..0x577FF)
    pieces_64 = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    label_specs = [
        (0x56200, "Overwrite", 9,    True),
        (0x56400, "Continue",  12,   True),
        (0x56600, "Match 1",   None, True),
        (0x56800, "Match 2",   None, True),
        (0x56A00, "Match 3",   None, True),
        (0x56C00, "Match 4",   None, True),
        (0x56E00, "New Game",  9,    True),
        (0x57000, "Continue",  12,   True),
        (0x57200, "Forfeit",   9,    True),
        (0x57400, "Continue",  12,   True),
        (0x57600, "Wins",      None, False),
    ]
    pal_56 = _pal_from_buf(buf, 0x561E0, 16)
    labels_out = []
    for bo, text, fill_idx, is_centered in label_specs:
        if fill_idx is not None:
            grid = _read_oam_idx_grid(buf, bo, pieces_64, 64, 16)
            _draw_indexed_outlined_lines(
                grid, (3, 3, 60, 12), fill_idx, 7, 1, [text], font_sizes=(8, 7),
                center_x=31.5, center_y=7.5,
            )
            _write_oam_idx_grid(buf, bo, pieces_64, grid)
            im_l = _grid_to_rgba(grid, pal_56, transparent_zero=True)
        else:
            im_l = Image.new("RGBA", (64, 16), (0, 0, 0, 0))
            if is_centered:
                _draw_outlined_centered_box(
                    im_l, 32.0, 7.5, text, (255, 255, 255, 255), (32, 32, 32, 255),
                    font_size=9, bold=True,
                )
            else:
                draw_outlined_text(
                    im_l, 3, 3, text, (255, 255, 255, 255), (32, 32, 32, 255),
                    font_size=9, bold=True,
                )
            _encode_oam_pieces(im_l, pal_56, bo, buf, pieces_64)
        if capture:
            labels_out.append((f"0x{bo:05X}", im_l))

    # 5. Copy translated 45 Mode & Tournament list sprites at 0x57F80
    assert bytes(buf[0x57F80 : 0x57F80 + 0xB580]) == mode_orig_45, (
        "Score2005MAP 0x57F80 does not match original Mode2005MAP 0x18BC0!"
    )
    buf[0x57F80 : 0x57F80 + 0xB580] = mode_en_45

    return (cards, labels_out) if capture else None


def patch_rule_oam_labels_and_dojos(buf, label_pal_off, label_base_off, court_pal_off, dojo_base_off, capture=False):
    """Patch the 8 shared Rule left-column teal/red OAM labels and 2 dojo court pills in palette-index space."""
    # Verify expected shared palettes match
    assert struct.unpack_from("<H", buf, label_pal_off)[0] == 0x7C1F
    assert struct.unpack_from("<H", buf, label_pal_off + 0x20)[0] == 0x7C1F
    assert struct.unpack_from("<H", buf, court_pal_off)[0] == 0x7C1F

    pieces_64 = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    pieces_96 = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0), (0x200, 32, 16, 64, 0)]
    pieces_64x32 = [(0x000, 64, 32, 0, 0)]
    # Clear x >= 9 to preserve the red-palette selection dot at x=2..7
    label_specs = [
        ("games",     0x0000, pieces_64,    64, 16, (9, 1, 53, 14),  ["Games"],             (8, 7), 31.0, 7.5, True),
        ("sets",      0x0200, pieces_64,    64, 16, (9, 1, 53, 14),  ["Sets"],              (8, 7), 31.0, 7.5, True),
        ("cgauge",    0x0400, pieces_64,    64, 16, (9, 1, 53, 14),  ["C-Gauge"],           (8, 7), 31.0, 7.5, True),
        ("cutin",     0x0600, pieces_64,    64, 16, (9, 0, 53, 15),  ["Special", "Cut-In"], (7, 6), 32.5, 7.5, True),
        ("rackets",   0x0800, pieces_64,    64, 16, (9, 1, 53, 14),  ["Rackets"],           (8, 7), 31.0, 7.5, True),
        ("court",     0x0A00, pieces_64x32, 64, 32, (9, 2, 53, 28),  ["Court", "Type"],     (8, 7), 31.0, 15.0, True),
        ("confirm",   0x0E00, pieces_96,    96, 16, (11, 2, 87, 13), ["Confirm"],           (9, 8), 46.5, 7.5, True),
        ("surrender", 0x1100, pieces_64,    64, 16, (9, 1, 53, 14),  ["Surrender"],         (8, 7), 31.5, 7.5, False),
    ]
    pr_teal = _pal_from_buf(buf, label_pal_off, 16)
    pr_red = _pal_from_buf(buf, label_pal_off + 0x20, 16)
    rule_imgs = []
    for name, rel, pieces, w, h, rect, lines, fss, cx, cy, is_bold in label_specs:
        grid = _read_oam_idx_grid(buf, label_base_off + rel, pieces, w, h)
        _draw_indexed_outlined_lines(grid, rect, 3, 7, 2, lines, font_sizes=fss, center_x=cx, center_y=cy, bold=is_bold)
        _write_oam_idx_grid(buf, label_base_off + rel, pieces, grid)
        if capture:
            rule_imgs.append((name, _grid_to_rgba(grid, pr_teal), _grid_to_rgba(grid, pr_red)))

    # 2 Dojo court pills: 48x16 = 16x16 + 32x8 (top) + 32x8 (bottom)
    dojo_pieces = [(0x000, 16, 16, 0, 0), (0x080, 32, 8, 16, 0), (0x100, 32, 8, 16, 8)]
    pr_court = _pal_from_buf(buf, court_pal_off, 16)
    dojo_imgs = []
    for idx, (rel, txt) in enumerate([(0x000, "SANADA"), (0x180, "HIYOSHI")]):
        grid = _read_oam_idx_grid(buf, dojo_base_off + rel, dojo_pieces, 48, 16)
        # Preserve pill border; fill interior (x=3..44, y=3..12) with idx 6, text idx 7, NO extra outline needed
        for y in range(3, 13):
            for x in range(3, 45):
                grid[y][x] = 6
        # DejaVu Sans Regular fs=9 gives crisp unambiguous Y/A glyphs within 40x8 interior
        font = _get_font(9, bold=False)
        tmp = Image.new("L", (128, 24), 0)
        dr = ImageDraw.Draw(tmp)
        dr.fontmode = "1"
        dr.text((4, 4), txt, font=font, fill=255)
        crop = tmp.crop(tmp.getbbox())
        assert crop.width <= 40 and crop.height <= 8, f"Dojo pill {txt!r} size {crop.size} overflow"
        lx = round(23.5 - crop.width / 2.0)
        ly = round(7.5 - crop.height / 2.0)
        cpx = crop.load()
        for my in range(crop.height):
            for mx in range(crop.width):
                if cpx[mx, my] >= 128:
                    grid[ly + my][lx + mx] = 7
        _write_oam_idx_grid(buf, dojo_base_off + rel, dojo_pieces, grid)
        if capture:
            dojo_imgs.append((txt, _grid_to_rgba(grid, pr_court)))

    return (rule_imgs, dojo_imgs) if capture else None


def _translate_continue_map(packed_menu):
    with open(os.path.join(WORK, "fs", "data", "menu", "LzContinue2005MAP.bin"), "rb") as f:
        orig_lz = f.read()
    buf = bytearray(lz10_decompress(orig_lz))
    assert len(buf) == 71424, f"LzContinue2005MAP decomp size mismatch: {len(buf)}"

    # 1. Baked RULE PREVIEW top panel (0x0000 pal, 0x0020..0x5820 = 256x176 mirrored 4bpp linear)
    pal_panel = _pal_from_buf(buf, 0x0000, 16)
    pgrid = [[0] * 256 for _ in range(176)]
    for y in range(176):
        ro = 0x0020 + y * 128
        for x in range(0, 256, 2):
            b = buf[ro + x // 2]
            pgrid[y][255 - x] = b & 0xF
            pgrid[y][255 - (x + 1)] = (b >> 4) & 0xF

    pill_specs = [
        ((10, 10, 60, 25),   ["Game Mode"],         (8, 7), False),
        ((10, 35, 60, 48),   ["Games"],             (8, 7), True),
        ((10, 53, 60, 66),   ["Sets"],              (8, 7), True),
        ((10, 71, 60, 84),   ["Gauge Spd"],         (8, 7), False),
        ((10, 88, 60, 103),  ["Special", "Cut-In"], (7, 6), True),
        ((10, 107, 60, 120), ["Surrender"],         (8, 7), False),
        ((10, 125, 60, 138), ["Rackets"],           (8, 7), True),
        ((10, 143, 60, 156), ["Court Type"],        (8, 7), False),
    ]
    for rect, lines, fss, is_bold in pill_specs:
        _draw_indexed_outlined_lines(pgrid, rect, 13, 9, 2, lines, font_sizes=fss, bold=is_bold)

    for y in range(176):
        ro = 0x0020 + y * 128
        for x in range(0, 256, 2):
            c0 = pgrid[y][255 - x] & 0xF
            c1 = pgrid[y][255 - (x + 1)] & 0xF
            buf[ro + x // 2] = c0 | (c1 << 4)
    panel_preview = _grid_to_rgba(pgrid, pal_panel, transparent_zero=False)

    # 2. 8 Mode strings on Row 1 (0xD2A0 pal, 0xD2E0..0xF2DF, 4x 32x16 = 128x16, stride 0x400)
    mode_pieces = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0), (0x200, 32, 16, 64, 0), (0x300, 32, 16, 96, 0)]
    mode_specs = [
        (0xD2E0, "Official",   True),
        (0xD6E0, "Practice",   True),
        (0xDAE0, "Singles",    False),
        (0xDEE0, "Doubles",    False),
        (0xE2E0, "TR Singles", False),
        (0xE6E0, "SV Singles", False),
        (0xEAE0, "Mix Match",  False),
        (0xEEE0, "Wireless",   True),
    ]
    pal_d2 = _pal_from_buf(buf, 0xD2A0, 16)
    mode_imgs = []
    for bo, txt, is_narrow in mode_specs:
        im_m = Image.new("RGBA", (128, 16), (0, 0, 0, 0))
        if is_narrow:
            # Match baseline of fs=9 sprites drawn at y=2 (2 + (9 - 8 + 1) // 2 = 3)
            _draw_outlined_fit(
                im_m, 1, 3, txt, (255, 255, 255, 255), (32, 32, 32, 255),
                max_x=42, font_sizes=(8, 7), bold=True,
            )
            bb = im_m.getbbox()
            assert bb is not None and bb[2] <= 41, f"Cont narrow mode 0x{bo:05X} overflow: {txt!r} bbox={bb}"
        else:
            _, x1, _ = _draw_outlined_fit(
                im_m, 2, 2, txt, (255, 255, 255, 255), (32, 32, 32, 255),
                max_x=127, font_sizes=(9, 8), bold=True,
            )
            assert x1 <= 128, f"Cont mode 0x{bo:05X} overflow: {txt!r} ends at {x1}"
        # Map cleanly onto palette indices 0 (trans), 1 (outline), 6 (white)
        grid_m = [[0] * 128 for _ in range(16)]
        pxm = im_m.load()
        for y in range(16):
            for x in range(128):
                r, g, b, a = pxm[x, y]
                if a >= 64:
                    grid_m[y][x] = 6 if (r + g + b) > 380 else 1
        _write_oam_idx_grid(buf, bo, mode_pieces, grid_m)
        mode_imgs.append((txt, _grid_to_rgba(grid_m, pal_d2)))

    # 3. Shared 8 Rule left-column OAM labels & 2 Dojo court pills
    rule_imgs, dojo_imgs = patch_rule_oam_labels_and_dojos(buf, 0xBF60, 0xBFA0, 0x9D80, 0xBA60, capture=True)

    # 4. Red wireless WAIT card (0xF2E0 pal, 0xF300..0x116FF, 256x72; preserve white WAIT hand icon y>=18)
    im_wait, pal_wait = _decode_4bpp_linear(buf, 0xF2E0, 0xF300, 32, 9, transparent_zero=True)
    dr_w = ImageDraw.Draw(im_wait)
    dr_w.rectangle([20, 2, 235, 16], fill=pal_wait[1] + (255,))
    _draw_text_centered_box(im_wait, 128.0, 8.5, "Selecting... Please wait.", (255, 255, 255, 255), font_size=10, bold=True)
    buf[0xF300 : 0xF300 + 0x2400] = _encode_4bpp_linear(im_wait, pal_wait, transparent_zero=True)

    # 5. Continue menu button text overlays (0x7D40 pal, leave OK/YES/NO untouched)
    pal_7d = _pal_from_buf(buf, 0x7D40, 16)
    btn_pieces_64x16 = [(0x000, 32, 16, 0, 0), (0x100, 32, 16, 32, 0)]
    btn_pieces_64x32 = [(0x000, 32, 16, 0, 0), (0x200, 32, 16, 32, 0), (0x100, 32, 16, 0, 16), (0x300, 32, 16, 32, 16)]
    btn_imgs = []
    for bo, pieces, w, h, lines in [
        (0x8580, btn_pieces_64x16, 64, 16, ["Settings"]),
        (0x8780, btn_pieces_64x16, 64, 16, ["End Link"]),
        (0x8980, btn_pieces_64x32, 64, 32, ["Return to", "Title"]),
        (0x9180, btn_pieces_64x16, 64, 16, ["Retry"]),
        (0x9380, btn_pieces_64x16, 64, 16, ["Change"]),
    ]:
        grid_b = [[0] * w for _ in range(h)]
        # pal_7d: idx 12 is bright white (0x7FFF? Check: pal_7d[-1] is brightest white; pick brightest & darkest non-0)
        white_idx = max(range(1, 16), key=lambda i: sum(pal_7d[i]))
        dark_idx = min(range(1, 16), key=lambda i: sum(pal_7d[i]))
        _draw_indexed_outlined_lines(
            grid_b, (0, 0, w - 1, h - 1), 0, white_idx, dark_idx, lines, font_sizes=(9, 8, 7),
        )
        _write_oam_idx_grid(buf, bo, pieces, grid_b)
        btn_imgs.append((f"0x{bo:04X}", _grid_to_rgba(grid_b, pal_7d)))

    assert len(buf) == 71424
    lz_out = lz10_compress(bytes(buf))
    assert lz10_decompress(lz_out) == bytes(buf), "LzContinue2005MAP round-trip mismatch!"
    with open(os.path.join(packed_menu, "LzContinue2005MAP.bin"), "wb") as f:
        f.write(lz_out)
    print(f"  LzContinue2005MAP.bin saved ({len(lz_out)}B, decomp={len(buf)}B)")

    # Save 2x preview sheet for Continue/Rule
    sh = Image.new("RGBA", (1120, 760), (20, 24, 34, 255))
    dr = ImageDraw.Draw(sh)
    dr.text((4, 2), "RULE PREVIEW Top Panel (256x176 @ 2x zoom, upright view)", fill=(255, 220, 120))
    sh.alpha_composite(panel_preview.resize((512, 352), Image.Resampling.NEAREST), (4, 18))

    dr.text((532, 2), "Shared Rule OAM Labels @ 2x (Teal | Red pal)", fill=(255, 220, 120))
    yr = 18
    for name, it, ir in rule_imgs:
        sh.alpha_composite(it.resize((it.width * 2, it.height * 2), Image.Resampling.NEAREST), (532, yr))
        sh.alpha_composite(ir.resize((ir.width * 2, ir.height * 2), Image.Resampling.NEAREST), (736, yr))
        dr.text((940, yr + 8), name, fill=(180, 220, 255))
        yr += it.height * 2 + 6

    dr.text((532, yr + 4), "2 Dojo Court Pills @ 2x (Cont & Rule)", fill=(255, 220, 120))
    for i, (txt, dim) in enumerate(dojo_imgs):
        sh.alpha_composite(dim.resize((96, 32), Image.Resampling.NEAREST), (532 + i * 116, yr + 20))

    dr.text((4, 382), "8 Row-1 Mode Strings (128x16 @ 2x zoom)", fill=(255, 220, 120))
    for i, (txt, mim) in enumerate(mode_imgs):
        x = 4 + (i % 2) * 260
        y = 398 + (i // 2) * 38
        dr.rectangle([x, y, x + 255, y + 31], fill=(20, 24, 30, 255), outline=(65, 72, 86))
        sh.alpha_composite(mim.resize((256, 32), Image.Resampling.NEAREST), (x, y))

    dr.text((4, 560), "Red Wireless WAIT Card (256x72 @ 2x zoom)", fill=(255, 220, 120))
    sh.alpha_composite(im_wait.resize((512, 144), Image.Resampling.NEAREST), (4, 576))

    dr.text((532, 560), "Continue Button Overlays @ 2x", fill=(255, 220, 120))
    for i, (lbl, bim) in enumerate(btn_imgs):
        x = 532 + (i % 3) * 150
        y = 576 + (i // 3) * 80
        dr.text((x, y), lbl, fill=(180, 200, 220))
        dr.rectangle([x, y + 12, x + bim.width * 2, y + 12 + bim.height * 2], fill=(40, 46, 58, 255), outline=(70, 80, 96))
        sh.alpha_composite(bim.resize((bim.width * 2, bim.height * 2), Image.Resampling.NEAREST), (x, y + 12))
    sh.save(os.path.join(WORK, "gfx_en_continue_preview.png"))


def translate_team_tactics_solo_maps():
    os.makedirs(os.path.join(EN_DIR, "menus"), exist_ok=True)
    packed_menu = os.path.join(PACKED_DIR, "menu")
    os.makedirs(packed_menu, exist_ok=True)
    print("Translating Tactics Edit, Solo Play, Intrude, and Team Edit menu maps...")
    _translate_edit_map(os.path.join(EN_DIR, "menus"), packed_menu)
    _translate_mode_map(packed_menu)
    into_imgs, all_imgs = _translate_intrude_buttons(packed_menu)
    _translate_team_and_sibling_maps(packed_menu, into_imgs, all_imgs)
    print("Saved gfx_en_edit_preview.png, gfx_en_mode_preview.png, gfx_en_mode_cards_preview.png, gfx_en_team_preview.png!")


if __name__ == "__main__":
    translate_team_tactics_solo_maps()
