"""Inspect exact instructions around every VWF / marquee hook site in OVL_04, OVL_05, OVL_06."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def main():
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    print("=== OVL_04 fn1 X-advance / blit loop (0x00790..0x00880) ===")
    dump_fn(d4, RAM_OVL, 0x0790, 56)
    print("\n=== OVL_04 fn1 width check (0x009B0..0x00A00) ===")
    dump_fn(d4, RAM_OVL, 0x09B0, 20)
    print("\n=== OVL_04 fn2 loop (0x00E78..0x00F60) ===")
    dump_fn(d4, RAM_OVL, 0x0E78, 56)
    print("\n=== OVL_04 fn2 tail/advance (0x010D0..0x01120) ===")
    dump_fn(d4, RAM_OVL, 0x10D0, 20)

    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()
    print("\n=== OVL_05 draw_profile_lines full loop (0x0C3A0..0x0C4E0) ===")
    dump_fn(d5, RAM_OVL, 0x0C3A0, 80)

    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    print("\n=== OVL_06 draw_string loop (0x017E0..0x01920) ===")
    dump_fn(d6, RAM_OVL, 0x017E0, 80)
    print("\n=== OVL_06 clear stats ref to 0x2B614 (0x015D0..0x01630) ===")
    dump_fn(d6, RAM_OVL, 0x015D0, 24)


if __name__ == "__main__":
    main()
