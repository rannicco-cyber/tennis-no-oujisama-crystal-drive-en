"""Check OVL_05 non-icon char OAM setup at 0x0205785C and 0x02057C2C."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")

with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
    d5 = f.read()

print("=== OVL_05 0x0205785C (+0xB09C) ===")
dump_fn(d5, RAM_OVL, 0xB09C, 42)
print("=== OVL_05 0x02057C2C (+0xB46C) ===")
dump_fn(d5, RAM_OVL, 0xB46C, 24)
