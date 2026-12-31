"""Inspect exact string counts and text-box loops in OVL_04, OVL_05, OVL_06, OVL_10."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm_arm import dump_fn, RAM_OVL

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "work")


def count_ovl05():
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()
    # Read the 76 pointers at 0xC254..0xC384
    ptrs = []
    for off in range(0xC254, 0xC384, 4):
        v = struct.unpack_from("<I", d5, off)[0]
        ptrs.append(v - RAM_OVL)
    ptrs_sorted = sorted(set(ptrs))
    print(f"=== OVL_05: {len(ptrs)} profile pointers ({len(ptrs_sorted)} unique) ===")
    total_nonempty = 0
    max_len_b = 0
    max_chars = 0
    for i, base in enumerate(ptrs_sorted):
        end = ptrs_sorted[i + 1] if i + 1 < len(ptrs_sorted) else 0x7A900
        slots = (end - base) // 0x50
        for s in range(slots):
            raw = d5[base + s * 0x50 : base + (s + 1) * 0x50].split(b"\x00", 1)[0]
            if raw:
                total_nonempty += 1
                max_len_b = max(max_len_b, len(raw))
                try:
                    txt = raw.decode("cp932")
                    max_chars = max(max_chars, len(txt))
                except UnicodeDecodeError:
                    pass
    print(f"  Range: 0x{ptrs_sorted[0]:X}..0x7A900 | Non-empty slots: {total_nonempty} | Max bytes: {max_len_b} | Max chars: {max_chars}")

    # Sample first profile (伴田幹也 at 0x2D258)
    print("  First profile (0x2D258):")
    for s in range(22):
        raw = d5[0x2D258 + s * 0x50 : 0x2D258 + (s + 1) * 0x50].split(b"\x00", 1)[0]
        if raw:
            print(f"    [{s:2d}] {raw.decode('cp932', 'replace')!r}")

    # Check if there are other strings in OVL_05 outside 0x2D258..0x7A900
    print("\n=== OVL_05 draw loop @ 0x02058B60 (+0x0C3A0) ===")
    dump_fn(d5, RAM_OVL, 0x0C3A0, 40)


def count_ovl06():
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()
    print("\n=== OVL_06 Tournament Table (0x62C4, stride 0x28) ===")
    # Find how many entries
    for i in range(40):
        off = 0x62C4 + i * 0x28
        if off + 0x28 > len(d6):
            break
        raw = d6[off : off + 0x28].split(b"\x00", 1)[0]
        if i >= 28:
            try:
                print(f"  [{i:2d}] 0x{off:05X}: {raw.decode('cp932')!r}")
            except UnicodeDecodeError:
                print(f"  [{i:2d}] 0x{off:05X}: RAW {raw[:16].hex()}")
                break

    print("\n=== OVL_06 draw loop @ 0x0204E090 (+0x018D0) ===")
    dump_fn(d6, RAM_OVL, 0x018D0, 42)


def count_ovl04():
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()
    print("\n=== OVL_04 String Tables Overview ===")
    # Dump unique CP932 strings in 0x18454..0x1C8E0
    seen = []
    pos = 0x18454
    while pos < len(d4):
        z = d4.find(b"\x00", pos)
        if z == -1:
            break
        chunk = d4[pos:z]
        if len(chunk) >= 2:
            try:
                s = chunk.decode("cp932")
                if all(ord(c) >= 0x20 or c in "\n\r\t" for c in s):
                    jp = sum(1 for c in s if "\u3000" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff" or "\uff01" <= c <= "\uff5e")
                    if jp >= 1 or s in ("SIDE BY SIDE", "BUY", "EXIT"):
                        seen.append((pos, len(chunk), s))
            except UnicodeDecodeError:
                pass
        pos = z + 1
    print(f"  Total candidate strings: {len(seen)}")
    print(f"  Sample dialogue (0x184DC..0x18A92):")
    for off, l, s in seen:
        if 0x184DC <= off <= 0x18700:
            print(f"    0x{off:05X} ({l:2d}B): {s!r}")


if __name__ == "__main__":
    count_ovl05()
    count_ovl06()
    count_ovl04()
