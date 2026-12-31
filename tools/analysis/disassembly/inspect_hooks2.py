"""Inspect remaining details around OVL_04, OVL_05, OVL_06 hook sites and callers."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def find_callers(buf, target_ram):
    hits = []
    for off in range(0, len(buf) - 4, 4):
        w = struct.unpack_from("<I", buf, off)[0]
        if (w & 0x0F000000) == 0x0B000000:
            rel = w & 0xFFFFFF
            if rel & 0x800000:
                rel -= 0x1000000
            if RAM_OVL + off + 8 + (rel << 2) == target_ram:
                hits.append(off)
    return hits


def main():
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    print("=== OVL_04 fn1 header (0x00504..0x00540) ===")
    dump_fn(d4, RAM_OVL, 0x0504, 16)
    print("=== OVL_04 fn1 pre-loop (0x00740..0x00768) ===")
    dump_fn(d4, RAM_OVL, 0x0740, 10)
    print("=== OVL_04 fn2 loop entry & end (0x00E68..0x00E90) ===")
    dump_fn(d4, RAM_OVL, 0x0E68, 10)
    print("=== OVL_04 fn2 post-blit (0x01090..0x010E0) ===")
    dump_fn(d4, RAM_OVL, 0x1090, 20)
    print("=== OVL_04 fn2 width/spacing store @ 0x00F80..0x00FCC ===")
    print("  fn2 @ 0x00F8C = E1DD03F6 -> ldrsh r0, [sp, #0x36]")
    print("  fn2 @ 0x00F90 = E1DDE3F4 -> ldrsh r14, [sp, #0x34]")
    # Check 0x0204D8EC (shop_font_lookup) caller regs and spacing field [r1+0x14]
    print("=== OVL_04 fn1 @ 0x00780..0x007D8 check E1CD24BC = strh r2, [sp, #0x4C] ===")
    print("  fn1 @ 0x00804 = E1DD04FE -> ldrsh r0, [sp, #0x4E] (height)")
    print("  fn1 @ 0x00808 = E1DDB4FC -> ldrsh r11, [sp, #0x4C] (width)")

    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()
    # Find start of draw_profile_lines
    start = None
    for off in range(0x0C3A0, 0x0C200, -4):
        w = struct.unpack_from("<I", d5, off)[0]
        if (w & 0xFFFF0000) == 0xE92D0000:
            start = off
            break
    print(f"\n=== OVL_05 draw_profile_lines start @ 0x{RAM_OVL+start:08X} (+0x{start:X}) ===")
    dump_fn(d5, RAM_OVL, start, 16)
    callers = find_callers(d5, RAM_OVL + start)
    print("  Callers:", [hex(RAM_OVL + c) for c in callers])
    for c in callers[:3]:
        print(f"  Caller context @ 0x{RAM_OVL+c:08X}:")
        dump_fn(d5, RAM_OVL, max(0, c - 16), 12)
    # Check what 0x02058B60's r10 / r9 / tile buffer at r10+0x280 looks like
    # Also check OVL_05 main loop / VBlank / frame counter refs (e.g. VBlank IRQ counter or frame counter in ARM9!)

    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    print("\n=== OVL_06 draw_string tail (0x01A30..0x01AA0) ===")
    dump_fn(d6, RAM_OVL, 0x1A30, 28)
    c6 = find_callers(d6, RAM_OVL + 0x17E8)
    print("  OVL_06 draw_string (0x0204DFA8) callers:", [hex(RAM_OVL + c) for c in c6])
    # Check refs to 0x2B614 (clear time)
    for tgt in [0x02077DD4, 0x02077DF4, 0x02077E0C]:
        pat = struct.pack("<I", tgt)
        hits = [hex(RAM_OVL + i) for i in range(0, len(d6) - 3, 4) if d6[i : i + 4] == pat]
        print(f"  OVL_06 ref to 0x{tgt:08X}: {hits}")


if __name__ == "__main__":
    main()
