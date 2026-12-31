import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
with open(os.path.join(ROOT, "translations", "ovl04_shop.json"), "r", encoding="utf-8") as f:
    d4 = json.load(f)
with open(os.path.join(ROOT, "work", "ovl04_dump.txt"), "w", encoding="utf-8") as f:
    for e in d4:
        f.write(f"{e['id']} ({e['orig_bytes']:2d}/{e['max_bytes']:2d}B): {e['jp']}\n")

with open(os.path.join(ROOT, "translations", "ovl05_unique.json"), "r", encoding="utf-8") as f:
    d5 = json.load(f)
with open(os.path.join(ROOT, "work", "ovl05_dump.txt"), "w", encoding="utf-8") as f:
    for e in d5:
        f.write(f"{e['id']} ({e['count']:4d}x): {e['jp']}\n")

with open(os.path.join(ROOT, "translations", "ovl06_courses.json"), "r", encoding="utf-8") as f:
    d6 = json.load(f)
with open(os.path.join(ROOT, "work", "ovl06_endroll_dump.txt"), "w", encoding="utf-8") as f:
    for e in d6["endroll"]:
        f.write(f"{e['id']}: {e['jp']}\n")
    f.write("--- STATS ---\n")
    for e in d6["stats"]:
        f.write(f"{e['id']} ({e['max_bytes']}B): {repr(e['jp'])}\n")

print("Wrote work/ovl04_dump.txt:", len(d4))
print("Wrote work/ovl05_dump.txt:", len(d5))
print("Wrote work/ovl06_endroll_dump.txt:", len(d6["endroll"]) + len(d6["stats"]))
