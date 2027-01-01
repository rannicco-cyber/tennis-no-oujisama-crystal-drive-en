"""ROM-independent CI tests for all 6 Shop & Underground graphics translators."""
from collections import Counter
import os
import struct
import sys
import tempfile
import unittest

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))

from narc_utils import pack_narc, parse_narc, rgb555_to_rgba, validate_narc
from translate_menus import CHAR_NAME_GROUPS
import translate_shop_gfx as tsg


def _wrap_tpnn(payload):
    total = 24 + len(payload)
    return struct.pack("<4sHHII4sI", b"TPNN", 0xFFFE, 0, total, 0x00010010, b"TPDB", 8) + payload


def _make_pal_raw(rgb_list):
    out = bytearray()
    for r, g, b in rgb_list:
        val = ((r >> 3) & 0x1F) | (((g >> 3) & 0x1F) << 5) | (((b >> 3) & 0x1F) << 10)
        out.extend(struct.pack("<H", val))
    return bytes(out)


def _write_btn_32x32(buf, byte_off, fill_idx, corner_idx):
    grid = [[fill_idx] * 32 for _ in range(32)]
    for i in range(32):
        grid[0][i] = 5
        grid[1][i] = 5
        grid[30][i] = 5
        grid[31][i] = 5
        grid[i][0] = 5
        grid[i][1] = 5
        grid[i][30] = 5
        grid[i][31] = 5
    for x, y in ((0, 0), (31, 0), (0, 31), (31, 31)):
        grid[y][x] = 3
    for x, y in ((2, 2), (29, 2), (2, 29), (29, 29)):
        grid[y][x] = corner_idx
    # Dummy JP text strokes inside button interior
    for y in range(12, 20):
        for x in range(10, 22, 3):
            grid[y][x] = 5
    tsg._encode_4bpp_grid(grid, buf, byte_off, 32, 32)


def _make_shop_common_obj_narc():
    pal16 = [
        (255, 0, 255), (0, 255, 0), (189, 131, 82), (222, 148, 82),
        (0, 255, 0), (255, 255, 255), (156, 8, 16), (222, 41, 41),
        (246, 74, 82), (246, 115, 123), (255, 197, 197), (0, 115, 164),
        (32, 148, 197), (49, 180, 230), (98, 205, 246), (197, 230, 246),
    ]
    subs = []
    for g in range(5):
        if g == 1:
            tiles = bytearray(bytes(((i * 7 + 3) & 0xFF) for i in range(0x2500)))
            _write_btn_32x32(tiles, 0x1400, fill_idx=11, corner_idx=13)
            _write_btn_32x32(tiles, 0x1600, fill_idx=6, corner_idx=8)
            subs.extend([
                _wrap_tpnn(bytes(660)),
                _wrap_tpnn(bytes(tiles)),
                _wrap_tpnn(_make_pal_raw(pal16)),
                _wrap_tpnn(_make_pal_raw(pal16 + pal16)),
            ])
        else:
            subs.extend([
                _wrap_tpnn(bytes(40)),
                _wrap_tpnn(bytes(0x200)),
                _wrap_tpnn(_make_pal_raw(pal16)),
                _wrap_tpnn(b""),
            ])
    return pack_narc(subs)


def _make_shop_under_common_obj_narc():
    pal_g0 = [
        (255, 0, 255), (0, 0, 0), (115, 115, 115), (156, 156, 156),
        (164, 164, 164), (205, 205, 205), (255, 255, 255), (0, 74, 123),
        (90, 148, 255), (131, 213, 246), (156, 8, 16), (238, 24, 32),
        (246, 148, 123), (164, 98, 8), (246, 148, 32), (255, 213, 0),
    ]
    pal_g1 = [
        (255, 0, 255), (0, 0, 0), (139, 139, 139), (172, 164, 156),
        (189, 131, 82), (255, 255, 255), (156, 8, 16), (222, 41, 41),
        (246, 74, 82), (246, 115, 123), (255, 197, 197), (0, 115, 164),
        (32, 148, 197), (49, 180, 230), (98, 205, 246), (197, 230, 246),
    ]
    pal_g2 = [
        (255, 0, 255), (0, 0, 0), (32, 32, 32), (65, 65, 65),
        (98, 98, 98), (131, 131, 131), (172, 172, 172), (189, 189, 189),
        (205, 205, 205), (230, 230, 230), (255, 255, 255), (255, 131, 0),
        (74, 115, 205), (139, 172, 238), (32, 180, 148), (98, 230, 197),
    ]
    subs = []
    for g in range(9):
        if g == 0:
            t0 = bytearray(0x1D00)
            e00 = [[0] * 64 for _ in range(64)]
            # Lower rounded border curves (untouched sentinel) + dummy label rows
            for x in range(4, 64):
                e00[31][x] = 6
                e00[59][x] = 6
            for y in range(19, 31):
                e00[y][1] = 6
            for y in range(47, 59):
                e00[y][1] = 6
            for x in range(2, 42):
                e00[14][x] = 6
                e00[42][x] = 6
            tsg._encode_4bpp_grid(e00, t0, 0x0000, 64, 64)

            e01 = [[0] * 64 for _ in range(64)]
            for x in range(4, 64):
                e01[23][x] = 6
            for y in range(12, 23):
                e01[y][1] = 6
            for x in range(2, 42):
                e01[7][x] = 6
            tsg._encode_4bpp_grid(e01, t0, 0x0800, 64, 64)
            subs.extend([
                _wrap_tpnn(bytes(400)),
                _wrap_tpnn(bytes(t0)),
                _wrap_tpnn(_make_pal_raw(pal_g0)),
                _wrap_tpnn(b""),
            ])
        elif g == 1:
            t1 = bytearray(0x1900)
            _write_btn_32x32(t1, 0x0000, fill_idx=11, corner_idx=13)
            _write_btn_32x32(t1, 0x0200, fill_idx=6, corner_idx=8)
            _write_btn_32x32(t1, 0x0400, fill_idx=11, corner_idx=13)
            _write_btn_32x32(t1, 0x0600, fill_idx=6, corner_idx=8)
            subs.extend([
                _wrap_tpnn(bytes(440)),
                _wrap_tpnn(bytes(t1)),
                _wrap_tpnn(_make_pal_raw(pal_g1)),
                _wrap_tpnn(_make_pal_raw(pal_g1 + pal_g1)),
            ])
        elif g == 2:
            t2 = bytearray(0x1200)
            # Populate digits 0..9 (0x0800..0x11FF) with recognizable sentinel bytes
            for idx in range(0x0800, 0x1200):
                t2[idx] = 0xA1 if (idx % 3 == 0) else 0x00
            subs.extend([
                _wrap_tpnn(bytes(300)),
                _wrap_tpnn(bytes(t2)),
                _wrap_tpnn(_make_pal_raw(pal_g2)),
                _wrap_tpnn(b""),
            ])
        else:
            subs.extend([
                _wrap_tpnn(bytes(60)),
                _wrap_tpnn(bytes(0x200)),
                _wrap_tpnn(_make_pal_raw(pal_g0)),
                _wrap_tpnn(b""),
            ])
    return pack_narc(subs)


def _make_shop_name_obj_narc():
    pal_name = [(0, 172, 238), (0, 0, 0), (123, 123, 123), (197, 197, 197), (255, 255, 255)]
    pal_name.extend([(255, 0, 255)] * (16 - len(pal_name)))
    subs = []
    for _, names in CHAR_NAME_GROUPS:
        subs.extend([
            _wrap_tpnn(bytes(len(names) * 40)),
            _wrap_tpnn(bytes(len(names) * 0x200)),
            _wrap_tpnn(_make_pal_raw(pal_name)),
            _wrap_tpnn(b""),
        ])
    return pack_narc(subs)


def _make_8bpp_palette():
    pal = [(0, 0, 0)]
    for i in range(1, 255):
        v = min(255, i)
        if i == 1:
            pal.append((82, 88, 76))  # steel plate tone
        elif i == 2:
            pal.append((42, 42, 36))  # dark fence / border / shadow
        elif i == 3:
            pal.append((196, 40, 32))  # red header sentinel
        else:
            pal.append((v, v, v))
    pal.append((246, 246, 246))  # white text at index 255
    return pal


def _pack_8bpp_grid(indices_2d, pal_rgb, shared_pair=None):
    wt, ht = 32, 24
    tiles = bytearray()
    scr = bytearray(wt * ht * 2)
    for ty in range(ht):
        for tx in range(wt):
            tb = bytearray(64)
            for r in range(8):
                for c in range(8):
                    tb[r * 8 + c] = indices_2d[ty * 8 + r][tx * 8 + c]
            ti = ty * wt + tx
            tiles.extend(tb)
            struct.pack_into("<H", scr, ti * 2, ti)
    if shared_pair is not None:
        (src_tx, src_ty), (dst_tx, dst_ty) = shared_pair
        src_ti = src_ty * wt + src_tx
        dst_ti = dst_ty * wt + dst_tx
        # Point dst cell at the exact same tile index as src cell
        struct.pack_into("<H", scr, dst_ti * 2, src_ti)
    return pack_narc([bytes(tiles), bytes(scr), _make_pal_raw(pal_rgb)])


def _decode_8bpp_narc_pixels(narc_bytes):
    tiles, scr, pal_raw = parse_narc(narc_bytes)
    pal = [rgb555_to_rgba(struct.unpack_from("<H", pal_raw, i * 2)[0], False)[:3] for i in range(len(pal_raw) // 2)]
    px = [[(0, 0, 0)] * 256 for _ in range(192)]
    for i in range(32 * 24):
        e = struct.unpack_from("<H", scr, i * 2)[0]
        ti = e & 0x3FF
        hf, vf = bool(e & 0x400), bool(e & 0x800)
        tx, ty = (i % 32) * 8, (i // 32) * 8
        for r in range(8):
            sr = 7 - r if vf else r
            for c in range(8):
                sc = 7 - c if hf else c
                px[ty + r][tx + c] = pal[tiles[ti * 64 + sr * 8 + sc]]
    return tiles, scr, px


def _make_ut_bg02_narc(shared_tile=False):
    pal = _make_8bpp_palette()
    idx = [[2] * 256 for _ in range(192)]
    # Distinct header sentinel at y < 38
    for y in range(8, 30):
        for x in range(80, 176):
            idx[y][x] = 3
    # Steel plate interior
    for y in range(35, 180):
        for x in range(20, 236):
            idx[y][x] = 1
    # Dummy bright JP text bars inside (28..220, 44..160)
    for y in (46, 47, 60, 61, 74, 75, 98, 99, 112, 113, 136, 137, 150, 151):
        for x in range(30, 210, 4):
            idx[y][x] = 255
            idx[y][x + 1] = 255
    pair = ((0, 0), (4, 6)) if shared_tile else None
    if shared_tile:
        # Make cell (0,0) and cell (4,6) share an identical initial tile (steel tone)
        for r in range(8):
            for c in range(8):
                idx[r][c] = 1
                idx[48 + r][32 + c] = 1
        # Put a bright pixel in (4,6) so translate_ut_bg02 definitely rewrites it
        idx[48][32] = 255
    return _pack_8bpp_grid(idx, pal, shared_pair=pair)


def _make_ut_bg03_narc():
    pal = _make_8bpp_palette()
    idx = [[0] * 256 for _ in range(192)]
    # Left diagram sentinel (x <= 104)
    for y in range(20, 168):
        idx[y][104] = 255
        idx[y][16] = 3
    # Bottom gray fade ramp
    for y in range(160, 192):
        gray = min(110, (y - 160) * 4)
        for x in range(256):
            idx[y][x] = gray
    # Right-side dummy bright text
    for y in range(28, 170, 14):
        for x in range(112, 200, 3):
            idx[y][x] = 255
    return _pack_8bpp_grid(idx, pal)


def _make_ut_bg04_narc():
    pal = _make_8bpp_palette()
    idx = [[0] * 256 for _ in range(192)]
    # Bottom fade ramp
    for y in range(164, 192):
        gray = min(110, (y - 164) * 4)
        for x in range(256):
            idx[y][x] = gray
    # Dummy JP text in x=104..152, y=128..151
    for y in (130, 131, 146, 147):
        for x in range(104, 152, 2):
            idx[y][x] = 255
    return _pack_8bpp_grid(idx, pal)


class TestShopGraphicsCI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.shop_fs = os.path.join(self._tmp.name, "fs")
        self.shop_out = os.path.join(self._tmp.name, "out")
        self.work_dir = os.path.join(self._tmp.name, "work")
        os.makedirs(self.shop_fs, exist_ok=True)
        os.makedirs(self.shop_out, exist_ok=True)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_src(self, name, blob):
        path = os.path.join(self.shop_fs, name)
        with open(path, "wb") as f:
            f.write(blob)
        return blob

    def test_shop_common_obj_buttons(self):
        orig = self._write_src("shop_common_obj.narc", _make_shop_common_obj_narc())
        tsg.translate_shop_common_obj(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "shop_common_obj.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        osubs, nsubs = parse_narc(orig), parse_narc(out)
        self.assertEqual(len(nsubs), 20)
        self.assertEqual(nsubs[5][:24], osubs[5][:24])
        self.assertEqual(len(nsubs[5]), len(osubs[5]))
        # Untouched sentinel tiles remain byte-identical
        ot, nt = osubs[5][24:], nsubs[5][24:]
        self.assertEqual(nt[:0x1400], ot[:0x1400])
        self.assertEqual(nt[0x1800:], ot[0x1800:])

        for off, allowed, fill in ((0x1400, {3, 5, 11, 13}, 11), (0x1600, {3, 5, 6, 8}, 6)):
            g = tsg._decode_4bpp_grid(nt, off, 32, 32)
            used = {v for row in g for v in row}
            self.assertTrue(used.issubset(allowed), f"Unexpected indices: {used - allowed}")
            self.assertIn(5, {g[y][x] for y in range(6, 26) for x in range(6, 26)})
            self.assertIn(fill, {g[y][x] for y in range(4, 28) for x in range(4, 28)})
            self.assertEqual(g[0][15], 5)
            self.assertEqual(g[31][15], 5)
            self.assertEqual(g[0][0], 3)

    def test_shop_under_common_obj_all_groups(self):
        orig = self._write_src("shop_under_common_obj.narc", _make_shop_under_common_obj_narc())
        tsg.translate_shop_under_common_obj(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "shop_under_common_obj.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        osubs, nsubs = parse_narc(orig), parse_narc(out)
        self.assertEqual(len(nsubs), 36)
        for idx in (1, 5, 9):
            self.assertEqual(nsubs[idx][:24], osubs[idx][:24])
            self.assertEqual(len(nsubs[idx]), len(osubs[idx]))

        # grp 0: lower curves untouched, right horizontal border lines reconnected at x=63
        og0_e00 = tsg._decode_4bpp_grid(osubs[1][24:], 0x0000, 64, 64)
        ng0_e00 = tsg._decode_4bpp_grid(nsubs[1][24:], 0x0000, 64, 64)
        self.assertEqual(ng0_e00[19:32], og0_e00[19:32])
        self.assertEqual(ng0_e00[47:60], og0_e00[47:60])
        self.assertEqual(ng0_e00[16][63], 6)
        self.assertEqual(ng0_e00[44][63], 6)

        og0_e01 = tsg._decode_4bpp_grid(osubs[1][24:], 0x0800, 64, 64)
        ng0_e01 = tsg._decode_4bpp_grid(nsubs[1][24:], 0x0800, 64, 64)
        self.assertEqual(ng0_e01[12:24], og0_e01[12:24])
        self.assertEqual(ng0_e01[8][63], 6)

        # grp 1: all 4 YES/NO buttons valid & bordered
        nt1 = nsubs[5][24:]
        for off, allowed in ((0x0000, {3, 5, 11, 13}), (0x0200, {3, 5, 6, 8}), (0x0400, {3, 5, 11, 13}), (0x0600, {3, 5, 6, 8})):
            g = tsg._decode_4bpp_grid(nt1, off, 32, 32)
            self.assertTrue({v for row in g for v in row}.issubset(allowed))
            self.assertIn(5, {g[y][x] for y in range(6, 26) for x in range(6, 26)})

        # grp 2: NO./MATCH populated, native digits 0..9 byte-identical
        ot2, nt2 = osubs[9][24:], nsubs[9][24:]
        for off in (0x0200, 0x0400, 0x0600):
            g = tsg._decode_4bpp_grid(nt2, off, 32, 32)
            vals = {v for row in g for v in row}
            self.assertIn(10, vals)
            self.assertIn(1, vals)
        self.assertEqual(nt2[0x0800:0x1200], ot2[0x0800:0x1200])

    def test_shop_name_obj_all_74_names(self):
        orig = self._write_src("shop_name_obj.narc", _make_shop_name_obj_narc())
        tsg.translate_shop_name_obj(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "shop_name_obj.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        osubs, nsubs = parse_narc(orig), parse_narc(out)
        self.assertEqual(len(nsubs), 44)
        total = 0
        for g, (_, names) in enumerate(CHAR_NAME_GROUPS):
            self.assertEqual(nsubs[g * 4 + 1][:24], osubs[g * 4 + 1][:24])
            self.assertEqual(nsubs[g * 4 + 2], osubs[g * 4 + 2])
            tiles = nsubs[g * 4 + 1][24:]
            for k in range(len(names)):
                left = tsg._decode_4bpp_grid(tiles, k * 0x200, 32, 16)
                right = tsg._decode_4bpp_grid(tiles, k * 0x200 + 0x100, 32, 16)
                full = [left[y] + right[y] for y in range(16)]
                vals = {v for row in full for v in row}
                self.assertIn(4, vals, f"g{g}[{k}] missing white fill")
                self.assertIn(1, vals, f"g{g}[{k}] missing black outline")
                # Nothing rendered outside y=1..12 band
                self.assertFalse(any(full[0]))
                self.assertFalse(any(full[13]) or any(full[14]) or any(full[15]))
                total += 1
        self.assertEqual(total, 74)

    def test_ut_bg02_unique_tiles_inplace(self):
        orig = self._write_src("ut_bg02.narc", _make_ut_bg02_narc(shared_tile=False))
        tsg.translate_ut_bg02(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "ut_bg02.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        ot, os_, opx = _decode_8bpp_narc_pixels(orig)
        nt, ns_, npx = _decode_8bpp_narc_pixels(out)
        self.assertEqual(len(nt) // 64, 768)
        self.assertEqual(ns_, os_)
        # Header and outer border remain identical
        for y in range(38):
            self.assertEqual(npx[y], opx[y])
        # New white text exists inside steel plate
        bright_inside = sum(
            1 for y in range(44, 160) for x in range(28, 220) if sum(npx[y][x]) / 3 > 200
        )
        self.assertGreater(bright_inside, 200)

    def test_ut_bg02_shared_tile_copy_on_write(self):
        orig = self._write_src("ut_bg02.narc", _make_ut_bg02_narc(shared_tile=True))
        _, orig_scr, opx = _decode_8bpp_narc_pixels(orig)
        self.assertEqual(struct.unpack_from("<H", orig_scr, 0)[0] & 0x3FF, 0)
        self.assertEqual(struct.unpack_from("<H", orig_scr, (6 * 32 + 4) * 2)[0] & 0x3FF, 0)

        tsg.translate_ut_bg02(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "ut_bg02.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        nt, ns_, npx = _decode_8bpp_narc_pixels(out)
        ti_00 = struct.unpack_from("<H", ns_, 0)[0] & 0x3FF
        ti_46 = struct.unpack_from("<H", ns_, (6 * 32 + 4) * 2)[0] & 0x3FF
        self.assertEqual(ti_00, 0)
        self.assertGreater(ti_46, 0)
        self.assertLess(ti_46, 1024)
        self.assertGreater(len(nt) // 64, 768)

        # Untouched (0,0) sharing original tile 0 MUST stay pixel-identical
        for r in range(8):
            for c in range(8):
                self.assertEqual(npx[r][c], opx[r][c])
        # Modified (4,6) must differ from untouched (0,0) / its original bright marker
        cell_46_changed = any(npx[48 + r][32 + c] != opx[48 + r][32 + c] for r in range(8) for c in range(8))
        self.assertTrue(cell_46_changed)

    def test_ut_bg03_diagram_and_exit_zone_safe(self):
        orig = self._write_src("ut_bg03.narc", _make_ut_bg03_narc())
        tsg.translate_ut_bg03(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "ut_bg03.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        _, _, opx = _decode_8bpp_narc_pixels(orig)
        nt, _, npx = _decode_8bpp_narc_pixels(out)
        self.assertLess(len(nt) // 64, 1024)
        for y in range(192):
            self.assertEqual(npx[y][:106], opx[y][:106])
        # Zero bright pixels inside EXIT button OAM zone (x=188..255, y=136..191)
        exit_bright = [
            (x, y)
            for y in range(136, 192)
            for x in range(188, 256)
            if sum(npx[y][x]) / 3 > 120
        ]
        self.assertEqual(exit_bright, [])
        right_bright = sum(1 for y in range(20, 170) for x in range(110, 240) if sum(npx[y][x]) / 3 > 200)
        self.assertGreater(right_bright, 150)

    def test_ut_bg04_prompt_and_fade_preserved(self):
        orig = self._write_src("ut_bg04.narc", _make_ut_bg04_narc())
        tsg.translate_ut_bg04(shop_fs=self.shop_fs, shop_out=self.shop_out)
        out = open(os.path.join(self.shop_out, "ut_bg04.narc"), "rb").read()
        validate_narc(out, orig_narc=orig)

        _, _, opx = _decode_8bpp_narc_pixels(orig)
        nt, _, npx = _decode_8bpp_narc_pixels(out)
        self.assertLess(len(nt) // 64, 1024)
        for y in range(164, 192):
            self.assertEqual(npx[y], opx[y])
        prompt_bright = sum(1 for y in range(124, 160) for x in range(60, 196) if sum(npx[y][x]) / 3 > 200)
        self.assertGreater(prompt_bright, 80)

    def test_full_shop_graphics_pipeline_and_previews(self):
        fixtures = {
            "shop_common_obj.narc": _make_shop_common_obj_narc(),
            "shop_under_common_obj.narc": _make_shop_under_common_obj_narc(),
            "shop_name_obj.narc": _make_shop_name_obj_narc(),
            "ut_bg02.narc": _make_ut_bg02_narc(shared_tile=False),
            "ut_bg03.narc": _make_ut_bg03_narc(),
            "ut_bg04.narc": _make_ut_bg04_narc(),
        }
        for name, blob in fixtures.items():
            self._write_src(name, blob)

        tsg.translate_all_shop_extra_gfx(shop_fs=self.shop_fs, shop_out=self.shop_out, work_dir=self.work_dir)
        for name, orig in fixtures.items():
            out_path = os.path.join(self.shop_out, name)
            self.assertTrue(os.path.isfile(out_path), f"Missing output {name}")
            validate_narc(open(out_path, "rb").read(), orig_narc=orig)

        for preview in ("gfx_en_shop_oam_preview.png", "gfx_en_shop_ut_preview.png"):
            pp = os.path.join(self.work_dir, preview)
            self.assertTrue(os.path.isfile(pp), f"Missing preview {preview}")
            with Image.open(pp) as im:
                self.assertGreater(im.width, 0)
                self.assertGreater(im.height, 0)

    @unittest.skipUnless(
        os.path.isfile(os.path.join(WORK, "fs", "data", "shop", "ut_bg02.narc"))
        and os.path.isfile(os.path.join(WORK, "gfx_en_packed", "shop", "ut_bg02.narc")),
        "requires local extracted shop NARCs in work/",
    )
    def test_local_shop_narcs_if_extracted(self):
        orig_bg02 = open(os.path.join(WORK, "fs", "data", "shop", "ut_bg02.narc"), "rb").read()
        tiles, scr, _ = parse_narc(orig_bg02)
        entries = [struct.unpack_from("<H", scr, i * 2)[0] for i in range(len(scr) // 2)]
        counts = Counter(e & 0x3FF for e in entries)
        self.assertEqual(len(tiles) // 64, 768)
        self.assertEqual(len(counts), 768)
        self.assertTrue(all(v == 1 for v in counts.values()))
        self.assertEqual(sum(1 for e in entries if e & 0x0C00), 0)

        for name in (
            "shop_common_obj.narc",
            "shop_under_common_obj.narc",
            "shop_name_obj.narc",
            "ut_bg02.narc",
            "ut_bg03.narc",
            "ut_bg04.narc",
        ):
            orig = open(os.path.join(WORK, "fs", "data", "shop", name), "rb").read()
            packed = open(os.path.join(WORK, "gfx_en_packed", "shop", name), "rb").read()
            validate_narc(packed, orig_narc=orig)


if __name__ == "__main__":
    unittest.main()
