"""Full ARM32 audit of OVL_05 line_hook, state machine, and OVL_04 dialogue concat check."""
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "tools", "analysis", "disassembly"))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")


def main():
    with open(os.path.join(WORK, "ovl_05_patched.bin"), "rb") as f:
        d5 = f.read()
    # Find line_hook & tick_hook addresses from branches at 0xC3F4 & 0x10E48
    w_line = struct.unpack_from("<I", d5, 0x0C3F4)[0]
    rel = w_line & 0xFFFFFF
    if rel & 0x800000:
        rel -= 0x1000000
    line_ram = RAM_OVL + 0x0C3F4 + 8 + (rel << 2)
    line_off = line_ram - RAM_OVL

    w_tick = struct.unpack_from("<I", d5, 0x10E48)[0]
    rel2 = w_tick & 0xFFFFFF
    if rel2 & 0x800000:
        rel2 -= 0x1000000
    tick_ram = RAM_OVL + 0x10E48 + 8 + (rel2 << 2)
    tick_off = tick_ram - RAM_OVL

    n_words = (tick_off - line_off) // 4
    print(f"=== OVL_05 line_hook @ 0x{line_ram:08X} (+0x{line_off:X}), {n_words} words ===")
    dump_fn(d5, RAM_OVL, line_off, n_words)

    print(f"\n=== OVL_05 tick_hook @ 0x{tick_ram:08X} (+0x{tick_off:X}) ===")
    dump_fn(d5, RAM_OVL, tick_off, 12)

    print("\n=== OVL_05 state machine around 0x0205D5C0..0x0205D680 ===")
    dump_fn(d5, RAM_OVL, 0x10E00, 40)

    # Check if OVL_05 state 0x8 resets/stays at 0x8 or transitions away
    print("\n=== OVL_05 writes to [rX, #0x2] near 0x02056A90..0x02056B80 ===")
    dump_fn(d5, RAM_OVL, 0x0A340, 20)

    # Check OVL_05: verify whether 0x0205D608 is called inside main loop or only on state transition
    for off in range(0x10D00, 0x10E00, 4):
        w = struct.unpack_from("<I", d5, off)[0]
        if (w & 0xFFFF0000) == 0xE92D0000:
            print(f"\nOVL_05 state machine fn starts @ 0x{RAM_OVL+off:08X} (+0x{off:X})")

    # Check OVL_04 dialogue string references in 0x1B000..0x1B1C0
    with open(os.path.join(TRANS, "ovl04_shop.json"), "r", encoding="utf-8") as f:
        d4j = json.load(f)
    print("\n=== OVL_04 dialogue entries (0x18454..0x18A92) ===")
    for e in d4j:
        off = int(e["offset"], 16)
        if 0x184DC <= off <= 0x18A92:
            print(f"  {e['id']} refs={e['refs'][:3]}: JP={e['jp']!r} -> EN={e['en']!r}")

    # Check if any OVL_04/05/06 EN strings contain known typos or suspicious characters
    print("\n=== Glossary consistency check ===")
    with open(os.path.join(TRANS, "glossary.json"), "r", encoding="utf-8") as f:
        gl = json.load(f)
    print("  Taki in glossary:", gl["characters"].get("滝萩之介"))
    with open(os.path.join(TRANS, "ovl05_unique.json"), "r", encoding="utf-8") as f:
        d5j = json.load(f)
    for e in d5j:
        if any(k in e["en"] for k in ("Haginoshuke", "Marutiko", "  ", "Taki")):
            print(f"  OVL_05 {e['id']}: JP={e['jp']!r} -> EN={e['en']!r}")
        # Check for double spaces or mismatched control chars
        jp_ctrl = [c for c in e["jp"] if "\u2460" <= c <= "\u2473" or "\u2160" <= c <= "\u2169"]
        en_ctrl = [c for c in e["en"] if "\u2460" <= c <= "\u2473" or "\u2160" <= c <= "\u2169"]
        if jp_ctrl != en_ctrl:
            print(f"  CTRL MISMATCH {e['id']}: jp={jp_ctrl} en={en_ctrl} | {e['jp']} -> {e['en']}")


if __name__ == "__main__":
    main()
