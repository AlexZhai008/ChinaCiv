"""Compare the map's land-cover shares per province (ESA WorldCover samples in world.json) with the official
2023 land-use table (China Statistical Yearbook 2025, table 8-20; land survey series, 千公顷).

Province area = number of the province's land hexes × hex area (25 km pointy-top hex), an approximation.
"""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
HEX_KM2 = 3 * math.sqrt(3) / 2 * 25 ** 2
states = w["states"]
by = {}
for i, own in enumerate(w["owner"]):
    if own < 0 or w["water"][i]:
        continue
    by.setdefault(states[own]["abbr"], []).append(i)

pct = w["pct"]


def mapshare(cells, keys):
    return sum(sum(pct[k][c] for k in keys) for c in cells) / len(cells) / 100


rows = list(csv.DictReader(open(DATA / "landuse_2023.csv", encoding="utf-8")))
print(f"{'省份':<5}{'面积万km²':>8} | {'耕地 官/图':>12} | {'林地 官/图(林+灌)':>16} | {'草地 官/图':>12} | {'建设 官/图':>12} | 主要差异")
diffs = {k: [] for k in ("crop", "forest", "grass", "dev")}
for r in rows:
    cells = by.get(r["province"])
    if not cells:
        print(r["province"], "no hexes")
        continue
    area = len(cells) * HEX_KM2
    off = {k: float(r[k]) * 10 / area for k in r if k != "province"}  # 千公顷 → km², share of area
    m = {"crop": mapshare(cells, ["crop"]), "forest": mapshare(cells, ["forest", "shrub"]),
         "grass": mapshare(cells, ["grass", "pasture"]), "dev": mapshare(cells, ["developed"])}
    o = {"crop": off["cropland"] + off["orchard"], "forest": off["forest"], "grass": off["grassland"],
         "dev": off["builtup"] + off["transport"]}
    for k in diffs:
        diffs[k].append(m[k] - o[k])
    big = [f"{k}{(m[k] - o[k]) * 100:+.0f}" for k in o if abs(m[k] - o[k]) >= 0.15]
    print(f"{r['province']:<5}{area / 1e4:>8.1f} | {o['crop']:>5.0%} /{m['crop']:>5.0%} | {o['forest']:>7.0%} /{m['forest']:>7.0%} | "
          f"{o['grass']:>5.0%} /{m['grass']:>5.0%} | {o['dev']:>5.0%} /{m['dev']:>5.0%} | {' '.join(big)}")
for k, v in diffs.items():
    v = sorted(v)
    print(f"{k}: map minus official, median {v[len(v) // 2] * 100:+.0f} pts, mean |diff| {sum(map(abs, v)) / len(v) * 100:.0f} pts")
