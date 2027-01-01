"""ROM-independent regression tests for VWF tables, ARM32 patch helpers, translations, and ROM ID."""
import json
import os
import re
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
FONT_DIR = os.path.join(ROOT, "assets", "fonts", "dejavu-2.37")

sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))
sys.path.insert(0, os.path.join(ROOT, "tools", "patching"))
sys.path.insert(0, os.path.join(ROOT, "tools", "build"))

import build_vwf_font as bvf
import extract_rom
import patch_vwf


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


def decode_arm_branch_target(word, pc_addr):
    assert (word & 0x0E000000) == 0x0A000000, f"Not an ARM B/BL: 0x{word:08X}"
    rel = word & 0xFFFFFF
    if rel & 0x800000:
        rel -= 0x1000000
    return (pc_addr + 8 + (rel << 2)) & 0xFFFFFFFF


class TestVwfTableConsistency(unittest.TestCase):
    def test_ascii_to_sjis_coverage_and_indices(self):
        for code in range(0x20, 0x7F):
            ch = chr(code)
            self.assertIn(ch, bvf.ASCII_TO_SJIS, f"Missing ASCII mapping for {ch!r}")
            idx = bvf.sjis_to_font_idx(bvf.ASCII_TO_SJIS[ch])
            self.assertGreaterEqual(idx, 0)

        self.assertEqual(bvf.sjis_to_font_idx(0x8140), 0)
        self.assertEqual(bvf.sjis_to_font_idx(0x824F), 203)   # '0'
        self.assertEqual(bvf.sjis_to_font_idx(0x8260), 220)   # 'A'
        self.assertEqual(bvf.sjis_to_font_idx(0x8281), 252)   # 'a'
        self.assertEqual(bvf.sjis_to_font_idx(0xE040), 5828)  # high Shift-JIS range

    def test_glyph_pack_unpack_roundtrip(self):
        raw = bytes(((r * 13 + c * 7) & 0x0F) | (((r * 5 + c * 11 + 1) & 0x0F) << 4)
                    for r in range(12) for c in range(6))
        grid = bvf.unpack_glyph_12x12(raw)
        self.assertEqual(grid[0][0], raw[0] & 0xF)
        self.assertEqual(grid[0][1], (raw[0] >> 4) & 0xF)
        self.assertEqual(bvf.pack_glyph_12x12(grid), raw)

    def test_trim_and_align_behavior(self):
        blank = [[0] * 12 for _ in range(12)]
        g_space, w_space = bvf.trim_and_align(blank, " ")
        self.assertEqual(g_space, blank)
        self.assertEqual(w_space, 3)

        _, w_blank = bvf.trim_and_align(blank, "X")
        self.assertEqual(w_blank, 3)

        # Narrow stroke shifted right should align to col 0 with advance = w_raw + 1
        shifted = [[0] * 12 for _ in range(12)]
        for r in range(2, 10):
            shifted[r][5] = 7
            shifted[r][6] = 4
        out, adv = bvf.trim_and_align(shifted, "I")
        self.assertEqual(out[2][0], 7)
        self.assertEqual(out[2][1], 4)
        self.assertEqual(adv, 3)

        # Wide stroke (10px) should not exceed 10px advance
        wide = [[7 if 1 <= x <= 10 else 0 for x in range(12)] for _ in range(12)]
        _, adv_wide = bvf.trim_and_align(wide, "W")
        self.assertEqual(adv_wide, 10)

    def test_custom_bitmaps_valid(self):
        for ch, rows in bvf.CUSTOM_BITMAPS.items():
            with self.subTest(char=ch):
                self.assertEqual(len(rows), 12)
                for row in rows:
                    self.assertLessEqual(len(row), 12)
                    for c in row:
                        self.assertIn(c, " 01234567")

    def test_synthetic_vwf_table_format(self):
        widths = bytearray(96)
        glyphs = bytearray()
        for idx in range(96):
            ch = chr(0x20 + idx)
            if ch in bvf.CUSTOM_BITMAPS:
                rows = bvf.CUSTOM_BITMAPS[ch]
                grid = [[0] * 12 for _ in range(12)]
                for r, line in enumerate(rows):
                    for x, c in enumerate(line):
                        if c != " ":
                            grid[r][x] = int(c)
                adv = len(rows[0]) + 1
                if ch == '"':
                    adv = 6
            else:
                grid = [[0] * 12 for _ in range(12)]
                if ch != " ":
                    span = 1 + (idx % 10)
                    for x in range(span):
                        grid[4][x] = 6
                grid, adv = bvf.trim_and_align(grid, ch)
            widths[idx] = adv
            glyphs.extend(bvf.pack_glyph_12x12(grid))

        table = bytes(widths) + bytes(glyphs)
        self.assertEqual(len(table), 96 + 96 * 72)
        self.assertTrue(all(2 <= w <= 10 for w in widths))

    def test_patcher_invariants_and_marquee_math(self):
        for oid, layout in patch_vwf.OVL_LAYOUT.items():
            with self.subTest(ovl=oid):
                self.assertGreaterEqual(layout["free_off"], layout["orig_len"] + layout["bss_sz"])
                self.assertEqual(layout["free_off"] % 16, 0)

        sample = "①②③④⑤⑥⑦ Test ⅠⅩ!"
        encoded = patch_vwf.encode_ascii_with_controls(sample)
        self.assertIsInstance(encoded, bytes)
        with self.assertRaises(ValueError):
            patch_vwf.encode_ascii_with_controls("bad\x01ctrl")
        self.assertEqual(patch_vwf.encode_ovl04_string("Line 1\nLine 2"), b"Line 1\xff\x06Line 2")
        with self.assertRaises(ValueError):
            patch_vwf.encode_ovl04_string("bad\x01ctrl")

        base = 0x020690C0
        asm = patch_vwf.AsmBuf(base)
        asm.label("entry")
        asm.b("target")
        asm.ldr_lit(0, 0x12345678)
        asm.label("target")
        asm.emit(patch_vwf.bx_lr())
        blob = asm.finalize()
        self.assertEqual(len(blob) % 4, 0)
        b_word, lit_word = struct.unpack_from("<II", blob, 0)
        self.assertEqual(decode_arm_branch_target(b_word, base), asm.labels["target"])
        imm12 = lit_word & 0xFFF
        lit_addr = (base + 4 + 8) + imm12
        self.assertEqual(struct.unpack_from("<I", blob, lit_addr - base)[0], 0x12345678)

        # Marquee formula checks
        self.assertEqual(marquee_scroll_x(100, 180, 180), 0)
        self.assertEqual(marquee_scroll_x(0, 220, 180), 0)
        self.assertEqual(marquee_scroll_x(59, 220, 180), 0)
        self.assertEqual(marquee_scroll_x(62, 220, 180), 1)
        self.assertEqual(marquee_scroll_x(140, 220, 180), 40)
        self.assertEqual(marquee_scroll_x(199, 220, 180), 40)
        self.assertEqual(marquee_scroll_x(200, 220, 180), 0)  # cycle = 120 + 40*2 = 200

    @unittest.skipUnless(
        all(
            os.path.isfile(os.path.join(WORK, fn))
            for fn in ("vwf_font.bin", "ovl_04_patched.bin", "ovl_05_patched.bin", "ovl_06_patched.bin")
        ),
        "requires local built VWF font and patched overlays in work/",
    )
    def test_local_embedded_vwf_tables_match(self):
        with open(os.path.join(WORK, "vwf_font.bin"), "rb") as f:
            vwf_bin = f.read()
        self.assertEqual(len(vwf_bin), 7008)
        widths = vwf_bin[:96]
        self.assertTrue(all(2 <= w <= 10 for w in widths))
        for oid in (4, 5, 6):
            off = patch_vwf.OVL_LAYOUT[oid]["free_off"]
            with open(os.path.join(WORK, f"ovl_{oid:02d}_patched.bin"), "rb") as f:
                ovl = f.read()
            self.assertEqual(ovl[off : off + 7008], vwf_bin)
        with open(os.path.join(TRANS, "ovl04_shop.json"), "r", encoding="utf-8") as f:
            d4 = json.load(f)
        for entry in d4:
            for ln in entry["en"].split("\n"):
                px = sum(widths[ord(c) - 0x20] if 0x20 <= ord(c) <= 0x7E else 12 for c in ln)
                self.assertLessEqual(px, 224, f"{entry['id']} line too wide ({px}px): {ln!r}")


class TestTranslationsAssetsAndRomGuard(unittest.TestCase):
    def test_translations_and_bounds(self):
        d4, d5, d6 = bvf.validate_translations()
        self.assertEqual(len(d4), 391)
        self.assertEqual(len(d5), 548)
        self.assertEqual(len(d6["tournaments"]) + len(d6["endroll"]) + len(d6["stats"]), 150)
        for entry in d4:
            self.assertNotIn("<FF:06>", entry["en"], entry["id"])
            self.assertNotIn("<FF:06>", entry["jp"], entry["id"])
            self.assertIsInstance(patch_vwf.encode_ovl04_string(entry["en"]), bytes)

        with open(os.path.join(TRANS, "banner.json"), "r", encoding="utf-8") as f:
            banner = json.load(f)
        self.assertEqual(len(banner), 6)
        for slot in banner:
            self.assertLessEqual(len(slot["en"].encode("utf-16le")), 0xFE)

        u5 = {e["jp"]: e["en"] for e in d5}
        with open(os.path.join(TRANS, "ovl05_slots.json"), "r", encoding="utf-8") as f:
            slots = json.load(f)
        for slot in slots:
            self.assertIn(slot["jp"], u5)
        for entry in d5:
            self.assertLess(len(patch_vwf.encode_ascii_with_controls(entry["en"])), 0x50)

        fmt_re = re.compile(r"%[-+0 #]*\d*(?:\.\d+)?[a-zA-Z%]")
        for entry in d6["tournaments"]:
            self.assertLess(len(patch_vwf.encode_ascii_with_controls(entry["en"])), 0x28)
        for entry in d6["endroll"]:
            self.assertLess(len(patch_vwf.encode_ascii_with_controls(entry["en"])), 0x20)
        for entry in d6["stats"]:
            self.assertLessEqual(len(patch_vwf.encode_ascii_with_controls(entry["en"])), entry["max_bytes"])
            self.assertEqual(fmt_re.findall(entry["jp"]), fmt_re.findall(entry["en"]))

    def test_bundled_fonts_present(self):
        for fn in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "LICENSE"):
            p = os.path.join(FONT_DIR, fn)
            self.assertTrue(os.path.isfile(p), f"Missing bundled asset: {p}")
            self.assertGreater(os.path.getsize(p), 0)

    def test_validate_source_rom_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            extract_rom.validate_source_rom(b"x" * 16)
        with self.assertRaises(ValueError):
            extract_rom.validate_source_rom(bytes(extract_rom.EXPECTED_ROM_SIZE))


if __name__ == "__main__":
    unittest.main()
