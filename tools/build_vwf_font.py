"""Fix ovl04_1B470, validate all translation JSONs, and build crisp 12px 4bpp VWF font from font_LZ.bin."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image

WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")


def fix_and_validate_translations():
    p4 = os.path.join(TRANS, "ovl04_shop.json")
    with open(p4, "r", encoding="utf-8") as f:
        d4 = json.load(f)
    fixed = False
    for e in d4:
        if e["id"] == "ovl04_1B470" and not e["en"]:
            e["en"] = "Iron Plate 3 Entry"
            fixed = True
    if fixed:
        with open(p4, "w", encoding="utf-8") as f:
            json.dump(d4, f, indent=2, ensure_ascii=False)

    m4 = [e["id"] for e in d4 if not e["en"]]
    with open(os.path.join(TRANS, "banner.json"), "r", encoding="utf-8") as f:
        db = json.load(f)
    mb = [e["lang"] for e in db if not e["en"]]
    with open(os.path.join(TRANS, "ovl05_unique.json"), "r", encoding="utf-8") as f:
        d5 = json.load(f)
    m5 = [e["id"] for e in d5 if not e["en"]]
    with open(os.path.join(TRANS, "ovl06_courses.json"), "r", encoding="utf-8") as f:
        d6 = json.load(f)
    m6 = [e["id"] for k in ("tournaments", "endroll", "stats") for e in d6[k] if not e["en"]]

    print(f"Translations validated: banner={len(db)-len(mb)}/{len(db)}, "
          f"ovl04={len(d4)-len(m4)}/{len(d4)}, "
          f"ovl05={len(d5)-len(m5)}/{len(d5)}, "
          f"ovl06={len(d6['tournaments'])+len(d6['endroll'])+len(d6['stats'])-len(m6)}/"
          f"{len(d6['tournaments'])+len(d6['endroll'])+len(d6['stats'])}")
    if mb or m4 or m5 or m6:
        raise RuntimeError(f"Missing translations: banner={mb}, ovl04={m4}, ovl05={m5}, ovl06={m6}")
    return d4, d5, d6


def sjis_to_font_idx(code):
    """Exact mirror of ARM9 @ 0x02012818 for font_LZ.bin."""
    hi = (code >> 8) & 0xFF
    lo = code & 0xFF
    if hi > 0x9F:
        hi -= 0x40
    row = hi - 0x81
    col = lo - 0x40
    if lo >= 0x80:
        col -= 1
    return row * 0xBC + col


# Map ASCII 0x20..0x7E -> fullwidth Shift-JIS code present in font_LZ.bin
ASCII_TO_SJIS = {
    " ": 0x8140,
    "!": 0x8149,
    '"': 0x8168,  # fallback synthesized if needed
    "#": 0x8194,
    "$": 0x8190,
    "%": 0x8193,
    "&": 0x8195,
    "'": 0x8166,
    "(": 0x8169,
    ")": 0x816A,
    "*": 0x8196,
    "+": 0x817B,
    ",": 0x8143,
    "-": 0x817C,
    ".": 0x8144,
    "/": 0x815E,
    ":": 0x8146,
    ";": 0x8147,
    "<": 0x8183,
    "=": 0x8181,
    ">": 0x8184,
    "?": 0x8148,
    "@": 0x8197,
    "[": 0x816D,
    "\\": 0x815F,
    "]": 0x816E,
    "^": 0x814F,
    "_": 0x8151,
    "`": 0x814D,
    "{": 0x816F,
    "|": 0x8162,
    "}": 0x8170,
    "~": 0x8160,
}
for d in range(10):
    ASCII_TO_SJIS[chr(ord("0") + d)] = 0x824F + d
for i in range(26):
    ASCII_TO_SJIS[chr(ord("A") + i)] = 0x8260 + i
    ASCII_TO_SJIS[chr(ord("a") + i)] = 0x8281 + i


def unpack_glyph_12x12(raw):
    grid = [[0] * 12 for _ in range(12)]
    for r in range(12):
        for c in range(6):
            b = raw[r * 6 + c]
            grid[r][c * 2] = b & 0xF
            grid[r][c * 2 + 1] = (b >> 4) & 0xF
    return grid


def pack_glyph_12x12(grid):
    out = bytearray(72)
    for r in range(12):
        for c in range(6):
            lo = grid[r][c * 2] & 0xF
            hi = grid[r][c * 2 + 1] & 0xF
            out[r * 6 + c] = lo | (hi << 4)
    return bytes(out)


def trim_and_align(grid, ch):
    if ch == " ":
        return [[0] * 12 for _ in range(12)], 3

    # Trim using core stroke threshold (>= 2) when present so faint AA halos don't bloat advance width.
    # Keep 1px of faint halo only if it fits cleanly without inflating width.
    thresh = 2
    min_x, max_x = 12, -1
    for r in range(12):
        for x in range(12):
            if grid[r][x] >= thresh:
                min_x = min(min_x, x)
                max_x = max(max_x, x)
    if max_x < min_x:
        for r in range(12):
            for x in range(12):
                if grid[r][x] >= 1:
                    min_x = min(min_x, x)
                    max_x = max(max_x, x)
    if max_x < min_x:
        return [[0] * 12 for _ in range(12)], 3

    # Include 1px of faint halo on left/right only for visual smoothness if intensity >= 2? No, crisp clip at core bounds!
    w_raw = max_x - min_x + 1
    out = [[0] * 12 for _ in range(12)]
    for r in range(12):
        for x in range(w_raw):
            v = grid[r][min_x + x]
            # Suppress single-pixel intensity-1 dust outside core
            out[r][x] = v if v >= 2 else (1 if v == 1 else 0)

    # Tight, authentic DS VWF spacing: +1px gap (or +0 for already wide strokes >= 9px)
    adv = w_raw + (1 if w_raw < 9 else 0)
    adv = max(2, min(10, adv))
    return out, adv


# Crisp custom override for straight apostrophe / double quote so they aren't curly/shifted weirdly
CUSTOM_BITMAPS = {
    "'": [
        "  ",
        "47",
        "25",
        "13",
        "  ",
        "  ",
        "  ",
        "  ",
        "  ",
        "  ",
        "  ",
        "  ",
    ],
    '"': [
        "    ",
        "47 4",
        "25 2",
        "13 1",
        "    ",
        "    ",
        "    ",
        "    ",
        "    ",
        "    ",
        "    ",
        "    ",
    ],
    "-": [
        "     ",
        "     ",
        "     ",
        "     ",
        "     ",
        "47774",
        "24442",
        "     ",
        "     ",
        "     ",
        "     ",
        "     ",
    ],
}


def build_font():
    with open(os.path.join(WORK, "font_decomp.bin"), "rb") as f:
        fd = f.read()

    widths = bytearray(96)
    glyphs = bytearray()

    preview_cols = 16
    preview_rows = 6
    prev = Image.new("RGB", (preview_cols * 14, preview_rows * 16), (32, 36, 48))
    ppx = prev.load()

    for idx in range(96):
        code = 0x20 + idx
        ch = chr(code)
        if ch in CUSTOM_BITMAPS:
            rows = CUSTOM_BITMAPS[ch]
            grid = [[0] * 12 for _ in range(12)]
            max_w = len(rows[0])
            for r, line in enumerate(rows):
                for x, c in enumerate(line):
                    if c != " ":
                        grid[r][x] = int(c)
            adv = max_w + 1
        elif ch in ASCII_TO_SJIS:
            fidx = sjis_to_font_idx(ASCII_TO_SJIS[ch])
            raw = fd[fidx * 72 : (fidx + 1) * 72]
            grid = unpack_glyph_12x12(raw)
            grid, adv = trim_and_align(grid, ch)
        else:
            grid = [[0] * 12 for _ in range(12)]
            adv = 4

        # Check double-quote right bar intensity fix
        if ch == '"':
            for r in (1, 2, 3):
                grid[r][3] = grid[r][0]
                grid[r][4] = grid[r][1]
            adv = 6

        widths[idx] = adv
        glyphs.extend(pack_glyph_12x12(grid))

        # Draw preview
        gx = (idx % preview_cols) * 14 + 1
        gy = (idx // preview_cols) * 16 + 2
        for x in range(adv):
            ppx[gx + x, gy - 1] = (70, 120, 80)
        for r in range(12):
            for x in range(12):
                v = grid[r][x]
                if v > 0:
                    shade = min(255, int(v * 255 / 7))
                    ppx[gx + x, gy + r] = (shade, shade, shade)

    out_bin = os.path.join(WORK, "vwf_font.bin")
    with open(out_bin, "wb") as f:
        f.write(widths)
        f.write(glyphs)
    prev.save(os.path.join(WORK, "vwf_font_preview.png"))

    # Also render sample translated sentences to visually verify kerning & readability!
    samples = [
        "The Prince of Tennis 2005",
        "Tokyo Pref. Singles",
        "Rondo Towards Destruction",
        "Button: L+R+A or B",
        "Points Needed: 1500P",
        "From Game 4 on, if trailing",
        "Opponent can only change",
        "strategy when out of play",
        "Bavarois Even for Old Men",
        "Seigaku Club Advisor",
        "Iron Plate 3 Entry",
        "Not enough points. Next bet:",
        "Clear Time 00:12:34",
        "Rackets Knocked 5",
    ]
    sw, sh = 260, len(samples) * 16 + 8
    simg = Image.new("RGB", (sw, sh), (24, 30, 44))
    spx = simg.load()
    for si, text in enumerate(samples):
        cx = 4
        cy = 4 + si * 16
        # Draw 180px guide line for OVL_05 line width (168px also noted)
        for y in range(cy, cy + 12):
            spx[4 + 168, y] = (80, 60, 40)
            spx[4 + 180, y] = (140, 60, 60)
        for ch in text:
            if 0x20 <= ord(ch) <= 0x7E:
                ci = ord(ch) - 0x20
                w = widths[ci]
                g = unpack_glyph_12x12(glyphs[ci * 72 : (ci + 1) * 72])
                for r in range(12):
                    for x in range(12):
                        v = g[r][x]
                        if v > 0 and cx + x < sw:
                            shade = min(255, int(v * 255 / 7))
                            spx[cx + x, cy + r] = (shade, shade, shade)
                cx += w
    simg.save(os.path.join(WORK, "vwf_samples.png"))

    print(f"Wrote {out_bin} ({len(widths) + len(glyphs)} bytes: 96B widths + {len(glyphs)}B glyphs)")
    print("Widths sample:", {chr(0x20 + i): widths[i] for i in [0, 1, 7, 13, 14, 16, 33, 41, 45, 55, 65, 73, 76, 77, 87]})
    return widths


def report_pixel_widths(widths, d4, d5, d6):
    def px_width(s):
        total = 0
        for ch in s:
            o = ord(ch)
            if 0x20 <= o <= 0x7E:
                total += widths[o - 0x20]
            elif 0x2460 <= o <= 0x2473 or 0x2160 <= o <= 0x2169:
                # control codes ①..⑱, Ⅰ..Ⅹ: ②..⑦ render as 12px icon, ① is EOL (0px)
                if ch == "①":
                    total += 0
                elif ch in "②③④⑤⑥⑦":
                    total += 12
                else:
                    total += 0
            else:
                total += 12
        return total

    print("\n=== OVL_05 pixel widths vs 180px (15 cells) / 168px (with icon) ===")
    over_168 = []
    over_180 = []
    for e in d5:
        w = px_width(e["en"])
        if w > 180:
            over_180.append((w, e["id"], e["en"]))
        elif w > 168:
            over_168.append((w, e["id"], e["en"]))
    print(f"  >180px: {len(over_180)} | 169..180px: {len(over_168)}")
    for w, eid, txt in sorted(over_180 + over_168, reverse=True):
        print(f"    {w:3d}px  {eid}: {txt}")

    print("\n=== OVL_06 tournament pixel widths (max) ===")
    t_ws = sorted([(px_width(e["en"]), e["id"], e["en"]) for e in d6["tournaments"]], reverse=True)
    for w, eid, txt in t_ws[:10]:
        print(f"    {w:3d}px  {eid}: {txt}")

    print("\n=== OVL_06 endroll pixel widths (top 10) ===")
    e_ws = sorted([(px_width(e["en"]), e["id"], e["en"]) for e in d6["endroll"]], reverse=True)
    for w, eid, txt in e_ws[:10]:
        print(f"    {w:3d}px  {eid}: {txt}")

    print("\n=== OVL_04 shop pixel widths (top 15) ===")
    s_ws = sorted([(px_width(e["en"]), len(e["en"]), e["max_bytes"], e["id"], e["en"]) for e in d4], reverse=True)
    for w, nb, mb, eid, txt in s_ws[:15]:
        print(f"    {w:3d}px ({nb:2d}/{mb:2d}B)  {eid}: {txt}")


if __name__ == "__main__":
    d4, d5, d6 = fix_and_validate_translations()
    widths = build_font()
    report_pixel_widths(widths, d4, d5, d6)
