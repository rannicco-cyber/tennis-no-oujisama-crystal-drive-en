"""Shared NARC / N2BG / RGB555 binary container utilities for production graphics scripts."""
import struct
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "pydeps"))


def rgb555_to_rgba(val, transparent_zero=True):
    r = (val & 0x1F) * 255 // 31
    g = ((val >> 5) & 0x1F) * 255 // 31
    b = ((val >> 10) & 0x1F) * 255 // 31
    return (r, g, b, 0 if transparent_zero else 255)


def validate_narc(data, orig_narc=None):
    """Validate NARC container structure for NitroSDK NNS_FndMountArchive compatibility."""
    if len(data) < 16:
        raise ValueError(f"NARC too short: {len(data)} bytes")
    magic, bom, ver, fsz, hsz, nblk = struct.unpack_from("<4sHHIHH", data, 0)
    if magic != b"NARC":
        raise ValueError(f"Invalid NARC magic: {magic!r}")
    if bom != 0xFFFE:
        raise ValueError(f"Invalid NARC BOM: 0x{bom:04X} (expected 0xFFFE)")
    if ver != 0x0100:
        raise ValueError(f"Invalid NARC version: 0x{ver:04X} (expected 0x0100)")
    if fsz != len(data):
        raise ValueError(f"NARC header file size mismatch: header={fsz}, actual={len(data)}")
    if hsz != 16:
        raise ValueError(f"Invalid NARC header size: {hsz} (expected 16)")
    if nblk != 3:
        raise ValueError(f"Invalid NARC block count: {nblk} (expected 3)")

    if len(data) < 0x1C:
        raise ValueError("NARC truncated in BTAF header")
    btaf_magic, btaf_sz, nfiles, btaf_res = struct.unpack_from("<4sIHH", data, 0x10)
    if btaf_magic != b"BTAF":
        raise ValueError(f"Invalid BTAF magic: {btaf_magic!r}")
    if btaf_sz != 12 + nfiles * 8:
        raise ValueError(f"Invalid BTAF size: {btaf_sz} (expected {12 + nfiles * 8} for {nfiles} files)")
    if btaf_res != 0:
        raise ValueError(f"Invalid BTAF reserved field: 0x{btaf_res:04X} (expected 0)")

    bt_off = 0x10 + btaf_sz
    if bt_off + 8 > len(data):
        raise ValueError("NARC truncated in BTNF header")
    btnf_magic, btnf_sz = struct.unpack_from("<4sI", data, bt_off)
    if btnf_magic != b"BTNF":
        raise ValueError(f"Invalid BTNF magic: {btnf_magic!r}")
    if btnf_sz < 16 or bt_off + btnf_sz > len(data):
        raise ValueError(f"Invalid BTNF size: {btnf_sz}")

    gm_off = bt_off + btnf_sz
    if gm_off + 8 > len(data):
        raise ValueError("NARC truncated in GMIF header")
    gmif_magic, gmif_sz = struct.unpack_from("<4sI", data, gm_off)
    if gmif_magic != b"GMIF":
        raise ValueError(f"Invalid GMIF magic: {gmif_magic!r}")
    if gmif_sz < 8 or 16 + btaf_sz + btnf_sz + gmif_sz != len(data):
        raise ValueError(
            f"NARC total size mismatch: 16+{btaf_sz}+{btnf_sz}+{gmif_sz} != {len(data)}"
        )

    body_len = gmif_sz - 8
    prev_e = 0
    for i in range(nfiles):
        fs, fe = struct.unpack_from("<II", data, 0x1C + i * 8)
        if not (0 <= fs <= fe <= body_len):
            raise ValueError(f"BTAF entry {i} out of bounds: {fs}..{fe} (GMIF body={body_len})")
        if fs < prev_e:
            raise ValueError(f"BTAF entry {i} overlaps/decreases: start={fs} < prev_end={prev_e}")
        prev_e = fe

    if orig_narc is not None:
        validate_narc(orig_narc)
        orig_btaf_sz, orig_nfiles = struct.unpack_from("<IH", orig_narc, 0x14)
        if nfiles != orig_nfiles:
            raise ValueError(f"NARC file count mismatch vs original: {nfiles} != {orig_nfiles}")
        orig_bt_off = 0x10 + orig_btaf_sz
        orig_bt_sz = struct.unpack_from("<I", orig_narc, orig_bt_off + 4)[0]
        if data[bt_off : bt_off + btnf_sz] != orig_narc[orig_bt_off : orig_bt_off + orig_bt_sz]:
            raise ValueError("NARC BTNF chunk does not match original byte-for-byte")


def parse_narc(data):
    validate_narc(data)
    btaf_sz = struct.unpack_from("<I", data, 0x14)[0]
    nfiles = struct.unpack_from("<H", data, 0x18)[0]
    bt_off = 0x10 + btaf_sz
    btnt_sz = struct.unpack_from("<I", data, bt_off + 4)[0]
    gmif_off = bt_off + btnt_sz + 8
    out = []
    for i in range(nfiles):
        fs, fe = struct.unpack_from("<II", data, 0x1C + i * 8)
        out.append(data[gmif_off + fs : gmif_off + fe])
    return out


def pack_narc(subfiles, orig_narc=None):
    """Build valid NARC archive from a list of byte buffers (4-byte aligned)."""
    nfiles = len(subfiles)
    btaf = bytearray(12 + nfiles * 8)
    struct.pack_into("<4sIHH", btaf, 0, b"BTAF", len(btaf), nfiles, 0)
    gmif_body = bytearray()
    for i, sf in enumerate(subfiles):
        start = len(gmif_body)
        gmif_body.extend(sf)
        end = len(gmif_body)
        while len(gmif_body) % 4 != 0:
            gmif_body.append(0xFF)
        struct.pack_into("<II", btaf, 12 + i * 8, start, end)
    if orig_narc is not None:
        orig_btaf_sz = struct.unpack_from("<I", orig_narc, 0x14)[0]
        orig_nfiles = struct.unpack_from("<H", orig_narc, 0x18)[0]
        if orig_nfiles != nfiles:
            raise ValueError(f"Subfile count mismatch: got {nfiles}, original has {orig_nfiles}")
        bt_off = 0x10 + orig_btaf_sz
        if orig_narc[bt_off : bt_off + 4] != b"BTNF":
            raise ValueError(f"Original NARC missing BTNF chunk at 0x{bt_off:X}")
        bt_sz = struct.unpack_from("<I", orig_narc, bt_off + 4)[0]
        btnf = orig_narc[bt_off : bt_off + bt_sz]
    else:
        btnf = struct.pack("<4sIIHH", b"BTNF", 16, 8, 0, 1)
    gmif = bytearray(8)
    gmif.extend(gmif_body)
    struct.pack_into("<4sI", gmif, 0, b"GMIF", len(gmif))
    total = 16 + len(btaf) + len(btnf) + len(gmif)
    hdr = struct.pack("<4sHHIHH", b"NARC", 0xFFFE, 0x0100, total, 16, 3)
    return hdr + bytes(btaf) + btnf + bytes(gmif)


def decode_n2bg(data, is_8bpp=None):
    """Decode Konami N2BG image -> (PIL RGBA Image, metadata dict)."""
    from PIL import Image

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


def lz10_decompress(src):
    """Decompress Nintendo DS Type-0x10 LZ77 (LZ10) data."""
    if len(src) < 4:
        raise ValueError(f"LZ10 stream too short: {len(src)} bytes")
    if src[0] != 0x10:
        raise ValueError(f"Invalid LZ10 signature: 0x{src[0]:02X} (expected 0x10)")
    dlen = src[1] | (src[2] << 8) | (src[3] << 16)
    out = bytearray()
    pos = 4
    while len(out) < dlen:
        if pos >= len(src):
            raise ValueError(f"Truncated LZ10 flag byte at offset 0x{pos:X} ({len(out)}/{dlen})")
        flags = src[pos]
        pos += 1
        for bit in range(8):
            if len(out) >= dlen:
                break
            if flags & (0x80 >> bit):
                if pos + 2 > len(src):
                    raise ValueError(f"Truncated LZ10 back-reference at offset 0x{pos:X}")
                b1 = src[pos]
                b2 = src[pos + 1]
                pos += 2
                disp = (((b1 & 0x0F) << 8) | b2) + 1
                length = (b1 >> 4) + 3
                if disp > len(out):
                    raise ValueError(
                        f"Invalid LZ10 displacement {disp} > output length {len(out)}"
                    )
                for _ in range(length):
                    out.append(out[-disp])
            else:
                if pos >= len(src):
                    raise ValueError(f"Truncated LZ10 literal at offset 0x{pos:X}")
                out.append(src[pos])
                pos += 1
    if len(out) != dlen:
        raise ValueError(f"LZ10 decompressed length mismatch: got {len(out)}, expected {dlen}")
    return bytes(out)


def lz10_compress(raw):
    """VRAM-safe (disp >= 2) hash-chain NDS Type-0x10 LZ77 (LZ10) compressor."""
    n = len(raw)
    if n >= (1 << 24):
        raise ValueError(f"Input too large for LZ10 24-bit header: {n} bytes")
    out = bytearray(struct.pack("<I", 0x10 | (n << 8)))
    if n == 0:
        return bytes(out)

    head = {}
    prev = [-1] * n
    pos = 0
    max_chain = 64

    def insert_pos(i):
        if i + 3 <= n:
            key = (raw[i] << 16) | (raw[i + 1] << 8) | raw[i + 2]
            prev[i] = head.get(key, -1)
            head[key] = i

    while pos < n:
        flag_idx = len(out)
        out.append(0)
        flags = 0
        for bit in range(8):
            if pos >= n:
                break
            best_len = 0
            best_disp = 0
            if pos + 3 <= n:
                key = (raw[pos] << 16) | (raw[pos + 1] << 8) | raw[pos + 2]
                cand = head.get(key, -1)
                steps = 0
                min_cand = max(0, pos - 4096)
                limit = min(18, n - pos)
                while cand >= min_cand and steps < max_chain:
                    disp = pos - cand
                    # VRAM-safe: NDS VRAM 16-bit write limitation requires disp >= 2
                    if disp >= 2:
                        ml = 0
                        while ml < limit and raw[cand + ml] == raw[pos + ml]:
                            ml += 1
                        if ml > best_len:
                            best_len = ml
                            best_disp = disp
                            if ml == limit:
                                break
                    cand = prev[cand]
                    steps += 1

            if best_len >= 3:
                flags |= (0x80 >> bit)
                enc_len = best_len - 3
                enc_disp = best_disp - 1
                out.append((enc_len << 4) | ((enc_disp >> 8) & 0x0F))
                out.append(enc_disp & 0xFF)
                for k in range(best_len):
                    insert_pos(pos + k)
                pos += best_len
            else:
                out.append(raw[pos])
                insert_pos(pos)
                pos += 1
        out[flag_idx] = flags

    return bytes(out)
