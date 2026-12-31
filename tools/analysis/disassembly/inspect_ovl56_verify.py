"""Verify OVL_05 non-icon return path and state machine, plus OVL_06 OAM details."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def main():
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()

    print("=== OVL_05 0x02056C64: find 'mov r0, #1' returns ===")
    for off in range(0xA4A4, 0xB200, 4):
        w = struct.unpack_from("<I", d5, off)[0]
        if w == 0xE3A00001:
            win = [struct.unpack_from("<I", d5, off + k)[0] for k in range(4, 16, 4)]
            if 0xE8BD4FF0 in win or 0xE12FFF1E in win:
                print(f"  0x{RAM_OVL+off:08X} (+0x{off:X}):")
                dump_fn(d5, RAM_OVL, off - 24, 11)

    print("\n=== OVL_05 0x02057700..0x02057760 (shared tail?) ===")
    dump_fn(d5, RAM_OVL, 0xAF40, 20)

    print("\n=== OVL_05 0x0205D5E0..0x0205D640 (state machine) ===")
    dump_fn(d5, RAM_OVL, 0x10E20, 24)

    print("\n=== OVL_05 0x02058B44: search all writes to [rX, #0x5A] or [rX, #0x5E] in 0xA4A4..0xB200 ===")
    for off in range(0xA4A4, 0xB200, 4):
        w = struct.unpack_from("<I", d5, off)[0]
        if (w & 0x0F5000FF) == 0x014000BE:  # strh r?, [r?, #0x5E]
            print(f"  strh #0x5E @ 0x{RAM_OVL+off:08X}: {w:08X}")
        if (w & 0x0F5000FF) == 0x014000BA:  # strh r?, [r?, #0x5A]
            print(f"  strh #0x5A @ 0x{RAM_OVL+off:08X}: {w:08X}")

    # Also check OVL_05 function 0x02058B44's struct r9 = r10 + 0x774C: where is r9+0x25E initialized?
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    print("\n=== OVL_06: check OAM & tournament draw ===")
    # Search where 0x0204DFA8 caller gets string pointer from 0x02052A5C or 0x02076024
    print("  0x0204E090..0x0204E100 already known. Let's check 0x0204DA40..0x0204DAA8:")
    dump_fn(d6, RAM_OVL, 0x1280, 20)
    print("  Check OVL_06 0x0204DD90..0x0204DDC0 pool users:")
    for off in range(0x1400, 0x15D0, 4):
        w = struct.unpack_from("<I", d6, off)[0]
        if (w & 0x0F7F0000) == 0x059F0000:
            imm = w & 0xFFF
            sgn = 1 if (w & (1 << 23)) else -1
            p = off + 8 + sgn * imm
            if p in (0x15D8, 0x15F4, 0x15F8, 0x15FC):
                print(f"    @0x{RAM_OVL+off:08X} loads pool+0x{p:X}")
    print("  Check ALL refs to 0x02052A84 or 0x02052A5C (+/- 0x100) in OVL_06:")
    for off in range(0, len(d6) - 3, 4):
        v = struct.unpack_from("<I", d6, off)[0]
        if 0x02052980 <= v <= 0x02052B00:
            print(f"    0x{RAM_OVL+off:08X} (+0x{off:X}) = 0x{v:08X}")


if __name__ == "__main__":
    main()
