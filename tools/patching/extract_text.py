"""Extract all translatable strings from OVL_04, OVL_05, OVL_06, and NDS banner into translations/*.json."""
import json
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, "work")
TRANS = os.path.join(ROOT, "translations")
RAM_OVL = 0x0204C7C0


def extract_banner():
    with open(os.path.join(WORK, "banner.bin"), "rb") as f:
        b = f.read()
    slots = []
    langs = ["JP", "EN", "FR", "DE", "IT", "ES"]
    for i, lang in enumerate(langs):
        raw = b[0x240 + i * 0x100 : 0x240 + (i + 1) * 0x100]
        jp = raw.decode("utf-16le", errors="ignore").split("\x00", 1)[0]
        slots.append({"lang": lang, "offset": 0x240 + i * 0x100, "jp": jp, "en": jp})
    out = os.path.join(TRANS, "banner.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(slots, f, indent=2, ensure_ascii=False)
    print(f"banner.json: {len(slots)} language slots")


def extract_ovl04():
    with open(os.path.join(WORK, "overlays", "ovl_04.bin"), "rb") as f:
        d4 = f.read()

    # Collect all pointer-referenced strings in 0x18400..end
    str_map = {}  # tgt_off -> {"refs": [...], "jp": str, "max_bytes": int}
    for off in range(0, len(d4) - 3, 4):
        v = struct.unpack_from("<I", d4, off)[0]
        if RAM_OVL + 0x18400 <= v < RAM_OVL + len(d4):
            tgt = v - RAM_OVL
            z = d4.find(b"\x00", tgt)
            if z != -1 and 1 <= z - tgt <= 200:
                raw = d4[tgt:z]
                try:
                    s = raw.decode("cp932")
                    if all(ord(c) >= 0x20 or c in "\n\r\t" for c in s):
                        # compute padded capacity up to next 4-byte aligned non-zero or next pointer target
                        if tgt not in str_map:
                            str_map[tgt] = {"refs": [], "jp": s, "orig_bytes": len(raw)}
                        str_map[tgt]["refs"].append(off)
                except UnicodeDecodeError:
                    pass

    # Filter out any non-text false positives (check if bytes are part of code/struct)
    sorted_tgts = sorted(str_map.keys())
    entries = []
    for idx, tgt in enumerate(sorted_tgts):
        info = str_map[tgt]
        # compute gap to next target or end of string block (padded to 4 bytes minus 1 for null)
        z = tgt + info["orig_bytes"]
        pad_end = z + 1
        while pad_end < len(d4) and d4[pad_end] == 0:
            pad_end += 1
        max_b = max(info["orig_bytes"], pad_end - tgt - 1)
        entries.append({
            "id": f"ovl04_{tgt:05X}",
            "offset": f"0x{tgt:05X}",
            "refs": [f"0x{r:05X}" for r in info["refs"]],
            "orig_bytes": info["orig_bytes"],
            "max_bytes": max_b,
            "jp": info["jp"],
            "en": "",
        })

    # Also check if there are any unreferenced CP932 strings in 0x18454..0x1C8E0
    referenced_ranges = [(tgt, tgt + str_map[tgt]["orig_bytes"] + 1) for tgt in sorted_tgts]
    def is_ref(pos):
        return any(a <= pos < b for a, b in referenced_ranges)

    extras = []
    pos = 0x18454
    while pos < len(d4):
        z = d4.find(b"\x00", pos)
        if z == -1:
            break
        chunk = d4[pos:z]
        if len(chunk) >= 2 and not is_ref(pos):
            try:
                s = chunk.decode("cp932")
                jp = sum(1 for c in s if "\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff")
                if jp >= 2 and all(ord(c) >= 0x20 for c in s):
                    extras.append((hex(pos), s))
            except UnicodeDecodeError:
                pass
        pos = z + 1

    out = os.path.join(TRANS, "ovl04_shop.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
    print(f"ovl04_shop.json: {len(entries)} unique pointer-referenced strings | unreferenced JP extras: {len(extras)}")
    for e in extras[:10]:
        print(f"  EXTRA: {e}")


def extract_ovl05():
    with open(os.path.join(WORK, "overlays", "ovl_05.bin"), "rb") as f:
        d5 = f.read()

    ptrs = [struct.unpack_from("<I", d5, off)[0] - RAM_OVL for off in range(0xC254, 0xC384, 4)]
    ptrs_sorted = sorted(set(ptrs))

    # Build both a unique-string dictionary (for clean, consistent translation!) AND a slot index list
    unique_jp = {}
    slots = []
    for i, base in enumerate(ptrs_sorted):
        end = ptrs_sorted[i + 1] if i + 1 < len(ptrs_sorted) else 0x7A900
        # Wait: check actual tail slots beyond 0x7A900
        for off in range(base, end, 0x50):
            raw = d5[off : off + 0x50].split(b"\x00", 1)[0]
            if not raw:
                continue
            jp = raw.decode("cp932")
            slots.append({"offset": f"0x{off:05X}", "jp": jp})
            unique_jp[jp] = unique_jp.get(jp, 0) + 1

    # Check tail from 0x7A900 to 0x7B000
    tail_slots = 0
    for off in range(0x7A900, 0x7B000, 0x50):
        raw = d5[off : off + 0x50].split(b"\x00", 1)[0]
        if raw and raw != b"\x87\x40":
            try:
                jp = raw.decode("cp932")
                tail_slots += 1
                print(f"  OVL_05 tail 0x{off:05X}: {jp!r}")
            except UnicodeDecodeError:
                pass

    unique_list = []
    for idx, (jp, count) in enumerate(sorted(unique_jp.items(), key=lambda x: (-x[1], x[0]))):
        unique_list.append({
            "id": f"ovl05_u{idx:03d}",
            "count": count,
            "jp": jp,
            "en": "",
        })

    out_u = os.path.join(TRANS, "ovl05_unique.json")
    out_s = os.path.join(TRANS, "ovl05_slots.json")
    with open(out_u, "w", encoding="utf-8") as f:
        json.dump(unique_list, f, indent=2, ensure_ascii=False)
    with open(out_s, "w", encoding="utf-8") as f:
        json.dump(slots, f, indent=2, ensure_ascii=False)
    print(f"ovl05_unique.json: {len(unique_list)} unique strings covering {len(slots)} slots (tail non-empty: {tail_slots})")


def extract_ovl06():
    with open(os.path.join(WORK, "overlays", "ovl_06.bin"), "rb") as f:
        d6 = f.read()

    tournaments = []
    for i in range(36):
        off = 0x62C4 + i * 0x28
        raw = d6[off : off + 0x28].split(b"\x00", 1)[0]
        jp = raw.decode("cp932")
        tournaments.append({
            "id": f"ovl06_tour_{i:02d}",
            "offset": f"0x{off:05X}",
            "max_bytes": 0x27,
            "jp": jp,
            "en": "",
        })

    # Endroll lines @ 0x29864..0x2B300 (stride 0x20)
    endroll = []
    for off in range(0x29864, 0x2B300, 0x20):
        raw = d6[off : off + 0x20].split(b"\x00", 1)[0]
        if raw:
            jp = raw.decode("cp932")
            endroll.append({
                "id": f"ovl06_end_{off:05X}",
                "offset": f"0x{off:05X}",
                "max_bytes": 0x1F,
                "jp": jp,
                "en": "",
            })

    # Clear stats printf strings @ 0x2B614, 0x2B634, 0x2B64C
    stats = []
    for label, off, max_b in [
        ("clear_time", 0x2B614, 0x1F),
        ("rackets_blown", 0x2B634, 0x17),
        ("clear_bonus", 0x2B64C, 0x1F),
    ]:
        raw = d6[off:].split(b"\x00", 1)[0]
        stats.append({
            "id": f"ovl06_stat_{label}",
            "offset": f"0x{off:05X}",
            "max_bytes": max_b,
            "jp": raw.decode("cp932"),
            "en": "",
        })

    out = os.path.join(TRANS, "ovl06_courses.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"tournaments": tournaments, "endroll": endroll, "stats": stats}, f, indent=2, ensure_ascii=False)
    print(f"ovl06_courses.json: {len(tournaments)} tournaments, {len(endroll)} endroll lines, {len(stats)} stat format strings")


if __name__ == "__main__":
    os.makedirs(TRANS, exist_ok=True)
    extract_banner()
    extract_ovl04()
    extract_ovl05()
    extract_ovl06()
