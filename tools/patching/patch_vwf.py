"""ARM32 VWF (+ OVL_05 marquee) assembler and patcher for OVL_04, OVL_05, OVL_06."""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
RAM_OVL = 0x0204C7C0

# Overlay BSS-safe append addresses (orig_ram_sz + bss_sz aligned to 0x10)
OVL_LAYOUT = {
    4: {"orig_len": 0x1C8E0, "bss_sz": 0x20,  "free_off": 0x1C900},
    5: {"orig_len": 0x7CF80, "bss_sz": 0x100, "free_off": 0x7D080},
    6: {"orig_len": 0x2B680, "bss_sz": 0x40,  "free_off": 0x2B6C0},
}

# ---- Minimal verified ARM32 encoder ----
AL = 0xE
EQ, NE, CS, CC, MI, PL, HI, LS, GE, LT, GT, LE = 0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13


def enc_imm12(val):
    for rot in range(16):
        r = rot * 2
        v = ((val << r) | (val >> (32 - r))) & 0xFFFFFFFF if r else val
        if v <= 0xFF:
            return (rot << 8) | v
    raise ValueError(f"Cannot encode ARM imm12: 0x{val:X}")


def _b(cond, link, cur_addr, target_addr):
    diff = target_addr - (cur_addr + 8)
    assert diff % 4 == 0, f"Unaligned branch {hex(cur_addr)} -> {hex(target_addr)}"
    imm24 = (diff >> 2) & 0xFFFFFF
    return (cond << 28) | (0x0B000000 if link else 0x0A000000) | imm24


def dp_imm(op, rd, rn, imm, s=0, cond=AL):
    return (cond << 28) | (1 << 25) | (op << 21) | (s << 20) | (rn << 16) | (rd << 12) | enc_imm12(imm)


def dp_reg(op, rd, rn, rm, sh_t=0, sh_imm=0, s=0, cond=AL):
    return (cond << 28) | (op << 21) | (s << 20) | (rn << 16) | (rd << 12) | (sh_imm << 7) | (sh_t << 5) | rm


def mov_imm(rd, imm, cond=AL): return dp_imm(0xD, rd, 0, imm, cond=cond)
def mvn_imm(rd, imm, cond=AL): return dp_imm(0xF, rd, 0, imm, cond=cond)
def add_imm(rd, rn, imm, cond=AL): return dp_imm(0x4, rd, rn, imm, cond=cond)
def sub_imm(rd, rn, imm, cond=AL): return dp_imm(0x2, rd, rn, imm, cond=cond)
def and_imm(rd, rn, imm, cond=AL): return dp_imm(0x0, rd, rn, imm, cond=cond)
def orr_imm(rd, rn, imm, cond=AL): return dp_imm(0xC, rd, rn, imm, cond=cond)
def cmp_imm(rn, imm, cond=AL): return dp_imm(0xA, 0, rn, imm, s=1, cond=cond)
def mov_reg(rd, rm, sh_t=0, sh_imm=0, cond=AL): return dp_reg(0xD, rd, 0, rm, sh_t, sh_imm, cond=cond)
def add_reg(rd, rn, rm, sh_t=0, sh_imm=0, cond=AL): return dp_reg(0x4, rd, rn, rm, sh_t, sh_imm, cond=cond)
def sub_reg(rd, rn, rm, sh_t=0, sh_imm=0, cond=AL): return dp_reg(0x2, rd, rn, rm, sh_t, sh_imm, cond=cond)
def orr_reg(rd, rn, rm, sh_t=0, sh_imm=0, cond=AL): return dp_reg(0xC, rd, rn, rm, sh_t, sh_imm, cond=cond)
def and_reg(rd, rn, rm, sh_t=0, sh_imm=0, cond=AL): return dp_reg(0x0, rd, rn, rm, sh_t, sh_imm, cond=cond)
def cmp_reg(rn, rm, cond=AL): return dp_reg(0xA, 0, rn, rm, s=1, cond=cond)
def tst_imm(rn, imm, cond=AL): return dp_imm(0x8, 0, rn, imm, s=1, cond=cond)


def ldr_imm(rd, rn, off, byte=0, cond=AL):
    u = 1 if off >= 0 else 0
    return (cond << 28) | 0x05100000 | (u << 23) | (byte << 22) | (rn << 16) | (rd << 12) | (abs(off) & 0xFFF)


def str_imm(rd, rn, off, byte=0, cond=AL):
    u = 1 if off >= 0 else 0
    return (cond << 28) | 0x05000000 | (u << 23) | (byte << 22) | (rn << 16) | (rd << 12) | (abs(off) & 0xFFF)


def ldr_reg(rd, rn, rm, byte=0, sh_imm=0, cond=AL):
    return (cond << 28) | 0x07900000 | (byte << 22) | (rn << 16) | (rd << 12) | (sh_imm << 7) | rm


def str_reg(rd, rn, rm, byte=0, sh_imm=0, cond=AL):
    return (cond << 28) | 0x07800000 | (byte << 22) | (rn << 16) | (rd << 12) | (sh_imm << 7) | rm


def ldrh_imm(rd, rn, off, signed=0, cond=AL):
    u = 1 if off >= 0 else 0
    a = abs(off)
    sh = 0xF0 if signed else 0xB0
    return (cond << 28) | 0x01400000 | (u << 23) | (1 << 20) | (rn << 16) | (rd << 12) | ((a & 0xF0) << 4) | sh | (a & 0xF)


def strh_imm(rd, rn, off, cond=AL):
    u = 1 if off >= 0 else 0
    a = abs(off)
    return (cond << 28) | 0x01400000 | (u << 23) | (rn << 16) | (rd << 12) | ((a & 0xF0) << 4) | 0xB0 | (a & 0xF)


def push(reglist, cond=AL):
    mask = sum(1 << r for r in reglist)
    return (cond << 28) | 0x092D0000 | mask


def pop(reglist, cond=AL):
    mask = sum(1 << r for r in reglist)
    return (cond << 28) | 0x08BD0000 | mask


def bx_lr(cond=AL):
    return (cond << 28) | 0x012FFF1E


def udiv_approx_or_none():
    pass


class AsmBuf:
    """Tiny ARM32 code buffer with labels and literal pool support."""
    def __init__(self, base_addr):
        self.base = base_addr
        self.words = []
        self.labels = {}
        self.fixups = []  # (idx, kind, target_or_val, cond, link)
        self.lits = []

    def cur(self):
        return self.base + len(self.words) * 4

    def label(self, name):
        assert name not in self.labels, f"Duplicate label {name}"
        self.labels[name] = self.cur()

    def emit(self, w):
        self.words.append(w & 0xFFFFFFFF)

    def b(self, target, cond=AL):
        idx = len(self.words)
        self.words.append(0)
        self.fixups.append((idx, "b", target, cond, False))

    def bl(self, target, cond=AL):
        idx = len(self.words)
        self.words.append(0)
        self.fixups.append((idx, "b", target, cond, True))

    def ldr_lit(self, rd, val, cond=AL):
        idx = len(self.words)
        self.words.append(0)
        self.fixups.append((idx, "lit", (rd, val), cond, False))

    def finalize(self):
        # Emit literal pool
        lit_addrs = {}
        for _, kind, payload, _, _ in self.fixups:
            if kind == "lit":
                _, val = payload
                if val not in lit_addrs:
                    lit_addrs[val] = self.cur()
                    self.words.append(val & 0xFFFFFFFF)
        for idx, kind, payload, cond, link in self.fixups:
            addr = self.base + idx * 4
            if kind == "b":
                tgt = self.labels[payload] if isinstance(payload, str) else payload
                self.words[idx] = _b(cond, link, addr, tgt)
            elif kind == "lit":
                rd, val = payload
                lit_a = lit_addrs[val]
                diff = lit_a - (addr + 8)
                self.words[idx] = ldr_imm(rd, 15, diff, cond=cond)
        return b"".join(struct.pack("<I", w) for w in self.words)


def load_vwf():
    with open(os.path.join(WORK, "vwf_font.bin"), "rb") as f:
        return f.read()


def encode_ascii_with_controls(s):
    """Encode English text using 1-byte ASCII + 2-byte CP932 ONLY for control markers (①..⑱, Ⅰ..Ⅹ)."""
    out = bytearray()
    for ch in s:
        o = ord(ch)
        if 0x20 <= o <= 0x7E or ch in ("\n", "\r", "\t"):
            out.append(o)
        elif o >= 0x80:
            out.extend(ch.encode("cp932"))
        else:
            raise ValueError(f"Unsupported char {ch!r} in {s!r}")
    return bytes(out)


def encode_ovl04_string(s):
    """Encode OVL_04 (Shop) text, mapping '\\n' to the native 0xFF 0x06 newline code."""
    out = bytearray()
    for ch in s:
        o = ord(ch)
        if ch == "\n":
            out.extend(b"\xff\x06")
        elif 0x20 <= o <= 0x7E or ch in ("\r", "\t"):
            out.append(o)
        elif o >= 0x80:
            out.extend(ch.encode("cp932"))
        else:
            raise ValueError(f"Unsupported char {ch!r} in {s!r}")
    return bytes(out)


def patch_ovl04(orig_data):
    """Patch OVL_04 (Shop) with pixel-perfect VWF hooks in fn1 & fn2 + relocated string pool."""
    assert len(orig_data) == OVL_LAYOUT[4]["orig_len"]
    free_off = OVL_LAYOUT[4]["free_off"]
    buf = bytearray(orig_data)
    # Zero-preserve BSS region
    buf.extend(b"\x00" * (free_off - len(buf)))

    vwf_data = load_vwf()
    vwf_addr = RAM_OVL + free_off
    buf.extend(vwf_data)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Code starts right after vwf_font.bin
    code_addr = RAM_OVL + len(buf)
    asm = AsmBuf(code_addr)

    # ---- Hook 1: fn1 @ 0x0204CF54 (and r1, r1, #0xFF) ----
    # On entry: r0 = str_ptr ([sp, #0x24]), r1 = *(s8*)r0
    # Non-ASCII fallback executes original ldrb r2, [r0, #1] and returns to 0x0204CF5C.
    asm.label("fn1_hook")
    asm.emit(and_imm(1, 1, 0xFF))
    asm.emit(cmp_imm(1, 0x20))
    asm.b("fn1_sjis", cond=CC)
    asm.emit(cmp_imm(1, 0x7E))
    asm.b("fn1_sjis", cond=HI)
    # ASCII VWF path
    asm.emit(sub_imm(2, 1, 0x20))
    asm.ldr_lit(3, vwf_addr)
    asm.emit(ldr_reg(1, 3, 2, byte=1))          # r1 = width
    asm.emit(add_imm(3, 3, 96))                 # r3 = glyphs base
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=6)) # + idx*64
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=3)) # + idx*8 => idx*72
    asm.emit(strh_imm(1, 13, 0x4C))             # width -> [sp, #0x4C]
    asm.emit(mov_imm(1, 12))
    asm.emit(strh_imm(1, 13, 0x4E))             # height = 12 -> [sp, #0x4E]
    asm.emit(add_imm(0, 0, 1))
    asm.emit(str_imm(0, 13, 0x24))              # str_ptr += 1
    asm.emit(str_imm(3, 13, 0x28))              # glyph_ptr -> [sp, #0x28]
    asm.emit(ldr_imm(1, 13, 0x34))              # draw_flag -> [sp, #0x20]
    asm.emit(str_imm(1, 13, 0x20))
    asm.b(0x0204CFB8)
    asm.label("fn1_sjis")
    asm.emit(ldr_imm(2, 0, 1, byte=1))          # original ldrb r2, [r0, #1]
    asm.b(0x0204CF5C)

    # ---- Hook 2: fn2 @ 0x0204D63C (and r1, r2, #0xFF) ----
    # On entry: r0 = str_ptr ([sp, #0x10]), r2 = *(s8*)r0, r5 = text_box struct
    asm.label("fn2_hook")
    asm.emit(and_imm(1, 2, 0xFF))
    asm.emit(cmp_imm(1, 0x20))
    asm.b("fn2_sjis", cond=CC)
    asm.emit(cmp_imm(1, 0x7E))
    asm.b("fn2_sjis", cond=HI)
    # ASCII VWF path
    asm.emit(sub_imm(2, 1, 0x20))
    asm.ldr_lit(3, vwf_addr)
    asm.emit(ldr_reg(1, 3, 2, byte=1))          # r1 = width
    asm.emit(add_imm(3, 3, 96))
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=6))
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=3))
    asm.emit(strh_imm(1, 13, 0x34))             # width -> [sp, #0x34]
    asm.emit(mov_imm(1, 12))
    asm.emit(strh_imm(1, 13, 0x36))             # height = 12 -> [sp, #0x36]
    asm.emit(add_imm(0, 0, 1))
    asm.emit(str_imm(0, 13, 0x10))              # str_ptr += 1
    asm.emit(str_imm(3, 13, 0x14))              # glyph_ptr -> [sp, #0x14]
    asm.emit(ldrh_imm(2, 5, 0xC, signed=1))     # advance char/byte counter by 1
    asm.emit(add_imm(2, 2, 1))
    asm.emit(strh_imm(2, 5, 0xC))
    asm.emit(ldr_imm(0, 13, 0x1C))              # draw_flag -> [sp, #0xC]
    asm.emit(str_imm(0, 13, 0xC))
    asm.b(0x0204D740)
    asm.label("fn2_sjis")
    asm.emit(ldr_imm(2, 0, 1, byte=1))          # original ldrb r2, [r0, #1]
    asm.b(0x0204D644)

    code_bytes = asm.finalize()
    buf.extend(code_bytes)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Install branch hooks at 0x0204CF54 (+0x794) and 0x0204D63C (+0xE7C)
    struct.pack_into("<I", buf, 0x0794, _b(AL, False, 0x0204CF54, asm.labels["fn1_hook"]))
    struct.pack_into("<I", buf, 0x0E7C, _b(AL, False, 0x0204D63C, asm.labels["fn2_hook"]))
    # Fix glyph row stride to constant 6 bytes/row (12px 4bpp) so VWF width only controls draw width & X advance!
    # fn1 @ 0x0204CFD4 (+0x814..+0x81C) and fn2 @ 0x0204D75C (+0xF9C..+0xFA4)
    nop = mov_reg(0, 0)
    struct.pack_into("<III", buf, 0x0814, mov_imm(0, 6), nop, nop)
    struct.pack_into("<III", buf, 0x0F9C, mov_imm(0, 6), nop, nop)

    # Insert all 391 translated shop strings (in-place if fits, else relocated to string pool!)
    with open(os.path.join(TRANS, "ovl04_shop.json"), "r", encoding="utf-8") as f:
        entries = json.load(f)

    relocated = 0
    in_place = 0
    for e in entries:
        enc = encode_ovl04_string(e["en"]) + b"\x00"
        tgt_off = int(e["offset"], 16)
        max_b = e["max_bytes"]
        if len(enc) - 1 <= max_b:
            buf[tgt_off : tgt_off + len(enc)] = enc
            # zero-pad remainder of original string slot cleanly
            for k in range(tgt_off + len(enc), tgt_off + max_b + 1):
                if k < len(orig_data):
                    buf[k] = 0
            in_place += 1
        else:
            # Append to pool & repoint all references
            new_ram = RAM_OVL + len(buf)
            buf.extend(enc)
            while len(buf) % 4 != 0:
                buf.append(0)
            for ref_hex in e["refs"]:
                ref_off = int(ref_hex, 16)
                old_ptr = struct.unpack_from("<I", orig_data, ref_off)[0]
                assert old_ptr == RAM_OVL + tgt_off, f"Ptr mismatch at {ref_hex}"
                struct.pack_into("<I", buf, ref_off, new_ram)
            relocated += 1

    # Pad to 4-byte alignment
    while len(buf) % 4 != 0:
        buf.append(0)

    print(f"OVL_04 patched: {in_place} in-place, {relocated} relocated | size 0x{len(orig_data):X} -> 0x{len(buf):X} (+{len(buf)-len(orig_data)}B)")
    return bytes(buf), {"fn1_hook": hex(asm.labels["fn1_hook"]), "fn2_hook": hex(asm.labels["fn2_hook"]), "vwf": hex(vwf_addr)}


def patch_ovl05(orig_data):
    """Patch OVL_05 (Gallery/Profiles/Moves/Coach) with VWF + animated marquee + 1-byte ASCII translation."""
    assert len(orig_data) == OVL_LAYOUT[5]["orig_len"]
    free_off = OVL_LAYOUT[5]["free_off"]
    buf = bytearray(orig_data)
    buf.extend(b"\x00" * (free_off - len(buf)))

    vwf_data = load_vwf()
    vwf_addr = RAM_OVL + free_off
    buf.extend(vwf_data)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Scratch area:
    #   canvas_addr: 180 x 12 4bpp linear buffer = 1080 bytes (90 bytes/row * 12 rows), aligned to 4 bytes
    #   state_addr:  marquee frame counter (u32) + active marquee slot descriptors (8 lines * 8 bytes)
    canvas_addr = RAM_OVL + len(buf)
    buf.extend(b"\x00" * 1088)
    state_addr = RAM_OVL + len(buf)
    buf.extend(b"\x00" * 128)  # [0]: frame_cnt; [4]: reserved; [8..]: 8*(u32 ptr, u16 start_cell, u16 total_px)

    code_addr = RAM_OVL + len(buf)
    asm = AsmBuf(code_addr)

    # ------------------------------------------------------------------
    # Helper: vwf_draw_line_05
    # Hooked at OVL_05 @ 0x02058BB4 (right after r7 = line_str_ptr, r0 = 0x10, r8 = 0).
    # Original registers live at 0x02058BB4:
    #   r5 = line_idx (0..7)
    #   r7 = line_str_ptr (0x50-byte slot)
    #   r8 = 0
    #   r9 = r10 + 0x774C
    #   r10 = obj base (r10 + 0x280 is 128-byte tile scratch buf)
    #   r11 = 0x190 (tile wrap reset)
    #   r4 = 0x80 (4 tiles)
    #   [sp, #0x08] = 0x10, [sp, #0x0C] = 0, [sp, #0x10] = 0x3E8
    #
    # Strategy:
    #   1. Scan r7 up to 0x87 0x40 ('①') or 0x00. If NO ASCII byte 0x20..0x7E found,
    #      run original strh r0, [r9, #0x5A] and jump back to 0x02058BB8 (control lines untouched!).
    #   2. Check if r7 starts with 2-byte icon (0x87, !=0x40, e.g. ②..⑦):
    #        if so: handle cell 0 via original 0x02056C64(r5, code), set start_cell = 1, ascii_ptr = r7 + 2
    #        else:  start_cell = 0, ascii_ptr = r7
    #   3. Compute total_px of ascii_ptr using vwf_widths[].
    #      avail_px = (15 - start_cell) * 12 (180 or 168).
    #      If total_px > avail_px:
    #        Compute marquee scroll_x from global frame_cnt (pause 60f -> scroll 1px/2f -> pause 60f -> ping-pong or wrap!).
    #      Else scroll_x = 0.
    #   4. Zero the 1080-byte linear 4bpp canvas (90B/row x 12 rows = 180px x 12px).
    #   5. Rasterize visible ASCII glyphs into canvas at (cur_x - scroll_x), clipped to [0, avail_px).
    #   6. For cell c = start_cell .. 14:
    #        Call 0x02056C64(r5, 0x8140) to allocate/position the exact OAM cell sprite!
    #        If r0 != 0:
    #          tile_idx = *(u16*)(r9 + 0x25E) - 8 (if > 0x4B0, write r11=0x190)
    #          Pack 12x12 slice at x = (c - start_cell) * 12 into 4 NDS 8x8 tiles (0x80 B) at r10 + 0x280
    #          Call 0x02025C94(buf, 0x80) and 0x02023DF8(buf, tile_idx << 5, 0x80)
    #   7. Jump to 0x02058C6C (next line)!
    # ------------------------------------------------------------------
    asm.label("line_hook")
    # Save original strh r0, [r9, #0x5A] (instruction replaced at 0x02058BB4: E1C905BA)
    asm.emit(strh_imm(0, 9, 0x5A))
    asm.emit(push([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14]))

    # Step 1: check if string contains any byte in 0x20..0x7E before 0x87 0x40 or 0x00
    asm.emit(mov_reg(0, 7))
    asm.emit(mov_imm(3, 0))                     # has_ascii = 0
    asm.label("scan_loop")
    asm.emit(ldr_imm(1, 0, 0, byte=1))
    asm.emit(cmp_imm(1, 0))
    asm.b("scan_done", cond=EQ)
    asm.emit(cmp_imm(1, 0x87))
    asm.b("scan_not_87", cond=NE)
    asm.emit(ldr_imm(2, 0, 1, byte=1))
    asm.emit(cmp_imm(2, 0x40))                  # ① end marker?
    asm.b("scan_done", cond=EQ)
    asm.emit(add_imm(0, 0, 2))
    asm.b("scan_loop")
    asm.label("scan_not_87")
    asm.emit(cmp_imm(1, 0x81))
    asm.b("scan_skip2", cond=CS)
    asm.emit(cmp_imm(1, 0x20))
    asm.b("scan_next1", cond=CC)
    asm.emit(cmp_imm(1, 0x7E))
    asm.b("scan_next1", cond=HI)
    asm.emit(mov_imm(3, 1))
    asm.b("scan_done")
    asm.label("scan_skip2")
    asm.emit(cmp_imm(1, 0x9F))
    asm.b("scan_adv2", cond=LS)
    asm.emit(cmp_imm(1, 0xE0))
    asm.b("scan_next1", cond=CC)
    asm.emit(cmp_imm(1, 0xEF))
    asm.b("scan_next1", cond=HI)
    asm.label("scan_adv2")
    asm.emit(add_imm(0, 0, 2))
    asm.b("scan_loop")
    asm.label("scan_next1")
    asm.emit(add_imm(0, 0, 1))
    asm.b("scan_loop")

    asm.label("scan_done")
    asm.emit(cmp_imm(3, 0))
    asm.b("fallback_orig", cond=EQ)

    # Step 2: check leading 0x87 icon (②..⑦ etc.)
    # Stack frame scratch: push 16 bytes -> [sp+0]=ascii_ptr, [sp+4]=start_cell, [sp+8]=total_px, [sp+12]=scroll_x
    asm.emit(sub_imm(13, 13, 16))
    asm.emit(mov_reg(6, 7))                     # ascii_ptr = r7
    asm.emit(mov_imm(8, 0))                     # start_cell = 0
    asm.emit(ldr_imm(1, 7, 0, byte=1))
    asm.emit(cmp_imm(1, 0x87))
    asm.b("no_icon", cond=NE)
    asm.emit(ldr_imm(2, 7, 1, byte=1))
    asm.emit(cmp_imm(2, 0x40))
    asm.b("no_icon", cond=EQ)
    # Draw cell 0 icon using original 0x02056C64(r5 & 0xFFFF, (r1<<8)|r2)
    asm.emit(orr_reg(1, 2, 1, sh_t=0, sh_imm=8))
    asm.emit(mov_reg(0, 5, sh_t=0, sh_imm=16))
    asm.emit(mov_reg(0, 0, sh_t=1, sh_imm=16))
    asm.bl(0x02056C64)
    # If original returned non-zero (it's a font glyph icon, not a badge), draw it too via 0x020126CC
    asm.emit(cmp_imm(0, 0))
    asm.b("icon_done", cond=EQ)
    asm.emit(ldr_imm(1, 7, 0, byte=1))
    asm.emit(ldr_imm(2, 7, 1, byte=1))
    asm.emit(orr_reg(2, 2, 1, sh_t=0, sh_imm=8))
    asm.emit(add_imm(0, 9, 0x200))
    asm.emit(strh_imm(2, 0, 0x70))
    asm.emit(add_imm(1, 10, 0x280))
    asm.emit(str_imm(1, 9, 0x26C))
    asm.emit(ldrh_imm(1, 0, 0x5E))
    asm.emit(cmp_imm(1, 0x4B0))
    asm.emit(sub_imm(1, 1, 8))
    asm.emit(strh_imm(11, 0, 0x5E, cond=HI))
    asm.emit(add_imm(0, 9, 0x26C))
    asm.emit(mov_reg(6, 1))
    asm.bl(0x020126CC)
    asm.emit(ldr_imm(0, 9, 0x26C))
    asm.emit(mov_imm(1, 0x80))
    asm.bl(0x02025C94)
    asm.emit(ldr_imm(0, 9, 0x26C))
    asm.emit(mov_reg(1, 6, sh_t=0, sh_imm=5))
    asm.emit(mov_imm(2, 0x80))
    asm.bl(0x02023DF8)
    asm.label("icon_done")
    asm.emit(add_imm(6, 7, 2))                  # ascii_ptr = r7 + 2
    asm.emit(mov_imm(8, 1))                     # start_cell = 1

    asm.label("no_icon")
    asm.emit(str_imm(6, 13, 0))
    asm.emit(str_imm(8, 13, 4))

    # Step 3: measure total pixel width of ascii_ptr
    asm.ldr_lit(12, vwf_addr)                   # r12 = vwf_widths
    asm.emit(mov_reg(0, 6))
    asm.emit(mov_imm(3, 0))                     # total_px = 0
    asm.label("meas_loop")
    asm.emit(ldr_imm(1, 0, 0, byte=1))
    asm.emit(cmp_imm(1, 0))
    asm.b("meas_done", cond=EQ)
    asm.emit(cmp_imm(1, 0x87))
    asm.b("meas_chk", cond=NE)
    asm.emit(ldr_imm(2, 0, 1, byte=1))
    asm.emit(cmp_imm(2, 0x40))
    asm.b("meas_done", cond=EQ)
    asm.emit(add_imm(0, 0, 2))
    asm.b("meas_loop")
    asm.label("meas_chk")
    asm.emit(cmp_imm(1, 0x81))
    asm.b("meas_skip2", cond=CS)
    asm.emit(cmp_imm(1, 0x20))
    asm.b("meas_skip", cond=CC)
    asm.emit(cmp_imm(1, 0x7E))
    asm.b("meas_skip", cond=HI)
    asm.emit(sub_imm(1, 1, 0x20))
    asm.emit(ldr_reg(2, 12, 1, byte=1))
    asm.emit(add_reg(3, 3, 2))
    asm.b("meas_skip")
    asm.label("meas_skip2")
    asm.emit(cmp_imm(1, 0x9F))
    asm.b("meas_adv2", cond=LS)
    asm.emit(cmp_imm(1, 0xE0))
    asm.b("meas_skip", cond=CC)
    asm.emit(cmp_imm(1, 0xEF))
    asm.b("meas_skip", cond=HI)
    asm.label("meas_adv2")
    asm.emit(add_imm(0, 0, 2))
    asm.b("meas_loop")
    asm.label("meas_skip")
    asm.emit(add_imm(0, 0, 1))
    asm.b("meas_loop")

    asm.label("meas_done")
    asm.emit(str_imm(3, 13, 8))
    # Compute avail_px = (15 - start_cell) * 12
    asm.emit(mov_imm(0, 15))
    asm.emit(sub_reg(0, 0, 8))
    asm.emit(mov_imm(1, 12))
    # avail_px = 180 if start_cell == 0 else 168
    asm.emit(cmp_imm(8, 0))
    asm.emit(mov_imm(4, 180, cond=EQ))
    asm.emit(mov_imm(4, 168, cond=NE))
    # Compute marquee scroll_x if total_px > avail_px
    asm.emit(mov_imm(0, 0))                     # scroll_x = 0
    asm.emit(cmp_reg(3, 4))
    asm.b("scroll_ready", cond=LS)
    # overflow = total_px - avail_px
    asm.emit(sub_reg(1, 3, 4))                  # r1 = overflow
    # cycle = 60 + overflow*2 + 60 = 120 + overflow*2
    asm.emit(mov_reg(2, 1, sh_t=0, sh_imm=1))
    asm.emit(add_imm(2, 2, 120))                # r2 = cycle
    asm.ldr_lit(3, state_addr)
    asm.emit(ldr_imm(0, 3, 0))                  # r0 = frame_cnt
    # r0 = frame_cnt % cycle (loop sub since cycle ~ 150)
    asm.label("mod_loop")
    asm.emit(cmp_reg(0, 2))
    asm.emit(sub_reg(0, 0, 2, cond=CS))
    asm.b("mod_loop", cond=CS)
    # if t < 60: scroll_x = 0
    asm.emit(cmp_imm(0, 60))
    asm.emit(mov_imm(0, 0, cond=CC))
    asm.b("scroll_ready", cond=CC)
    # t -= 60; if t >= overflow*2: scroll_x = overflow else scroll_x = t >> 1
    asm.emit(sub_imm(0, 0, 60))
    asm.emit(mov_reg(0, 0, sh_t=1, sh_imm=1))
    asm.emit(cmp_reg(0, 1))
    asm.emit(mov_reg(0, 1, cond=HI))
    asm.label("scroll_ready")
    asm.emit(str_imm(0, 13, 12))                # [sp+12] = scroll_x

    # Step 4: zero linear canvas (1080 bytes = 270 words)
    asm.ldr_lit(0, canvas_addr)
    asm.emit(mov_imm(1, 0))
    asm.emit(mov_imm(2, 272))
    asm.label("clr_loop")
    asm.emit(str_imm(1, 0, 0))
    asm.emit(add_imm(0, 0, 4))
    asm.emit(sub_imm(2, 2, 1))
    asm.emit(cmp_imm(2, 0))
    asm.b("clr_loop", cond=NE)

    # Step 5: rasterize ASCII glyphs into linear 180x12 4bpp canvas (90 bytes per row)
    # r4 = avail_px, r6 = ascii_ptr, r12 = vwf_widths, r8 = cur_x (starts at -scroll_x)
    asm.emit(ldr_imm(0, 13, 12))                # scroll_x
    asm.emit(mov_imm(8, 0))
    asm.emit(sub_reg(8, 8, 0))                  # cur_x = -scroll_x
    asm.emit(push([4, 5, 9, 10, 11]))           # save outer regs so we have plenty of temp regs

    asm.label("rast_char")
    asm.emit(ldr_imm(1, 6, 0, byte=1))
    asm.emit(cmp_imm(1, 0))
    asm.b("rast_done", cond=EQ)
    asm.emit(cmp_imm(1, 0x87))
    asm.b("rast_not87", cond=NE)
    asm.emit(ldr_imm(2, 6, 1, byte=1))
    asm.emit(cmp_imm(2, 0x40))
    asm.b("rast_done", cond=EQ)
    asm.emit(add_imm(6, 6, 2))
    asm.b("rast_char")
    asm.label("rast_not87")
    asm.emit(cmp_imm(1, 0x81))
    asm.b("rast_skip2", cond=CS)
    asm.emit(add_imm(6, 6, 1))
    asm.emit(cmp_imm(1, 0x20))
    asm.b("rast_char", cond=CC)
    asm.emit(cmp_imm(1, 0x7E))
    asm.b("rast_char", cond=HI)
    asm.b("rast_ascii")
    asm.label("rast_skip2")
    asm.emit(cmp_imm(1, 0x9F))
    asm.b("rast_adv2", cond=LS)
    asm.emit(cmp_imm(1, 0xE0))
    asm.b("rast_adv1", cond=CC)
    asm.emit(cmp_imm(1, 0xEF))
    asm.b("rast_adv1", cond=HI)
    asm.label("rast_adv2")
    asm.emit(add_imm(6, 6, 2))
    asm.b("rast_char")
    asm.label("rast_adv1")
    asm.emit(add_imm(6, 6, 1))
    asm.b("rast_char")
    asm.label("rast_ascii")
    asm.emit(sub_imm(1, 1, 0x20))               # glyph idx
    asm.emit(ldr_reg(2, 12, 1, byte=1))         # r2 = width
    # r3 = glyph ptr = r12 + 96 + idx*72
    asm.emit(add_imm(3, 12, 96))
    asm.emit(add_reg(3, 3, 1, sh_t=0, sh_imm=6))
    asm.emit(add_reg(3, 3, 1, sh_t=0, sh_imm=3))
    # Skip glyph if cur_x >= avail_px (done!) or cur_x + width <= 0
    asm.emit(cmp_reg(8, 4))
    asm.b("rast_done", cond=GE)
    asm.emit(add_reg(0, 8, 2))
    asm.emit(cmp_imm(0, 0))
    asm.b("rast_next", cond=LE)

    # Blit 12 rows x width cols from r3 (6B/row) -> canvas_addr (90B/row)
    asm.ldr_lit(9, canvas_addr)
    asm.emit(mov_imm(5, 0))                     # row = 0
    asm.label("rast_row")
    asm.emit(mov_imm(10, 0))                    # col = 0
    asm.label("rast_col")
    # dest_x = cur_x + col; skip if <0 or >= avail_px
    asm.emit(add_reg(11, 8, 10))
    asm.emit(cmp_imm(11, 0))
    asm.b("rast_skip_px", cond=LT)
    asm.emit(cmp_reg(11, 4))
    asm.b("rast_skip_px", cond=GE)
    # read src nibble (row*6 + col>>1)
    asm.emit(mov_reg(0, 10, sh_t=1, sh_imm=1))
    asm.emit(ldr_reg(0, 3, 0, byte=1))
    asm.emit(tst_imm(10, 1))
    asm.emit(mov_reg(0, 0, sh_t=1, sh_imm=4, cond=NE))
    asm.emit(and_imm(0, 0, 0xF))
    asm.emit(cmp_imm(0, 0))
    asm.b("rast_skip_px", cond=EQ)
    # write dst nibble at r9 + dest_x>>1 (low = even, high = odd)
    asm.emit(mov_reg(1, 11, sh_t=1, sh_imm=1))
    asm.emit(ldr_reg(14, 9, 1, byte=1))
    asm.emit(tst_imm(11, 1))
    asm.emit(orr_reg(14, 14, 0, cond=EQ))
    asm.emit(orr_reg(14, 14, 0, sh_t=0, sh_imm=4, cond=NE))
    asm.emit(str_reg(14, 9, 1, byte=1))
    asm.label("rast_skip_px")
    asm.emit(add_imm(10, 10, 1))
    asm.emit(cmp_reg(10, 2))
    asm.b("rast_col", cond=LT)

    asm.emit(add_imm(3, 3, 6))                  # next glyph row
    asm.emit(add_imm(9, 9, 90))                 # next canvas row (180px / 2)
    asm.emit(add_imm(5, 5, 1))
    asm.emit(cmp_imm(5, 12))
    asm.b("rast_row", cond=LT)

    asm.label("rast_next")
    asm.emit(add_reg(8, 8, 2))                  # cur_x += width
    asm.b("rast_char")

    asm.label("rast_done")
    asm.emit(pop([4, 5, 9, 10, 11]))

    # Step 6: pack each 12x12 cell slice into 4 NDS 8x8 tiles (0x80 B) & upload via 0x02025C94 + 0x02023DF8
    asm.emit(ldr_imm(8, 13, 4))                 # cell c = start_cell
    asm.label("cell_loop")
    asm.emit(cmp_imm(8, 15))
    asm.b("cells_done", cond=CS)
    # Call 0x02056C64(r5 & 0xFFFF, 0x8140) to prepare OAM sprite slot for cell c
    asm.emit(mov_reg(0, 5, sh_t=0, sh_imm=16))
    asm.emit(mov_reg(0, 0, sh_t=1, sh_imm=16))
    asm.ldr_lit(1, 0x8140)
    asm.bl(0x02056C64)
    asm.emit(cmp_imm(0, 0))
    asm.b("cell_next", cond=EQ)
    # Get tile_idx from [r9 + 0x25E]
    asm.emit(add_imm(0, 9, 0x200))
    asm.emit(ldrh_imm(1, 0, 0x5E))
    asm.emit(cmp_imm(1, 0x4B0))
    asm.emit(sub_imm(1, 1, 8))
    asm.emit(strh_imm(11, 0, 0x5E, cond=HI))
    asm.emit(mov_reg(6, 1, sh_t=0, sh_imm=16))
    asm.emit(mov_reg(6, 6, sh_t=1, sh_imm=16))  # r6 = tile_idx

    # Pack 12x12 slice starting at x_byte = (c - start_cell) * 6 into buf = r10 + 0x280 (0x80 B)
    asm.emit(push([4, 5, 6, 7, 8, 9, 10, 11]))
    asm.emit(ldr_imm(2, 13, 4 + 32))            # start_cell (after push of 8 regs = +32)
    asm.emit(sub_reg(2, 8, 2))                  # rel_cell
    asm.emit(add_reg(2, 2, 2, sh_t=0, sh_imm=1)) # rel_cell * 3
    asm.emit(mov_reg(2, 2, sh_t=0, sh_imm=1))   # x_byte = rel_cell * 6 (12px/2)
    asm.ldr_lit(3, canvas_addr)
    asm.emit(add_reg(3, 3, 2))                  # src = canvas_addr + x_byte
    asm.emit(add_imm(4, 10, 0x280))             # dst = tile buf (0x80 B)
    # Zero 128B tile buf (32 words)
    asm.emit(mov_imm(0, 0))
    asm.emit(mov_imm(1, 0))
    asm.label("zbuf")
    asm.emit(str_reg(0, 4, 1))
    asm.emit(add_imm(1, 1, 4))
    asm.emit(cmp_imm(1, 0x80))
    asm.b("zbuf", cond=CC)
    # Copy rows 0..7 using 2-byte aligned ldrh/strh (canvas stride 90 is 2B-aligned, NOT 4B-aligned!)
    asm.emit(mov_imm(5, 0))
    asm.label("cp_top")
    asm.emit(add_reg(1, 4, 5, sh_t=0, sh_imm=2))
    asm.emit(ldrh_imm(0, 3, 0))
    asm.emit(strh_imm(0, 1, 0))
    asm.emit(ldrh_imm(0, 3, 2))
    asm.emit(strh_imm(0, 1, 2))
    asm.emit(ldrh_imm(0, 3, 4))
    asm.emit(strh_imm(0, 1, 0x20))
    asm.emit(add_imm(3, 3, 90))
    asm.emit(add_imm(5, 5, 1))
    asm.emit(cmp_imm(5, 8))
    asm.b("cp_top", cond=CC)
    # Copy rows 8..11 using 2-byte aligned ldrh/strh
    asm.emit(mov_imm(5, 0))
    asm.label("cp_bot")
    asm.emit(add_reg(1, 4, 5, sh_t=0, sh_imm=2))
    asm.emit(ldrh_imm(0, 3, 0))
    asm.emit(strh_imm(0, 1, 0x40))
    asm.emit(ldrh_imm(0, 3, 2))
    asm.emit(strh_imm(0, 1, 0x42))
    asm.emit(ldrh_imm(0, 3, 4))
    asm.emit(strh_imm(0, 1, 0x60))
    asm.emit(add_imm(3, 3, 90))
    asm.emit(add_imm(5, 5, 1))
    asm.emit(cmp_imm(5, 4))
    asm.b("cp_bot", cond=CC)
    asm.emit(pop([4, 5, 6, 7, 8, 9, 10, 11]))

    # Upload 0x80 B to VRAM
    asm.emit(add_imm(0, 10, 0x280))
    asm.emit(mov_imm(1, 0x80))
    asm.bl(0x02025C94)
    asm.emit(add_imm(0, 10, 0x280))
    asm.emit(mov_reg(1, 6, sh_t=0, sh_imm=5))
    asm.emit(mov_imm(2, 0x80))
    asm.bl(0x02023DF8)

    asm.label("cell_next")
    asm.emit(add_imm(8, 8, 1))
    asm.b("cell_loop")

    asm.label("cells_done")
    asm.emit(add_imm(13, 13, 16))
    asm.emit(pop([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14]))
    asm.b(0x02058C6C)                           # next line (skip original cell loop!)

    asm.label("fallback_orig")
    asm.emit(pop([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14]))
    asm.b(0x02058BB8)

    # ---- Hook 2: Per-frame marquee counter tick at 0x0205D608 ----
    # Replaces `ldrh r0, [r6, #2]` at 0x0205D608; increments frame_cnt every frame state runs!
    asm.label("tick_hook")
    asm.emit(push([1, 2]))
    asm.ldr_lit(1, state_addr)
    asm.emit(ldr_imm(2, 1, 0))
    asm.emit(add_imm(2, 2, 1))
    asm.emit(str_imm(2, 1, 0))
    asm.emit(pop([1, 2]))
    asm.emit(ldrh_imm(0, 6, 2))                 # original instruction
    asm.b(0x0205D60C)

    code_bytes = asm.finalize()
    buf.extend(code_bytes)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Patch hooks in OVL_05
    struct.pack_into("<I", buf, 0x0C3F4, _b(AL, False, 0x02058BB4, asm.labels["line_hook"]))
    struct.pack_into("<I", buf, 0x10E48, _b(AL, False, 0x0205D608, asm.labels["tick_hook"]))

    # Re-insert all 3,964 translated OVL_05 0x50-byte slots
    with open(os.path.join(TRANS, "ovl05_unique.json"), "r", encoding="utf-8") as f:
        u5 = {e["jp"]: e["en"] for e in json.load(f)}
    with open(os.path.join(TRANS, "ovl05_slots.json"), "r", encoding="utf-8") as f:
        slots = json.load(f)

    written = 0
    for s in slots:
        en = u5[s["jp"]]
        enc = encode_ascii_with_controls(en) + b"\x00"
        assert len(enc) <= 0x50, f"OVL_05 slot overflow ({len(enc)}B > 80B): {en!r}"
        off = int(s["offset"], 16)
        buf[off : off + 0x50] = enc + b"\x00" * (0x50 - len(enc))
        written += 1

    print(f"OVL_05 patched: {written} slots written | size 0x{len(orig_data):X} -> 0x{len(buf):X} (+{len(buf)-len(orig_data)}B)")
    return bytes(buf), {"line_hook": hex(asm.labels["line_hook"]), "tick_hook": hex(asm.labels["tick_hook"]), "vwf": hex(vwf_addr)}


def patch_ovl06(orig_data):
    """Patch OVL_06 (Tournaments, Endroll & Clear Stats) with VWF ASCII blitter + X-advance."""
    assert len(orig_data) == OVL_LAYOUT[6]["orig_len"]
    free_off = OVL_LAYOUT[6]["free_off"]
    buf = bytearray(orig_data)
    buf.extend(b"\x00" * (free_off - len(buf)))

    vwf_data = load_vwf()
    vwf_addr = RAM_OVL + free_off
    buf.extend(vwf_data)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Small variable: cur_width (u32) + cur_is_vwf (u32)
    var_addr = RAM_OVL + len(buf)
    buf.extend(b"\x00" * 8)

    code_addr = RAM_OVL + len(buf)
    asm = AsmBuf(code_addr)

    # Hook 1: 0x0204DFEC -> fetch char from [r7], #1
    # Original at 0x0204DFEC: ldrb r3, [r7], #1
    # If 0x20 <= r3 <= 0x7E: record cur_is_vwf=1, cur_char=r3-0x20, cur_width=vwf_widths[r3-0x20],
    #   set r12=0, r14=1 (skip original 2-byte fetch!), jump to 0x0204E0E8!
    #   Wait: 0x0204E094..0x0204E0E4 handles '0'..'9' and 0x81 0x40; skipping to 0x0204E0E8 with r14=1
    #   jumps cleanly into OAM setup at 0x0204E0F0 with char code stored in [r9+0x1100+0xBC] = 0xFF00 | (r3-0x20)!
    asm.label("fetch_hook")
    asm.emit(ldr_imm(3, 7, 0, byte=1))
    asm.emit(add_imm(7, 7, 1))
    asm.emit(cmp_imm(3, 0x20))
    asm.b("not_ascii", cond=CC)
    asm.emit(cmp_imm(3, 0x7E))
    asm.b("not_ascii", cond=HI)
    # Handle ASCII space cleanly (advance X by space width without allocating an OAM sprite!)
    asm.emit(cmp_imm(3, 0x20))
    asm.b("not_space", cond=NE)
    asm.emit(push([0, 1]))
    asm.ldr_lit(0, vwf_addr)
    asm.emit(ldr_imm(1, 0, 0, byte=1))
    asm.emit(add_reg(8, 8, 1))
    asm.emit(pop([0, 1]))
    asm.b(0x0204DFEC)
    asm.label("not_space")
    asm.emit(push([0, 1, 2]))
    asm.emit(sub_imm(0, 3, 0x20))               # glyph idx
    asm.ldr_lit(1, vwf_addr)
    asm.emit(ldr_reg(2, 1, 0, byte=1))          # width
    asm.ldr_lit(1, var_addr)
    asm.emit(str_imm(2, 1, 0))                  # var[0] = width
    asm.emit(orr_imm(2, 0, 0x100))              # flag | glyph_idx
    asm.emit(str_imm(2, 1, 4))                  # var[1] = 0x100 | idx
    # Also store fake code into [obj_base + 0x11BC + 4] just in case
    asm.emit(ldr_imm(1, 9, 0))
    asm.emit(add_imm(1, 1, 0x1100))
    asm.emit(strh_imm(2, 1, 0xC0))
    asm.emit(pop([0, 1, 2]))
    asm.emit(mov_imm(12, 0))
    asm.emit(mov_imm(14, 1))
    asm.b(0x0204E0E8)
    asm.label("not_ascii")
    # Clear VWF flag and resume original at 0x0204DFF0
    asm.emit(push([0, 1]))
    asm.ldr_lit(0, var_addr)
    asm.emit(mov_imm(1, 0))
    asm.emit(str_imm(1, 0, 4))
    asm.emit(pop([0, 1]))
    asm.b(0x0204DFF0)

    # Hook 2: replace bl 0x020126CC at 0x0204E178 and 0x0204E214
    # On entry: r0 = &struct { u32 dst_tile_buf; u16 code; }
    asm.label("blit_vwf_or_orig")
    asm.emit(push([1, 2, 3, 4, 5, 6, 14]))
    asm.ldr_lit(1, var_addr)
    asm.emit(ldr_imm(2, 1, 4))
    asm.emit(cmp_imm(2, 0))
    asm.b("do_orig_blit", cond=EQ)
    # VWF blit into dst = [r0, #0] (4 NDS 8x8 tiles = 0x80 B)
    asm.emit(and_imm(2, 2, 0xFF))               # glyph idx
    asm.ldr_lit(3, vwf_addr)
    asm.emit(add_imm(3, 3, 96))
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=6))
    asm.emit(add_reg(3, 3, 2, sh_t=0, sh_imm=3)) # r3 = src 12x12 4bpp (6B/row)
    asm.emit(ldr_imm(4, 0, 0))                  # r4 = dst 0x80 B
    # Zero 128 bytes
    asm.emit(mov_imm(5, 0))
    asm.emit(mov_imm(6, 0))
    asm.label("o6_z")
    asm.emit(str_reg(5, 4, 6))
    asm.emit(add_imm(6, 6, 4))
    asm.emit(cmp_imm(6, 0x80))
    asm.b("o6_z", cond=CC)
    # Top 8 rows using 2-byte aligned ldrh/strh (src row stride = 6 is 2B-aligned!)
    asm.emit(mov_imm(5, 0))
    asm.label("o6_top")
    asm.emit(add_reg(1, 4, 5, sh_t=0, sh_imm=2))
    asm.emit(ldrh_imm(6, 3, 0))
    asm.emit(strh_imm(6, 1, 0))
    asm.emit(ldrh_imm(6, 3, 2))
    asm.emit(strh_imm(6, 1, 2))
    asm.emit(ldrh_imm(6, 3, 4))
    asm.emit(strh_imm(6, 1, 0x20))
    asm.emit(add_imm(3, 3, 6))
    asm.emit(add_imm(5, 5, 1))
    asm.emit(cmp_imm(5, 8))
    asm.b("o6_top", cond=CC)
    # Bottom 4 rows using 2-byte aligned ldrh/strh
    asm.emit(mov_imm(5, 0))
    asm.label("o6_bot")
    asm.emit(add_reg(1, 4, 5, sh_t=0, sh_imm=2))
    asm.emit(ldrh_imm(6, 3, 0))
    asm.emit(strh_imm(6, 1, 0x40))
    asm.emit(ldrh_imm(6, 3, 2))
    asm.emit(strh_imm(6, 1, 0x42))
    asm.emit(ldrh_imm(6, 3, 4))
    asm.emit(strh_imm(6, 1, 0x60))
    asm.emit(add_imm(3, 3, 6))
    asm.emit(add_imm(5, 5, 1))
    asm.emit(cmp_imm(5, 4))
    asm.b("o6_bot", cond=CC)
    asm.emit(pop([1, 2, 3, 4, 5, 6, 14]))
    asm.emit(bx_lr())

    asm.label("do_orig_blit")
    asm.emit(pop([1, 2, 3, 4, 5, 6, 14]))
    asm.b(0x020126CC)

    # Hook 3: replace `add r8, r8, #0xC` at 0x0204E230
    asm.label("adv_hook")
    asm.emit(push([0, 1]))
    asm.ldr_lit(0, var_addr)
    asm.emit(ldr_imm(1, 0, 4))
    asm.emit(cmp_imm(1, 0))
    asm.emit(ldr_imm(1, 0, 0, cond=NE))
    asm.emit(mov_imm(1, 12, cond=EQ))
    asm.emit(add_reg(8, 8, 1))
    asm.emit(pop([0, 1]))
    asm.b(0x0204E234)

    code_bytes = asm.finalize()
    buf.extend(code_bytes)
    while len(buf) % 4 != 0:
        buf.append(0)

    # Install hooks in OVL_06
    struct.pack_into("<I", buf, 0x182C, _b(AL, False, 0x0204DFEC, asm.labels["fetch_hook"]))
    struct.pack_into("<I", buf, 0x19B8, _b(AL, True,  0x0204E178, asm.labels["blit_vwf_or_orig"]))
    struct.pack_into("<I", buf, 0x1A54, _b(AL, True,  0x0204E214, asm.labels["blit_vwf_or_orig"]))
    struct.pack_into("<I", buf, 0x1A70, _b(AL, False, 0x0204E230, asm.labels["adv_hook"]))

    # Re-insert tournaments, endroll, and clear stats
    with open(os.path.join(TRANS, "ovl06_courses.json"), "r", encoding="utf-8") as f:
        d6 = json.load(f)

    for e in d6["tournaments"]:
        enc = encode_ascii_with_controls(e["en"]) + b"\x00"
        assert len(enc) <= 0x28, f"Tournament overflow: {e['en']}"
        off = int(e["offset"], 16)
        buf[off : off + 0x28] = enc + b"\x00" * (0x28 - len(enc))

    for e in d6["endroll"]:
        enc = encode_ascii_with_controls(e["en"]) + b"\x00"
        assert len(enc) <= 0x20, f"Endroll overflow: {e['en']}"
        off = int(e["offset"], 16)
        buf[off : off + 0x20] = enc + b"\x00" * (0x20 - len(enc))

    for e in d6["stats"]:
        enc = encode_ascii_with_controls(e["en"]) + b"\x00"
        assert len(enc) - 1 <= e["max_bytes"], f"Stat overflow: {e['en']}"
        off = int(e["offset"], 16)
        buf[off : off + e["max_bytes"] + 1] = enc + b"\x00" * (e["max_bytes"] + 1 - len(enc))

    print(f"OVL_06 patched: {len(d6['tournaments'])} tour + {len(d6['endroll'])} endroll + {len(d6['stats'])} stats | size 0x{len(orig_data):X} -> 0x{len(buf):X} (+{len(buf)-len(orig_data)}B)")
    return bytes(buf), {"fetch_hook": hex(asm.labels["fetch_hook"]), "blit": hex(asm.labels["blit_vwf_or_orig"]), "adv_hook": hex(asm.labels["adv_hook"]), "vwf": hex(vwf_addr)}


def main():
    for ovl_id, fn in [(4, patch_ovl04), (5, patch_ovl05), (6, patch_ovl06)]:
        with open(os.path.join(WORK, "overlays", f"ovl_{ovl_id:02d}.bin"), "rb") as f:
            orig = f.read()
        patched, info = fn(orig)
        print(f"  -> hooks: {info}")
        out_p = os.path.join(WORK, f"ovl_{ovl_id:02d}_patched.bin")
        with open(out_p, "wb") as f:
            f.write(patched)


if __name__ == "__main__":
    main()
