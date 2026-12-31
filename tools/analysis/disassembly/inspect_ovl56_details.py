"""Verify exact OVL_05 tile-idx/frame-loop details and OVL_06 OAM buffer capacity."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def main():
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()
    print("=== OVL_05 0x02056C64 return path (check last 20 instrs before 0x02057120) ===")
    # Check 0x020570E0..0x02057140
    dump_fn(d5, RAM_OVL, 0x0A92C, 20)
    # Check how r9+0x25E (r10+0x774C+0x25E = r10+0x79AA) is used elsewhere in OVL_05
    # Also find callers of 0x02056A.. (the function calling 0x02058B44 @ 0x02056B08)
    for off in range(0x0A340, 0x09E00, -4):
        w = struct.unpack_from("<I", d5, off)[0]
        if (w & 0xFFFF0000) == 0xE92D0000:
            print(f"OVL_05 caller-of-draw starts @ 0x{RAM_OVL+off:08X} (+0x{off:X})")
            break
    # Check OVL_05 main loop / VBlank counter references (search ARM9 0x0200..0x0204 global ptrs in OVL_05)
    print("=== OVL_05: check if 0x02058B44's callee 0x02056C64 modifies [r9+0x25E] ===")
    # Search for 0x5E halfword loads/stores in 0xA4A4..0xB000
    hits = []
    for off in range(0xA4A4, 0xB000, 4):
        w = struct.unpack_from("<I", d5, off)[0]
        if (w & 0x0F7000FF) in (0x015000BE, 0x014000BE) or (w & 0x0E000FFF) == 0x0000005E:
            hits.append(hex(RAM_OVL + off))
    print("  0x5E refs in 0x02056C64:", hits[:10])
    # Also check 0x25E / 0x200+0x5E: look at 0x02058C10..0x02058C24
    # E2890C02 = add r0, r9, #0x200; E1D015BE = ldrh r1, [r0, #0x5E]!
    # And E1C0B5BE = strh r11, [r0, #0x5E]
    # So 0x02058B44 ITSELF handles the 0x5E tile_idx wrap! What sets [r0, #0x5E]?
    print("=== OVL_05: 0x02056C64 call args @ 0x02058BFC..0x02058C2C ===")
    print("  r0 = line_idx (r5 & 0xFFFF), r1 = char_code, r2 = col (r8)? No, check:")
    dump_fn(d5, RAM_OVL, 0x0C430, 14)

    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    print("\n=== OVL_06 callers of 0x0204DFA8 (context) ===")
    for addr in [0x012F0, 0x01330, 0x01410, 0x014DC]:
        dump_fn(d6, RAM_OVL, max(0, addr - 8), 8)
    print("\n=== OVL_06 around 0x01200..0x01250 (check 0x11C4/0x11C8/0x11D0 init) ===")
    for off in range(0, 0x2000, 4):
        w = struct.unpack_from("<I", d6, off)[0]
        if (w & 0x0FFF0000) in (0x059F0000,) and (w & 0xFFF) < 0x400:
            pass
    # Search for literal 0x11D0 or 0x11C8 in OVL_06
    for val in [0x11C4, 0x11C8, 0x11D0, 0x11D8, 0x19D8]:
        hits = [hex(RAM_OVL + i) for i in range(0, len(d6) - 3, 4) if struct.unpack_from("<I", d6, i)[0] == val]
        print(f"  OVL_06 const 0x{val:X}: {hits[:8]}")


if __name__ == "__main__":
    main()
