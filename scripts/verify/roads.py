"""Check mapped national expressways against the official plan's control points.

国家公路网规划 (NDRC/MOT 2022) annex: for each route (G number), the main control points in order. For every
control point that names a prefecture-level unit on the map, test whether the mapped links of that G number touch a
hex in that prefecture (or a neighbouring hex). Routes are only as complete as OpenStreetMap's ref tags and the plan
includes sections still to be built, so a miss is a lead to look at, not proof of an error.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
import sys  # noqa: E402

sys.path.insert(0, str(ROOT))
from pipeline.core.hexgrid import HexGrid  # noqa: E402

pdf = Path(sys.argv[1] if len(sys.argv) > 1 else "../chinamap/data/raw/nhn_plan/国家公路网规划.pdf")  # iamchina cache
text = "".join(p.get_text() for p in pymupdf.open(pdf))
text = re.sub(r"— \d+ —\n序\n号\n路线\n类别\n路线\n编号\n路线起讫点\n主要控制点\n", "", text)
routes = {}
for m in re.finditer(r"(主线|联络线|并行线|环线)\n(G\d+)\n([^\n]+)\n(.*?)(?=\n(?:\d+\n)?(?:主线|联络线|并行线|环线)\n|\n— \d+ —|\Z)",
                     text, re.S):
    kind, ref, ends, ctrl = m.groups()
    pts = [p.strip() for p in re.split(r"[、，]", ctrl.replace("\n", "")) if p.strip()]
    routes.setdefault(ref, (kind, ends, pts))

w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
grid = HexGrid(**w["grid"])
infra = json.loads((ROOT / "web/data/infrastructure.json").read_text(encoding="utf-8"))
cities = json.loads((ROOT / "web/data/cities.json").read_text(encoding="utf-8"))
geoid_city = {g: c["name"] for c in cities for g in c.get("counties", [])}
cell_city = {i: geoid_city.get(w["counties"][k]["geoid"]) for i, k in enumerate(w["county"]) if k >= 0}
names = [c["name"] for c in cities]


def city_of(point):
    point = point.replace("（口岸）", "").replace("（港口）", "")
    hits = [n for n in names if n == point or n.startswith(point) and len(point) >= 2 and
            re.fullmatch(point + r"(市|地区|盟|.*自治州|特别行政区)", n)]
    return hits[0] if len(hits) == 1 else None


touched = defaultdict(set)
for a, b, cls, ref in infra["roads"]:
    for r in str(ref).split(";"):
        for c in (a, b):
            touched[r].add(c)

rows, total, ok = [], 0, 0
for ref, (kind, ends, pts) in routes.items():
    if not re.fullmatch(r"G\d{1,2}", ref):  # main two-digit routes; connectors are many and short
        continue
    cells = touched.get(ref, set())
    near = cells | {n for c in cells for n in grid.neighbours(c)}
    seen_cities = {cell_city.get(c) for c in near}
    miss, checked = [], 0
    for p in pts:
        city = city_of(p)
        if not city:
            continue
        checked += 1
        if city not in seen_cities:
            miss.append(p)
    total += checked
    ok += checked - len(miss)
    rows.append((ref, ends, checked, len(miss), len(cells), miss))

print(f"plan routes parsed: {len(routes)}; two-digit routes checked: {len(rows)}")
print(f"prefecture control points on the mapped route: {ok}/{total} = {ok / total:.1%}")
for ref, ends, n, k, ncell, miss in sorted(rows, key=lambda r: -r[3] / max(r[2], 1)):
    if k:
        print(f"  {ref:<5} {ends:<14} {n - k}/{n} control cities touched; map hexes {ncell}; missing: {'、'.join(miss)}")
