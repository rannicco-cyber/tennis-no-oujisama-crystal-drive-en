"""Inspect text rendering functions and exact table layouts across OVL_04, OVL_05, OVL_06, ARM9."""
import os
import struct

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")
RAM_OVL = 0x0204C7C0
RAM_ARM9 = 0x02004000


def regs_str(mask):
    names = [f"r{i}" for i in range(13)] + ["sp", "lr", "pc"]
    return "{" + ",".join(names[i] for i in range(16) if (mask >> i) & 1) + "}"


COND = ["eq", "ne", "cs", "cc", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le", "", "nv"]
DP_OPS = ["and", "eor", "sub", "rsb", "add", "adc", "sbc", "rsc", "tst", "teq", "cmp", "cmn", "orr", "mov", "bic", "mvns"]


def dis_arm(word, addr):
    cond = COND[(word >> 28) & 0xF]
    if (word & 0x0FFFFFF0) == 0x012FFF10:
        return f"bx{cond} r{word & 0xF}"
    if (word & 0x0E000000) == 0x0A000000:
        link = "l" if (word & 0x01000000) else ""
        off = word & 0xFFFFFF
        if off & 0x800000:
            off -= 0x1000000
        tgt = (addr + 8 + (off << 2)) & 0xFFFFFFFF
        return f"b{link}{cond} 0x{tgt:08X}"
    if (word & 0x0E000000) == 0x08000000:
        p = (word >> 24) & 1
        u = (word >> 23) & 1
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        w = "!" if (word & (1 << 21)) else ""
        mode = ("i" if u else "d") + ("b" if p else "a")
        op = "ldm" if l else "stm"
        if rn == 13 and op == "stm" and mode == "db" and w:
            return f"push{cond} {regs_str(word & 0xFFFF)}"
        if rn == 13 and op == "ldm" and mode == "ia" and w:
            return f"pop{cond} {regs_str(word & 0xFFFF)}"
        return f"{op}{mode}{cond} r{rn}{w}, {regs_str(word & 0xFFFF)}"
    if (word & 0x0C000000) == 0x04000000:
        i = (word >> 25) & 1
        p = (word >> 24) & 1
        u = (word >> 23) & 1
        b = "b" if (word & (1 << 22)) else ""
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        op = "ldr" if l else "str"
        if not i:
            imm = word & 0xFFF
            sgn = "" if u else "-"
            return f"{op}{b}{cond} r{rd}, [r{rn}, #{sgn}0x{imm:X}]"
        else:
            rm = word & 0xF
            return f"{op}{b}{cond} r{rd}, [r{rn}, r{rm}]"
    if (word & 0x0E000000) == 0x02000000:
        opc = (word >> 21) & 0xF
        s = "s" if (word & (1 << 20)) else ""
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        rot = ((word >> 8) & 0xF) * 2
        imm = word & 0xFF
        val = ((imm >> rot) | (imm << (32 - rot))) & 0xFFFFFFFF if rot else imm
        name = DP_OPS[opc]
        if opc in (0xD, 0xF):
            return f"{name}{s}{cond} r{rd}, #0x{val:X}"
        if opc in (0x8, 0x9, 0xA, 0xB):
            return f"{name}{cond} r{rn}, #0x{val:X}"
        return f"{name}{s}{cond} r{rd}, r{rn}, #0x{val:X}"
    if (word & 0x0E000090) == 0x00000090:
        if (word & 0x0F0000F0) == 0x000000B0 or (word & 0x0F0000F0) == 0x000000D0 or (word & 0x0F0000F0) == 0x000000F0:
            pass
    if (word & 0x0E400F90) == 0x00400090:
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        sh = (word >> 5) & 3
        imm = ((word >> 4) & 0xF0) | (word & 0xF)
        u = "" if (word & (1 << 23)) else "-"
        t = ["", "h", "sb", "sh"][sh]
        op = "ldr" if l else "str"
        return f"{op}{t}{cond} r{rd}, [r{rn}, #{u}0x{imm:X}]"
    if (word & 0x0E000010) == 0x00000000:
        opc = (word >> 21) & 0xF
        s = "s" if (word & (1 << 20)) else ""
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        rm = word & 0xF
        sh_imm = (word >> 7) & 0x1F
        sh_t = ["lsl", "lsr", "asr", "ror"][(word >> 5) & 3]
        sh = f", {sh_t} #{sh_imm}" if sh_imm else ""
        name = DP_OPS[opc]
        if opc in (0xD, 0xF):
            return f"{name}{s}{cond} r{rd}, r{rm}{sh}"
        if opc in (0x8, 0x9, 0xA, 0xB):
            return f"{name}{cond} r{rn}, r{rm}{sh}"
        return f"{name}{s}{cond} r{rd}, r{rn}, r{rm}{sh}"
    return f".word 0x{word:08X}"


def dump_fn(buf, base, off, count=25):
    for i in range(count):
        a = base + off + i * 4
        w = struct.unpack_from("<I", buf, off + i * 4)[0]
        extra = ""
        if (w & 0x0F7F0000) == 0x051F0000 or (w & 0x0F7F0000) == 0x059F0000:
            imm = w & 0xFFF
            sgn = 1 if (w & (1 << 23)) else -1
            paddr = (a + 8 + sgn * imm) - base
            if 0 <= paddr <= len(buf) - 4:
                val = struct.unpack_from("<I", buf, paddr)[0]
                extra = f"  ; =0x{val:08X}"
        print(f"  0x{a:08X} (+0x{off+i*4:05X}): {w:08X}  {dis_arm(w, a)}{extra}")


def inspect_tables():
    # 1. ARM9 UTF-16LE/SJIS font lookup area? Check 0x379B6 and references
    with open(os.path.join(WORK, "arm9.bin"), "rb") as f:
        a9 = f.read()
    print("=== ARM9 @ 0x379B0..0x37A00 ===")
    print(a9[0x379B0:0x37A00].hex())

    # 2. Search ARM9, OVL_04, OVL_05, OVL_06 for SJIS byte range checks (0x81, 0x9F, 0xE0, 0xFC)
    # Specifically cmp rX, #0x81 (E35X0081) or sub rX, rY, #0x81 (E24YX081)
    for name, path, base in [
        ("ARM9", os.path.join(WORK, "arm9.bin"), RAM_ARM9),
        ("OVL_04", os.path.join(WORK, "overlays", "ovl_04.bin"), RAM_OVL),
        ("OVL_05", os.path.join(WORK, "overlays", "ovl_05.bin"), RAM_OVL),
        ("OVL_06", os.path.join(WORK, "overlays", "ovl_06.bin"), RAM_OVL),
    ]:
        with open(path, "rb") as f:
            d = f.read()
        # Look for cmp rX, #0x81 followed within 16 instructions by cmp rX, #0x9f or #0xe0 or #0xfc
        hits = []
        for off in range(0, len(d) - 40, 4):
            w = struct.unpack_from("<I", d, off)[0]
            if (w & 0xFFF0FFFF) == 0xE3500081 or (w & 0xFFF0FFFF) == 0xE3500080 or (w & 0xFFF0F000) == 0xE2400081:
                win = d[off : off + 48]
                # check for 0x9F, 0xE0, 0xFC, 0x7E, 0x5E
                words = struct.unpack_from(f"<{len(win)//4}I", win, 0)
                imms = {ww & 0xFF for ww in words if (ww & 0xFE000000) in (0xE2000000, 0xE3000000)}
                if (0x9F in imms or 0xA0 in imms or 0xE0 in imms or 0x9E in imms or 0xFC in imms):
                    hits.append(off)
        print(f"\n=== {name} SJIS parser candidates: {[hex(h) for h in hits[:10]]} ===")
        for h in hits[:3]:
            dump_fn(d, base, max(0, h - 12), 20)

    # 3. Dump OVL_04 shop_font load area around 0x3284
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    print("\n=== OVL_04 around 0x3200 (shop_font) ===")
    dump_fn(d4, RAM_OVL, 0x31E0, 32)


if __name__ == "__main__":
    inspect_tables()
