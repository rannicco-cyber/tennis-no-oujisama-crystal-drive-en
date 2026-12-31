"""Offline VWF + OVL_05 marquee simulator reading directly from patched overlay binaries."""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image, ImageDraw

WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")


def read_embedded_vwf(ovl_path, free_off):
    d = open(ovl_path, "rb").read()
    widths = list(d[free_off : free_off + 96])
    glyphs = d[free_off + 96 : free_off + 96 + 96 * 72]
    return widths, glyphs


def render_vwf_line(text, widths, glyphs, avail_px, scroll_x=0):
    """Exact mirror of our ARM32 OVL_05 VWF rasterizer (12px tall, 4bpp)."""
    # Strip trailing ① and leading ②..⑦ if simulating body
    body = text.replace("①", "")
    start_x = 0
    for ch in "②③④⑤⑥⑦":
        if body.startswith(ch):
            body = body[1:]
            start_x = 12
            break
    # Measure total width
    total_px = sum(widths[ord(c) - 0x20] for c in body if 0x20 <= ord(c) <= 0x7E)
    canvas = [[0] * avail_px for _ in range(12)]
    cur_x = -scroll_x
    for c in body:
        o = ord(c)
        if not (0x20 <= o <= 0x7E):
            continue
        idx = o - 0x20
        w = widths[idx]
        g = glyphs[idx * 72 : (idx + 1) * 72]
        if cur_x >= avail_px:
            break
        if cur_x + w > 0:
            for r in range(12):
                for col in range(w):
                    dx = cur_x + col
                    if 0 <= dx < avail_px:
                        b = g[r * 6 + (col >> 1)]
                        v = ((b >> 4) if (col & 1) else b) & 0xF
                        if v > 0:
                            canvas[r][dx] = v
        cur_x += w
    return canvas, total_px, start_x


def marquee_scroll_x(frame_cnt, total_px, avail_px):
    if total_px <= avail_px:
        return 0
    overflow = total_px - avail_px
    cycle = 120 + overflow * 2
    t = frame_cnt % cycle
    if t < 60:
        return 0
    s = (t - 60) >> 1
    return min(s, overflow)


def main():
    w4, g4 = read_embedded_vwf(os.path.join(WORK, "ovl_04_patched.bin"), 0x1C900)
    w5, g5 = read_embedded_vwf(os.path.join(WORK, "ovl_05_patched.bin"), 0x7D080)
    w6, g6 = read_embedded_vwf(os.path.join(WORK, "ovl_06_patched.bin"), 0x2B6C0)
    assert w4 == w5 == w6 and g4 == g5 == g6, "Embedded VWF mismatch across overlays!"

    rows = [
        ("OVL_04 Shop: ", "Alright, Ryoma Echizen is the one?", 236, 0),
        ("OVL_04 Shop: ", "Cashing out your points. Game over.", 236, 0),
        ("OVL_04 Shop: ", "Not enough points. Next bet: 1000 is required to play.", 256, 0),
        ("OVL_06 Tour: ", "Jr. Select Tournament", 200, 0),
        ("OVL_06 Tour: ", "Baku-Tei Fest: Team", 200, 0),
        ("OVL_06 End:  ", "Konami Marketing Co., Ltd.", 200, 0),
        ("OVL_05 (168):", "②Haginosuke Taki①", 168, 0),
        ("OVL_05 (180):", "Multico Jamming①", 180, 0),
        ("OVL_05 (180):", "Rondo Towards Destruction①", 180, 0),
        ("OVL_05 t=0  :", "Negates 1 racket knock-away①", 180, 0),
        ("OVL_05 t=72 :", "Negates 1 racket knock-away①", 180, 72),
        ("OVL_05 t=96 :", "Negates 1 racket knock-away①", 180, 96),
        ("OVL_05 t=0  :", "Wanted to Learn from Ryoma①", 180, 0),
        ("OVL_05 t=74 :", "Wanted to Learn from Ryoma①", 180, 74),
    ]

    im = Image.new("RGB", (360, len(rows) * 18 + 10), (20, 24, 34))
    dr = ImageDraw.Draw(im)
    px = im.load()
    for ri, (lbl, txt, avail, frame) in enumerate(rows):
        y0 = 6 + ri * 18
        dr.text((4, y0 + 1), lbl, fill=(140, 180, 220))
        x0 = 92
        # Calculate scroll using exact ARM32 formula
        _, tot, _ = render_vwf_line(txt, w5, g5, avail, 0)
        sx = marquee_scroll_x(frame, tot, avail)
        cv, tot, _ = render_vwf_line(txt, w5, g5, avail, sx)
        # Draw box guide
        dr.rectangle([x0 - 1, y0 - 1, x0 + avail, y0 + 12], outline=(55, 70, 95))
        for r in range(12):
            for c in range(avail):
                v = cv[r][c]
                if v > 0:
                    sh = min(255, int(v * 255 / 7))
                    px[x0 + c, y0 + r] = (sh, sh, sh)
        if tot > avail:
            dr.text((x0 + avail + 4, y0 + 1), f"px={tot} sx={sx}", fill=(255, 190, 90))
        else:
            dr.text((x0 + avail + 4, y0 + 1), f"px={tot}", fill=(120, 210, 140))

    out_p = os.path.join(WORK, "sim_vwf_check.png")
    im.save(out_p)
    print(f"Saved {out_p} | Embedded VWF tables verified identical across OVL_04/05/06!")


if __name__ == "__main__":
    main()
