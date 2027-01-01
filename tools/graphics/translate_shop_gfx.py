"""Translate Shop & Underground Betting NARC graphics cleanly using bundled DejaVu Sans v2.37.

Handles:
  - data/shop/shop_common_obj.narc       (TPNN grp 1: blue YES / red NO OAM buttons)
  - data/shop/shop_under_common_obj.narc (TPNN grp 0: rule labels, grp 1: YES/NO, grp 2: NO./MATCH)
  - data/shop/shop_name_obj.narc         (TPNN 11 groups: 74 character/coach names)
  - data/shop/ut_bg02.narc               (Underground TUTORIAL top screen)
  - data/shop/ut_bg03.narc               (Underground TUTORIAL bottom screen)
  - data/shop/ut_bg04.narc               (Underground "Who will you bet on?" prompt)
"""
import os
import struct
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from narc_utils import pack_narc, parse_narc, rgb555_to_rgba
from translate_graphics import FONT_BOLD, FONT_REG, PACKED_DIR, WORK, nearest_pal_index
from translate_menus import CHAR_NAME_GROUPS

SHOP_FS = os.path.join(WORK, "fs", "data", "shop")
SHOP_OUT = os.path.join(PACKED_DIR, "shop")
_FCACHE = {}


def _font(size, bold=True):
    path = FONT_BOLD if bold else FONT_REG
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"Bundled font missing: {path}. Refusing to fall back to OS fonts."
        )
    key = (path, size)
    f = _FCACHE.get(key)
    if f is None:
        f = ImageFont.truetype(path, size)
        _FCACHE[key] = f
    return f


def _decode_4bpp_grid(tile_raw, byte_off, w, h):
    wt, ht = w // 8, h // 8
    grid = [[0] * w for _ in range(h)]
    for ti in range(wt * ht):
        tx, ty = (ti % wt) * 8, (ti // wt) * 8
        off = byte_off + ti * 32
        for r in range(8):
            for c in range(4):
                b = tile_raw[off + r * 4 + c]
                grid[ty + r][tx + c * 2] = b & 0xF
                grid[ty + r][tx + c * 2 + 1] = (b >> 4) & 0xF
    return grid


def _encode_4bpp_grid(grid, tile_buf, byte_off, w, h):
    wt, ht = w // 8, h // 8
    for ti in range(wt * ht):
        tx, ty = (ti % wt) * 8, (ti // wt) * 8
        off = byte_off + ti * 32
        for r in range(8):
            for c in range(4):
                c0 = grid[ty + r][tx + c * 2] & 0xF
                c1 = grid[ty + r][tx + c * 2 + 1] & 0xF
                tile_buf[off + r * 4 + c] = c0 | (c1 << 4)


def _grid_to_rgba(grid, pal_rgb):
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            ci = grid[y][x]
            if ci > 0 and ci < len(pal_rgb):
                px[x, y] = pal_rgb[ci] + (255,)
    return im


def _pal_rgb(pal_raw):
    vals = [struct.unpack_from("<H", pal_raw, i * 2)[0] for i in range(len(pal_raw) // 2)]
    return [rgb555_to_rgba(v, False)[:3] for v in vals]


def _draw_indexed_btn_32x32(tile_buf, byte_off, text, fill_idx, text_idx=5, font_size=9):
    """Overwrite interior of 32x32 Shop YES/NO button using EXACT palette indices.

    Preserves outer white border (x/y in 0,1,30,31) and the 4 inner rounded corner
    bevel pixels so both normal and touch-highlight pal2 banks stay clean.
    """
    grid = _decode_4bpp_grid(tile_buf, byte_off, 32, 32)
    corners = {(2, 2), (29, 2), (2, 29), (29, 29)}
    for y in range(2, 30):
        for x in range(2, 30):
            if (x, y) not in corners:
                grid[y][x] = fill_idx

    # Render crisp 1-bit text centered on (15.5, 15.5)
    mask = Image.new("L", (64, 32), 0)
    dr = ImageDraw.Draw(mask)
    dr.fontmode = "1"
    font = _font(font_size, bold=True)
    dr.text((8, 8), text, font=font, fill=255)
    bb = mask.getbbox()
    assert bb is not None, f"Empty button text: {text!r}"
    crop = mask.crop(bb)
    cw, ch = crop.size
    ox = int((32 - cw) / 2 + 0.5)
    oy = int((32 - ch) / 2 + 0.5)
    cpx = crop.load()
    for y in range(ch):
        for x in range(cw):
            if cpx[x, y] >= 128:
                dx, dy = ox + x, oy + y
                if 2 <= dx <= 29 and 2 <= dy <= 29:
                    grid[dy][dx] = text_idx

    _encode_4bpp_grid(grid, tile_buf, byte_off, 32, 32)
    return grid


def _draw_outlined_rule_row(grid, y_clear_lo, y_clear_hi, line_y, text, font_size=7, start_x=2):
    """Draw compact white-outlined rule label (idx 6 fill, idx 1 outline, idx 0 bg) on e00/e01."""
    for y in range(y_clear_lo, y_clear_hi + 1):
        for x in range(64):
            grid[y][x] = 0

    mask = Image.new("L", (128, 24), 0)
    dr = ImageDraw.Draw(mask)
    dr.fontmode = "1"
    # Use regular weight for narrow crispness on 64px width
    font = _font(font_size, bold=False)
    dr.text((4, 4), text, font=font, fill=255)
    bb = mask.getbbox()
    assert bb is not None, f"Empty rule label: {text!r}"
    crop = mask.crop(bb)
    cw, ch = crop.size
    # If too wide to leave outline + right border line room, try slightly smaller size
    if cw > 59:
        mask = Image.new("L", (128, 24), 0)
        dr = ImageDraw.Draw(mask)
        dr.fontmode = "1"
        font = _font(font_size - 1, bold=False)
        dr.text((4, 4), text, font=font, fill=255)
        bb = mask.getbbox()
        crop = mask.crop(bb)
        cw, ch = crop.size
    # Align vertically to center inside [y_clear_lo, y_clear_hi]
    oy = y_clear_lo + (y_clear_hi - y_clear_lo + 1 - ch) // 2
    ox = start_x
    cpx = crop.load()

    # Compute white fill mask first
    fill_pts = set()
    for y in range(ch):
        for x in range(cw):
            if cpx[x, y] >= 128:
                dx, dy = ox + x, oy + y
                if 0 <= dx < 64 and 0 <= dy < 64:
                    fill_pts.add((dx, dy))

    # Draw 1px 8-neighbor black outline (idx 1)
    for dx, dy in fill_pts:
        for nx in range(dx - 1, dx + 2):
            for ny in range(dy - 1, dy + 2):
                if 0 <= nx < 64 and 0 <= ny < 64 and (nx, ny) not in fill_pts:
                    if y_clear_lo <= ny <= y_clear_hi:
                        grid[ny][nx] = 1

    # Draw white fill (idx 6)
    for dx, dy in fill_pts:
        grid[dy][dx] = 6

    # Redraw right-hand white horizontal rule border line at line_y
    text_right = max(p[0] for p in fill_pts) + 1
    for x in range(min(63, text_right + 1), 64):
        if grid[line_y][x] == 0:
            grid[line_y][x] = 6
    return ox, text_right


def _render_aa_outlined_word(text, w, h, font_size, align="left", x_pad=2, baseline_y=None):
    """Render bold AA white text with black outline onto w x h index grid (su_g2 palette).

    su_g2 palette: 0=trans, 1=black, 2..9=dark->light gray, 10=white.
    """
    tmp = Image.new("L", (w * 2, h * 2), 0)
    dr = ImageDraw.Draw(tmp)
    font = _font(font_size, bold=True)
    dr.text((8, 8), text, font=font, fill=255)
    bb = tmp.getbbox()
    assert bb is not None, f"Empty word: {text!r}"
    crop = tmp.crop(bb)
    cw, ch = crop.size
    max_w = w - 2 * x_pad
    if cw > max_w:
        crop = crop.resize((max_w, ch), Image.Resampling.LANCZOS)
        cw, ch = crop.size

    if align == "right":
        ox = w - x_pad - cw
    elif align == "center":
        ox = (w - cw) // 2
    else:
        ox = x_pad
    oy = (h - ch) // 2 if baseline_y is None else (baseline_y - ch)

    # Map grayscale coverage into su_g2 ramp (1..10) + 1px solid index-1 outline
    alpha = [[0] * w for _ in range(h)]
    cpx = crop.load()
    for y in range(ch):
        for x in range(cw):
            dy, dx = oy + y, ox + x
            if 0 <= dx < w and 0 <= dy < h:
                alpha[dy][dx] = cpx[x, y]

    grid = [[0] * w for _ in range(h)]
    # 1px 8-neighbor outline for any pixel >= 48
    for y in range(h):
        for x in range(w):
            if alpha[y][x] >= 48:
                for ny in range(max(0, y - 1), min(h, y + 2)):
                    for nx in range(max(0, x - 1), min(w, x + 2)):
                        if grid[ny][nx] == 0:
                            grid[ny][nx] = 1
    # Interior AA levels matching su_g2 palette (1=0, 3=65, 5=131, 7=189, 9=230, 10=255)
    for y in range(h):
        for x in range(w):
            v = alpha[y][x]
            if v >= 210:
                grid[y][x] = 10
            elif v >= 165:
                grid[y][x] = 8
            elif v >= 120:
                grid[y][x] = 6
            elif v >= 80:
                grid[y][x] = 4
            elif v >= 48:
                grid[y][x] = 2
    return grid


def _render_char_name_left(txt, max_w=60):
    """Exact same fixed-band fs=11 Bold AA renderer as translate_menus._translate_74_char_names(align='left')."""
    font = _font(11, bold=True)
    tmp = Image.new("L", (200, 24), 0)
    ImageDraw.Draw(tmp).text((8, 4), txt, font=font, fill=255)
    tpx = tmp.load()
    ink_xs = [x for x in range(200) if any(tpx[x, y] >= 65 for y in range(24))]
    assert ink_xs, f"No visible ink pixels for {txt!r}"
    crop = tmp.crop((ink_xs[0], 6, ink_xs[-1] + 1, 17))
    cw, ch = crop.size
    if cw > max_w:
        crop = crop.resize((max_w, ch), Image.Resampling.LANCZOS)
        cw, ch = crop.size
    cpx = crop.load()

    # Exact ALL2005MAP / shop_name_obj palette: 0=trans, 1=black, 2=123, 3=197, 4=255
    fill = [[0] * 64 for _ in range(16)]
    tx0 = 2
    ty0 = 2
    for y in range(ch):
        for x in range(cw):
            v = cpx[x, y]
            if v >= 180:
                ci = 4
            elif v >= 115:
                ci = 3
            elif v >= 65:
                ci = 2
            else:
                ci = 0
            if ci > 0:
                # Fold descender row 10 into row 9 (sprite y=11, outline y=12)
                dy = ty0 + (9 if y == 10 else y)
                dx = tx0 + x
                if 0 <= dx < 64 and 0 <= dy < 16:
                    fill[dy][dx] = max(fill[dy][dx], ci)

    grid = [[0] * 64 for _ in range(16)]
    for y in range(16):
        for x in range(64):
            if fill[y][x] > 0:
                for ny in range(max(0, y - 1), min(16, y + 2)):
                    for nx in range(max(0, x - 1), min(64, x + 2)):
                        if grid[ny][nx] == 0:
                            grid[ny][nx] = 1
    for y in range(16):
        for x in range(64):
            if fill[y][x] > 0:
                grid[y][x] = fill[y][x]
    return grid


def translate_shop_common_obj(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "shop_common_obj.narc")
    orig = open(p, "rb").read()
    subs = parse_narc(orig)
    hdr = subs[5][:24]
    tiles = bytearray(subs[5][24:])
    pal = _pal_rgb(subs[6][24:])

    g_yes = _draw_indexed_btn_32x32(tiles, 0x1400, "YES", fill_idx=11, text_idx=5, font_size=9)
    g_no = _draw_indexed_btn_32x32(tiles, 0x1600, "NO", fill_idx=6, text_idx=5, font_size=9)
    subs[5] = hdr + bytes(tiles)
    assert len(subs[5]) == len(parse_narc(orig)[5])

    packed = pack_narc(subs, orig_narc=orig)
    with open(os.path.join(shop_out, "shop_common_obj.narc"), "wb") as f:
        f.write(packed)
    print(f"  shop_common_obj.narc translated: grp1 YES/NO ({len(packed)}B)")
    return [
        ("sc_yes", _grid_to_rgba(g_yes, pal)),
        ("sc_no", _grid_to_rgba(g_no, pal)),
    ]


def translate_shop_under_common_obj(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "shop_under_common_obj.narc")
    orig = open(p, "rb").read()
    subs = parse_narc(orig)
    orig_subs = list(subs)

    # grp 0: rule labels
    h0 = subs[1][:24]
    t0 = bytearray(subs[1][24:])
    pal0 = _pal_rgb(subs[2][24:])
    g0_e00 = _decode_4bpp_grid(t0, 0x0000, 64, 64)
    _draw_outlined_rule_row(g0_e00, 12, 18, 16, "GAUGE SPEED", font_size=7, start_x=2)
    _draw_outlined_rule_row(g0_e00, 40, 46, 44, "SURRENDER", font_size=7, start_x=2)
    _encode_4bpp_grid(g0_e00, t0, 0x0000, 64, 64)

    g0_e01 = _decode_4bpp_grid(t0, 0x0800, 64, 64)
    _draw_outlined_rule_row(g0_e01, 4, 11, 8, "RACKETS", font_size=7, start_x=2)
    _encode_4bpp_grid(g0_e01, t0, 0x0800, 64, 64)
    subs[1] = h0 + bytes(t0)

    # grp 1: YES / NO / YES / NO
    h1 = subs[5][:24]
    t1 = bytearray(subs[5][24:])
    pal1 = _pal_rgb(subs[6][24:])
    g1_0 = _draw_indexed_btn_32x32(t1, 0x0000, "YES", fill_idx=11, text_idx=5, font_size=9)
    g1_1 = _draw_indexed_btn_32x32(t1, 0x0200, "NO", fill_idx=6, text_idx=5, font_size=9)
    g1_2 = _draw_indexed_btn_32x32(t1, 0x0400, "YES", fill_idx=11, text_idx=5, font_size=9)
    g1_3 = _draw_indexed_btn_32x32(t1, 0x0600, "NO", fill_idx=6, text_idx=5, font_size=9)
    subs[5] = h1 + bytes(t1)

    # grp 2: NO. / MATCH (matching tall bold digits y=2..29)
    h2 = subs[9][:24]
    t2 = bytearray(subs[9][24:])
    pal2 = _pal_rgb(subs[10][24:])
    g_no_lbl = _render_aa_outlined_word("NO.", 32, 32, font_size=14, align="right", x_pad=2, baseline_y=26)
    _encode_4bpp_grid(g_no_lbl, t2, 0x0200, 32, 32)
    g_match = _render_aa_outlined_word("MATCH", 64, 32, font_size=16, align="left", x_pad=2, baseline_y=26)
    g_mat_l = [row[:32] for row in g_match]
    g_mat_r = [row[32:] for row in g_match]
    _encode_4bpp_grid(g_mat_l, t2, 0x0400, 32, 32)
    _encode_4bpp_grid(g_mat_r, t2, 0x0600, 32, 32)
    subs[9] = h2 + bytes(t2)

    for idx in (1, 5, 9):
        assert len(subs[idx]) == len(orig_subs[idx])

    packed = pack_narc(subs, orig_narc=orig)
    with open(os.path.join(shop_out, "shop_under_common_obj.narc"), "wb") as f:
        f.write(packed)
    print(f"  shop_under_common_obj.narc translated: grp0/1/2 ({len(packed)}B)")

    # Composite preview of NO. 1 MATCH
    g_d1 = _decode_4bpp_grid(t2, 0x0900, 16, 32)
    comp = Image.new("RGBA", (116, 32), (0, 0, 0, 0))
    comp.alpha_composite(_grid_to_rgba(g_no_lbl, pal2), (0, 0))
    comp.alpha_composite(_grid_to_rgba(g_d1, pal2), (34, 0))
    comp.alpha_composite(_grid_to_rgba(g_match, pal2), (52, 0))

    return {
        "g0_e00": _grid_to_rgba(g0_e00, pal0),
        "g0_e01": _grid_to_rgba(g0_e01, pal0),
        "g1": [
            ("su_hai", _grid_to_rgba(g1_0, pal1)),
            ("su_iie", _grid_to_rgba(g1_1, pal1)),
            ("su_suru", _grid_to_rgba(g1_2, pal1)),
            ("su_shinai", _grid_to_rgba(g1_3, pal1)),
        ],
        "match_comp": comp,
    }


def translate_shop_name_obj(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "shop_name_obj.narc")
    orig = open(p, "rb").read()
    subs = parse_narc(orig)
    assert len(subs) == len(CHAR_NAME_GROUPS) * 4

    samples = []
    total = 0
    for g, (_, names) in enumerate(CHAR_NAME_GROUPS):
        hdr = subs[g * 4 + 1][:24]
        tiles = bytearray(subs[g * 4 + 1][24:])
        pal = _pal_rgb(subs[g * 4 + 2][24:])
        assert len(tiles) == len(names) * 0x200, f"grp {g} tile size mismatch"
        for k, txt in enumerate(names):
            grid = _render_char_name_left(txt, max_w=60)
            left = [row[:32] for row in grid]
            right = [row[32:] for row in grid]
            _encode_4bpp_grid(left, tiles, k * 0x200, 32, 16)
            _encode_4bpp_grid(right, tiles, k * 0x200 + 0x100, 32, 16)
            if total in (0, 12, 13, 14, 19, 20, 67, 68, 71):
                samples.append((f"{total:02d}:{txt}", _grid_to_rgba(grid, pal)))
            total += 1
        subs[g * 4 + 1] = hdr + bytes(tiles)

    packed = pack_narc(subs, orig_narc=orig)
    with open(os.path.join(shop_out, "shop_name_obj.narc"), "wb") as f:
        f.write(packed)
    print(f"  shop_name_obj.narc translated: {total} names across 11 groups ({len(packed)}B)")
    return samples


def _decode_8bpp_bg(narc_path):
    orig = open(narc_path, "rb").read()
    tiles, scr, pal_raw = parse_narc(orig)
    pal = _pal_rgb(pal_raw)
    wt, ht = 32, 24
    im = Image.new("RGBA", (wt * 8, ht * 8), (0, 0, 0, 255))
    px = im.load()
    for i in range(wt * ht):
        e = struct.unpack_from("<H", scr, i * 2)[0]
        ti = e & 0x3FF
        hf, vf = bool(e & 0x400), bool(e & 0x800)
        tx, ty = (i % wt) * 8, (i // wt) * 8
        for r in range(8):
            sr = 7 - r if vf else r
            for c in range(8):
                sc = 7 - c if hf else c
                ci = tiles[ti * 64 + sr * 8 + sc]
                px[tx + c, ty + r] = pal[ci] + (255,)
    return orig, im, tiles, scr, pal_raw, pal


def _encode_8bpp_bg_dedup(img, pal_raw, pal_rgb, allow_zero=False):
    wt, ht = 32, 24
    px = img.load()
    tile_map = {}
    tiles_out = bytearray()
    scr_out = bytearray(wt * ht * 2)
    for ty in range(ht):
        for tx in range(wt):
            tb = bytearray(64)
            for r in range(8):
                for c in range(8):
                    rgba = px[tx * 8 + c, ty * 8 + r]
                    if allow_zero and rgba[0] < 4 and rgba[1] < 4 and rgba[2] < 4:
                        ci = 0
                    else:
                        ci = nearest_pal_index(rgba, pal_rgb, allow_zero=allow_zero)
                    tb[r * 8 + c] = ci
            tb_b = bytes(tb)
            ti = tile_map.get(tb_b)
            if ti is None:
                ti = len(tiles_out) // 64
                assert ti < 1024, f"8bpp tilemap overflow: {ti}"
                tile_map[tb_b] = ti
                tiles_out.extend(tb_b)
            struct.pack_into("<H", scr_out, (ty * wt + tx) * 2, ti)
    return bytes(tiles_out), bytes(scr_out), pal_raw


def _draw_shadow_text(draw, x, y, text, font, fill=(242, 242, 242, 255), shadow=(24, 24, 24, 255), center_x=None):
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    tx = round(center_x - (bb[0] + bb[2]) / 2.0) if center_x is not None else x
    draw.text((tx + 1, y + 1), text, font=font, fill=shadow)
    draw.text((tx, y), text, font=font, fill=fill)


def _update_8bpp_bg_tiles_cow(img, orig_img, orig_tiles, orig_scr, pal_rgb, wt=32, ht=24):
    """Update modified 8bpp background tiles with copy-on-write cloning for shared tiles.

    Unique tiles (ref_count == 1) are updated in-place to preserve exact layouts such as
    ut_bg02.narc's 768-tile 1:1 map. Any modified cell referencing a shared tile
    (ref_count > 1) is cloned to a fresh unflipped tile slot and its screen-map entry
    is updated so untouched cells referencing the original tile are never altered.
    """
    entries = [struct.unpack_from("<H", orig_scr, i * 2)[0] for i in range(wt * ht)]
    ref_counts = Counter(e & 0x3FF for e in entries)
    new_tiles = bytearray(orig_tiles)
    new_scr = bytearray(orig_scr)
    px = img.load()
    opx = orig_img.load()

    for i, e in enumerate(entries):
        tx, ty = (i % wt) * 8, (i // wt) * 8
        changed = False
        for r in range(8):
            for c in range(8):
                if px[tx + c, ty + r] != opx[tx + c, ty + r]:
                    changed = True
                    break
            if changed:
                break
        if not changed:
            continue

        ti = e & 0x3FF
        hf, vf = bool(e & 0x400), bool(e & 0x800)
        if ref_counts[ti] == 1:
            for r in range(8):
                sr = 7 - r if vf else r
                for c in range(8):
                    sc = 7 - c if hf else c
                    gx, gy = tx + c, ty + r
                    if px[gx, gy] != opx[gx, gy]:
                        ci = nearest_pal_index(px[gx, gy], pal_rgb, allow_zero=False)
                        new_tiles[ti * 64 + sr * 8 + sc] = ci
        else:
            new_ti = len(new_tiles) // 64
            assert new_ti < 1024, f"8bpp tilemap overflow cloning tile {ti}: {new_ti}"
            cloned = bytearray(64)
            for r in range(8):
                sr = 7 - r if vf else r
                for c in range(8):
                    sc = 7 - c if hf else c
                    gx, gy = tx + c, ty + r
                    if px[gx, gy] != opx[gx, gy]:
                        ci = nearest_pal_index(px[gx, gy], pal_rgb, allow_zero=False)
                    else:
                        ci = orig_tiles[ti * 64 + sr * 8 + sc]
                    cloned[r * 8 + c] = ci
            new_tiles.extend(cloned)
            # Clear flip bits (0x0C00) and replace tile index (0x03FF)
            new_entry = (e & ~0x0FFF) | new_ti
            struct.pack_into("<H", new_scr, i * 2, new_entry)
            ref_counts[ti] -= 1

    return bytes(new_tiles), bytes(new_scr)


def translate_ut_bg02(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "ut_bg02.narc")
    orig, im, tiles, scr, pal_raw, pal = _decode_8bpp_bg(p)
    px = im.load()

    # Build clean background mask inside steel plate (x=22..233, y=38..173):
    # mask bright text pixels (>118 avg) dilated by 1px to catch white edges & AA halos,
    # while leaving untouched rivets/plate pixels intact!
    x0, x1, y0, y1 = 22, 233, 38, 173
    is_bright = [[False] * 256 for _ in range(192)]
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            r, g, b, _ = px[x, y]
            if (r + g + b) / 3.0 > 118.0:
                is_bright[y][x] = True

    mask = [[False] * 256 for _ in range(192)]
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if is_bright[y][x]:
                for ny in range(max(y0, y - 1), min(y1 + 1, y + 2)):
                    for nx in range(max(x0, x - 1), min(x1 + 1, x + 2)):
                        mask[ny][nx] = True

    # Also mask dark drop-shadow pixels adjacent to bright text (shifted +1,+1 from JP text)
    orig_copy = im.copy()
    opx = orig_copy.load()
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if mask[y][x]:
                # Nearest clean steel pixel directly above and below in same column
                ay = y - 1
                while ay >= 35 and mask[ay][x]:
                    ay -= 1
                by = y + 1
                while by <= 178 and mask[by][x]:
                    by += 1
                if ay >= 35 and by <= 178:
                    w = (y - ay) / float(by - ay)
                    ar, ag, ab, _ = opx[x, ay]
                    br, bg, bb, _ = opx[x, by]
                    px[x, y] = (
                        int(ar * (1 - w) + br * w),
                        int(ag * (1 - w) + bg * w),
                        int(ab * (1 - w) + bb * w),
                        255,
                    )
                elif ay >= 35:
                    px[x, y] = opx[x, ay]
                elif by <= 178:
                    px[x, y] = opx[x, by]

    dr = ImageDraw.Draw(im)
    font = _font(10, bold=False)
    lines = [
        (44, "Instead of playing the match yourself,"),
        (58, "bet your points on which of the two"),
        (72, "players will win the match."),
        (96, "Keep winning and your bet points"),
        (110, "will double with every victory."),
        (134, "Points are settled when you cash out"),
        (148, "after a win, or if you lose."),
    ]
    for ly, text in lines:
        _draw_shadow_text(dr, 28, ly, text, font, fill=(246, 246, 246, 255), shadow=(32, 32, 32, 255))

    # Update unique tiles in-place and clone any shared tile before modifying it
    new_tiles, new_scr = _update_8bpp_bg_tiles_cow(im, orig_copy, tiles, scr, pal)

    packed = pack_narc([new_tiles, new_scr, pal_raw], orig_narc=orig)
    with open(os.path.join(shop_out, "ut_bg02.narc"), "wb") as f:
        f.write(packed)
    print(f"  ut_bg02.narc translated ({len(new_tiles)//64} tiles, {len(packed)}B)")
    return im


def translate_ut_bg03(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "ut_bg03.narc")
    orig, im, _, _, pal_raw, pal = _decode_8bpp_bg(p)
    px = im.load()

    # Keep left diagram border (x<=105) 100% untouched! Erase right side x=106..255, y=14..176
    for y in range(14, 177):
        # Sample clean horizontal fade color from x=240 (black above fade, gray ramp at y>=164)
        bg = px[240, y] if y >= 160 else (0, 0, 0, 255)
        for x in range(106, 256):
            px[x, y] = bg

    dr = ImageDraw.Draw(im)
    f_hdr = _font(10, bold=True)
    f_body = _font(10, bold=False)

    # Top block (x=110..248)
    _draw_shadow_text(dr, 0, 22, "TOP SCREEN", f_hdr, center_x=180, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 112, 42, "Displays the matchup", f_body, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 112, 56, "between the two", f_body, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 112, 70, "players.", f_body, shadow=(0, 0, 0, 255))

    # Bottom block: strictly left of x=186 for y>=128 so [EXIT] button (x=188..252, y=136..190) never overlaps!
    _draw_shadow_text(dr, 110, 98, "BOTTOM SCREEN", f_hdr, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 110, 116, "Use the Touch", f_body, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 110, 130, "Screen to pick", f_body, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 110, 144, "which player", f_body, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 110, 158, "to bet on.", f_body, shadow=(0, 0, 0, 255))

    new_tiles, new_scr, pal_raw = _encode_8bpp_bg_dedup(im, pal_raw, pal, allow_zero=True)
    packed = pack_narc([new_tiles, new_scr, pal_raw], orig_narc=orig)
    with open(os.path.join(shop_out, "ut_bg03.narc"), "wb") as f:
        f.write(packed)
    print(f"  ut_bg03.narc translated ({len(new_tiles)//64} unique tiles, {len(packed)}B)")
    return im


def translate_ut_bg04(shop_fs=SHOP_FS, shop_out=SHOP_OUT):
    os.makedirs(shop_out, exist_ok=True)
    p = os.path.join(shop_fs, "ut_bg04.narc")
    orig, im, _, _, pal_raw, pal = _decode_8bpp_bg(p)
    px = im.load()

    # Erase JP text (x=96..160, y=124..156 -> black)
    for y in range(124, 157):
        for x in range(96, 161):
            px[x, y] = (0, 0, 0, 255)

    dr = ImageDraw.Draw(im)
    font = _font(11, bold=True)
    _draw_shadow_text(dr, 0, 126, "Who will you", font, center_x=128, shadow=(0, 0, 0, 255))
    _draw_shadow_text(dr, 0, 141, "bet on?", font, center_x=128, shadow=(0, 0, 0, 255))

    new_tiles, new_scr, pal_raw = _encode_8bpp_bg_dedup(im, pal_raw, pal, allow_zero=True)
    packed = pack_narc([new_tiles, new_scr, pal_raw], orig_narc=orig)
    with open(os.path.join(shop_out, "ut_bg04.narc"), "wb") as f:
        f.write(packed)
    print(f"  ut_bg04.narc translated ({len(new_tiles)//64} unique tiles, {len(packed)}B)")
    return im


def translate_all_shop_extra_gfx(shop_fs=SHOP_FS, shop_out=SHOP_OUT, work_dir=WORK):
    os.makedirs(shop_out, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    sc_imgs = translate_shop_common_obj(shop_fs=shop_fs, shop_out=shop_out)
    su_info = translate_shop_under_common_obj(shop_fs=shop_fs, shop_out=shop_out)
    name_samples = translate_shop_name_obj(shop_fs=shop_fs, shop_out=shop_out)
    im_bg02 = translate_ut_bg02(shop_fs=shop_fs, shop_out=shop_out)
    im_bg03 = translate_ut_bg03(shop_fs=shop_fs, shop_out=shop_out)
    im_bg04 = translate_ut_bg04(shop_fs=shop_fs, shop_out=shop_out)

    # Preview 1: 2x zoom of all edited OAM sprites
    sh = Image.new("RGBA", (620, 440), (26, 30, 42, 255))
    dr = ImageDraw.Draw(sh)
    dr.text((6, 4), "shop_common_obj g1 (2x) & shop_under_common_obj g1 (2x)", fill=(255, 230, 120))
    for i, (lbl, im) in enumerate(sc_imgs + su_info["g1"]):
        x = 8 + i * 76
        dr.text((x, 20), lbl, fill=(190, 220, 255))
        sh.alpha_composite(im.resize((64, 64), Image.NEAREST), (x, 34))

    dr.text((6, 108), "shop_under_common_obj g0 e00 / e01 (2x)", fill=(255, 230, 120))
    sh.alpha_composite(su_info["g0_e00"].resize((128, 128), Image.NEAREST), (8, 124))
    sh.alpha_composite(su_info["g0_e01"].resize((128, 128), Image.NEAREST), (152, 124))

    dr.text((300, 108), "g2 composite: NO. 1 MATCH (2x)", fill=(255, 230, 120))
    sh.alpha_composite(su_info["match_comp"].resize((232, 64), Image.NEAREST), (300, 130))

    dr.text((6, 268), "shop_name_obj sample names (2x)", fill=(255, 230, 120))
    for i, (lbl, im) in enumerate(name_samples):
        x = 8 + (i % 3) * 196
        y = 286 + (i // 3) * 48
        dr.text((x, y), lbl, fill=(190, 220, 255))
        sh.alpha_composite(im.resize((128, 32), Image.NEAREST), (x, y + 14))
    sh.save(os.path.join(work_dir, "gfx_en_shop_oam_preview.png"))

    # Preview 2: ut_bg02, ut_bg03 (with red EXIT overlay outline), ut_bg04
    ut = Image.new("RGBA", (800, 224), (20, 24, 34, 255))
    dru = ImageDraw.Draw(ut)
    dru.text((8, 4), "ut_bg02.narc (TUTORIAL top)", fill=(255, 230, 120))
    ut.alpha_composite(im_bg02, (8, 20))
    dru.text((272, 4), "ut_bg03.narc (TUTORIAL bottom + EXIT zone)", fill=(255, 230, 120))
    bg03_mark = im_bg03.copy()
    ImageDraw.Draw(bg03_mark).rectangle([188, 136, 252, 190], outline=(255, 64, 64, 255), width=1)
    ut.alpha_composite(bg03_mark, (272, 20))
    dru.text((536, 4), "ut_bg04.narc (Bet prompt)", fill=(255, 230, 120))
    ut.alpha_composite(im_bg04, (536, 20))
    ut.save(os.path.join(work_dir, "gfx_en_shop_ut_preview.png"))
    print("Saved gfx_en_shop_oam_preview.png and gfx_en_shop_ut_preview.png!")


if __name__ == "__main__":
    translate_all_shop_extra_gfx()
