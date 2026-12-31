"""Shared NARC / N2BG / RGB555 binary container utilities for production graphics scripts."""
import struct
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))
from PIL import Image


def rgb555_to_rgba(val, transparent_zero=True):
    r = (val & 0x1F) * 255 // 31
    g = ((val >> 5) & 0x1F) * 255 // 31
    b = ((val >> 10) & 0x1F) * 255 // 31
    return (r, g, b, 0 if transparent_zero else 255)


def parse_narc(data):
    assert data[:4] == b"NARC", "Not a valid NARC archive"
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


def pack_narc(subfiles):
    """Build valid NARC archive from a list of byte buffers (4-byte aligned)."""
    nfiles = len(subfiles)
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
    btnt = struct.pack("<4sIIHH", b"BTNT", 16, 8, 0, 1)
    gmif = bytearray(8)
    gmif.extend(gmif_body)
    struct.pack_into("<4sI", gmif, 0, b"GMIF", len(gmif))
    total = 16 + len(btaf) + len(btnt) + len(gmif)
    hdr = struct.pack("<4sHHIHH", b"NARC", 0xFEFF, 0x0100, total, 16, 3)
    return hdr + bytes(btaf) + btnt + bytes(gmif)


def decode_n2bg(data, is_8bpp=None):
    """Decode Konami N2BG image -> (PIL RGBA Image, metadata dict)."""
    assert data[:4] == b"N2BG", "Not a valid N2BG block"
    pal_off, pal_len, tile_off, tile_len, map_off, map_len = struct.unpack_from("<IIIIII", data, 4)
    pal_raw = data[pal_off : pal_off + pal_len]
    tiles = data[tile_off : tile_off + tile_len]
    scr = data[map_off : map_off + map_len]

    num_entries = map_len // 2
    max_t = max((struct.unpack_from("<H", scr, i * 2)[0] & 0x3FF) for i in range(num_entries)) if num_entries else 0
    if is_8bpp is None:
        is_8bpp = tile_len >= (max_t + 1) * 64 and pal_len >= 0x200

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
                    if 0 < ci < len(pal):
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
