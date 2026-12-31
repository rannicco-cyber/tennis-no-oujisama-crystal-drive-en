"""Audit disassembled ARM32 instructions for all emitted VWF/marquee hooks."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")

for ovl, sites in [
    (4, [(0x0794, 1, "fn1_site"), (0x0E7C, 1, "fn2_site"), (0x206AC20 - RAM_OVL, 22, "fn1_hook"), (0x206AC78 - RAM_OVL, 26, "fn2_hook")]),
    (5, [(0x0C3F4, 1, "line_site"), (0x10E48, 1, "tick_site"), (0x20CBC60 - RAM_OVL, 10, "tick_hook")]),
    (6, [(0x182C, 1, "fetch_site"), (0x19B8, 1, "blit1_site"), (0x1A54, 1, "blit2_site"), (0x1A70, 1, "adv_site"),
         (0x20799E8 - RAM_OVL, 35, "fetch_hook"), (0x2079A74 - RAM_OVL, 42, "blit_hook"), (0x2079B18 - RAM_OVL, 10, "adv_hook")]),
]:
    d = open(os.path.join(WORK, f"ovl_{ovl:02d}_patched.bin"), "rb").read()
    print(f"=== OVL_{ovl:02d} ===")
    for off, cnt, nm in sites:
        print(f"--- {nm} ---")
        dump_fn(d, RAM_OVL, off, cnt)
