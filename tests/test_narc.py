"""Dedicated regression tests for NARC parsing, packing, validation, and boundaries."""
import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
sys.path.insert(0, os.path.join(ROOT, "tools", "graphics"))

from narc_utils import lz10_compress, lz10_decompress, pack_narc, parse_narc, validate_narc

REAL_NARCS = [
    "data/title/title.narc",
    "data/wlink/wlink.narc",
    "data/shop/BUY.narc",
    "data/shop/EXIT.narc",
    "data/shop/OK.narc",
    "data/shop/WC.narc",
    "data/shop/YES.narc",
]


def make_fixture_narc(named_files):
    """Build a valid synthetic NitroSDK NARC with a populated BTNF filename table."""
    nfiles = len(named_files)
    btaf = bytearray(12 + nfiles * 8)
    struct.pack_into("<4sIHH", btaf, 0, b"BTAF", len(btaf), nfiles, 0)

    btnf_body = bytearray(struct.pack("<IHH", 8, 0, 1))
    for name, _ in named_files:
        raw_name = name.encode("ascii")
        btnf_body.append(len(raw_name))
        btnf_body.extend(raw_name)
    btnf_body.append(0)
    while len(btnf_body) % 4 != 0:
        btnf_body.append(0xFF)
    btnf = struct.pack("<4sI", b"BTNF", 8 + len(btnf_body)) + bytes(btnf_body)

    gmif_body = bytearray()
    for i, (_, payload) in enumerate(named_files):
        start = len(gmif_body)
        gmif_body.extend(payload)
        end = len(gmif_body)
        while len(gmif_body) % 4 != 0:
            gmif_body.append(0xFF)
        struct.pack_into("<II", btaf, 12 + i * 8, start, end)
    gmif = struct.pack("<4sI", b"GMIF", 8 + len(gmif_body)) + bytes(gmif_body)

    total = 16 + len(btaf) + len(btnf) + len(gmif)
    hdr = struct.pack("<4sHHIHH", b"NARC", 0xFFFE, 0x0100, total, 16, 3)
    return hdr + bytes(btaf) + btnf + gmif


def get_btnf_chunk(narc_data):
    btaf_sz = struct.unpack_from("<I", narc_data, 0x14)[0]
    bt_off = 0x10 + btaf_sz
    bt_sz = struct.unpack_from("<I", narc_data, bt_off + 4)[0]
    return bt_off, narc_data[bt_off : bt_off + bt_sz]


class TestNarcRegression(unittest.TestCase):
    def setUp(self):
        self.fixture_entries = [
            ("konamilogo.bin", bytes(range(256))),
            ("op_bg01b.bin", b"N2BG" + b"\x11\x22\x33" * 17),   # 55 bytes (unaligned)
            ("maru_c.bin", b"\xAA\x55" * 19 + b"\x7F"),         # 39 bytes (unaligned)
            ("small.bin", b"\x01"),                             # 1 byte (unaligned)
        ]
        self.fixture = make_fixture_narc(self.fixture_entries)

    def test_roundtrip_unchanged_subfiles(self):
        validate_narc(self.fixture)
        extracted = parse_narc(self.fixture)
        self.assertEqual(len(extracted), len(self.fixture_entries))
        for got, (_, expected) in zip(extracted, self.fixture_entries):
            self.assertEqual(got, expected)

        repacked = pack_narc(extracted, orig_narc=self.fixture)
        validate_narc(repacked, orig_narc=self.fixture)
        self.assertEqual(repacked, self.fixture)

        reextracted = parse_narc(repacked)
        self.assertEqual(len(reextracted), len(extracted))
        for after, before in zip(reextracted, extracted):
            self.assertEqual(after, before)

    def test_roundtrip_modified_payloads(self):
        extracted = parse_narc(self.fixture)
        modified = [
            bytes((i * 37) & 0xFF for i in range(13)),   # shorter unaligned
            bytes((i * 13) & 0xFF for i in range(777)),  # longer unaligned
            b"",                                         # empty payload
            extracted[3],                                # unchanged neighbor
        ]

        repacked = pack_narc(modified, orig_narc=self.fixture)
        validate_narc(repacked, orig_narc=self.fixture)
        self.assertEqual(get_btnf_chunk(repacked)[1], get_btnf_chunk(self.fixture)[1])

        reextracted = parse_narc(repacked)
        self.assertEqual(len(reextracted), len(modified))
        for got, exp in zip(reextracted, modified):
            self.assertEqual(got, exp)

    def test_pack_without_orig_narc(self):
        subs = [b"abc", b"", bytes(range(64)), b"\xDE\xAD\xBE\xEF\x01"]
        packed = pack_narc(subs)
        self.assertEqual(struct.unpack_from("<H", packed, 4)[0], 0xFFFE)
        bt_off, btnf = get_btnf_chunk(packed)
        self.assertEqual(packed[bt_off : bt_off + 4], b"BTNF")
        self.assertEqual(len(btnf), 16)
        validate_narc(packed)
        self.assertEqual(parse_narc(packed), subs)

    def test_malformed_headers_and_boundaries(self):
        base = self.fixture
        btaf_sz = struct.unpack_from("<I", base, 0x14)[0]
        bt_off, btnf = get_btnf_chunk(base)
        gm_off = bt_off + len(btnf)
        gm_sz = struct.unpack_from("<I", base, gm_off + 4)[0]
        body_len = gm_sz - 8

        def mutated(edits):
            buf = bytearray(base)
            for off, raw in edits:
                buf[off : off + len(raw)] = raw
            return bytes(buf)

        bad_cases = [
            ("empty", b""),
            ("short_header", base[:8]),
            ("truncated_btaf", base[:0x18]),
            ("truncated_btnf", base[: bt_off + 4]),
            ("truncated_gmif", base[: gm_off + 4]),
            ("bad_narc_magic", mutated([(0, b"XXXX")])),
            ("regressed_bom_feff", mutated([(4, struct.pack("<H", 0xFEFF))])),
            ("bad_version", mutated([(6, struct.pack("<H", 0x0200))])),
            ("bad_total_size", mutated([(8, struct.pack("<I", len(base) + 4))])),
            ("bad_header_size", mutated([(12, struct.pack("<H", 20))])),
            ("bad_block_count", mutated([(14, struct.pack("<H", 2))])),
            ("bad_btaf_magic", mutated([(0x10, b"BTXX")])),
            ("bad_btaf_size", mutated([(0x14, struct.pack("<I", btaf_sz + 8))])),
            ("nonzero_btaf_reserved", mutated([(0x1A, struct.pack("<H", 1))])),
            ("regressed_btnt_magic", mutated([(bt_off, b"BTNT")])),
            ("btnf_too_small", mutated([(bt_off + 4, struct.pack("<I", 12))])),
            ("btnf_past_eof", mutated([(bt_off + 4, struct.pack("<I", len(base) + 16))])),
            ("bad_gmif_magic", mutated([(gm_off, b"GMXX")])),
            ("gmif_too_small", mutated([(gm_off + 4, struct.pack("<I", 4))])),
            ("gmif_size_mismatch", mutated([(gm_off + 4, struct.pack("<I", gm_sz - 4))])),
            ("btaf_end_past_gmif_body", mutated([(0x1C + 3 * 8 + 4, struct.pack("<I", body_len + 1))])),
            ("btaf_start_gt_end", mutated([(0x1C, struct.pack("<II", 20, 10))])),
            ("btaf_overlapping_entries", mutated([(0x1C + 8, struct.pack("<II", 100, 300))])),
        ]

        for label, bad_data in bad_cases:
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    validate_narc(bad_data)
                with self.assertRaises(ValueError):
                    parse_narc(bad_data)

    def test_orig_narc_cross_validation(self):
        extracted = parse_narc(self.fixture)
        with self.assertRaises(ValueError):
            pack_narc(extracted[:-1], orig_narc=self.fixture)

        bt_off, _ = get_btnf_chunk(self.fixture)
        tampered = bytearray(self.fixture)
        # Flip one byte inside the first filename inside BTNF
        tampered[bt_off + 17] ^= 0x01
        with self.assertRaises(ValueError):
            validate_narc(bytes(tampered), orig_narc=self.fixture)

        # File count mismatch vs original
        fewer = pack_narc(extracted[:-1])
        with self.assertRaises(ValueError):
            validate_narc(fewer, orig_narc=self.fixture)

        # Malformed orig_narc raises ValueError cleanly (never struct.error)
        with self.assertRaises(ValueError):
            validate_narc(self.fixture, orig_narc=b"bad")

    @unittest.skipUnless(
        os.path.isfile(os.path.join(WORK, "fs", "data", "title", "title.narc")),
        "requires local extracted ROM in work/fs",
    )
    def test_local_game_narcs_roundtrip_if_extracted(self):
        for rel_path in REAL_NARCS:
            full_path = os.path.join(WORK, "fs", rel_path.replace("/", os.sep))
            with self.subTest(narc=rel_path):
                with open(full_path, "rb") as f:
                    orig = f.read()
                validate_narc(orig)
                subs = parse_narc(orig)

                repacked = pack_narc(subs, orig_narc=orig)
                validate_narc(repacked, orig_narc=orig)
                self.assertEqual(repacked, orig)
                self.assertEqual(parse_narc(repacked), subs)

                modified = list(subs)
                modified[0] = bytes((i * 29 + 7) & 0xFF for i in range(len(subs[0]) + 13))
                repacked_mod = pack_narc(modified, orig_narc=orig)
                validate_narc(repacked_mod, orig_narc=orig)
                self.assertEqual(parse_narc(repacked_mod), modified)


class TestLz10Compression(unittest.TestCase):
    def test_lz10_roundtrip_and_vram_safety(self):
        cases = [
            ("empty", b""),
            ("single", b"\x42"),
            ("short", b"ABCDE"),
            ("repetitive_rle", b"\xAA" * 512 + b"\x00" * 1024),
            ("mixed", b"OPTION2005MAP" * 80 + bytes(i & 0xFF for i in range(1024))),
            ("large_64k", (b"CrystalDrive!" * 128 + bytes((i * 73) & 0xFF for i in range(256))) * 34),
        ]
        for label, payload in cases:
            with self.subTest(case=label):
                comp = lz10_compress(payload)
                self.assertEqual(comp[0], 0x10)
                self.assertEqual(lz10_decompress(comp), payload)
                # Walk compressed stream to verify VRAM-safe displacement >= 2
                pos = 4
                out_len = 0
                while out_len < len(payload):
                    flags = comp[pos]
                    pos += 1
                    for bit in range(8):
                        if out_len >= len(payload):
                            break
                        if flags & (0x80 >> bit):
                            b1, b2 = comp[pos], comp[pos + 1]
                            pos += 2
                            disp = (((b1 & 0x0F) << 8) | b2) + 1
                            length = (b1 >> 4) + 3
                            self.assertGreaterEqual(disp, 2, "LZ10 emitted VRAM-unsafe disp=1")
                            out_len += length
                        else:
                            pos += 1
                            out_len += 1

    def test_lz10_rejects_malformed_streams(self):
        bad_cases = [
            ("empty", b""),
            ("short_header", b"\x10\x01\x00"),
            ("bad_sig", b"\x11\x00\x00\x00"),
            ("truncated_flag", b"\x10\x04\x00\x00"),
            ("truncated_literal", b"\x10\x04\x00\x00\x00\x41"),
            ("truncated_backref", b"\x10\x04\x00\x00\x80\x00"),
            ("disp_past_start", b"\x10\x05\x00\x00\x40\x41\x00\x02"),
        ]
        for label, bad in bad_cases:
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    lz10_decompress(bad)


if __name__ == "__main__":
    unittest.main()
