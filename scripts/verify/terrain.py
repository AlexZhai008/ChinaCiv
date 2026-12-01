"""Cross-check the map's per-hex elevation and relief class (NOAA ETOPO1) against an independent DEM:
AWS Terrain Tiles (terrarium encoding, z7, mostly SRTM-based), cached by the iamchina project.

For every land hex: sample the terrarium DEM densely (3 km lattice), compute mean/std, classify with the same
rule the map uses, and compare with world.json. Prints agreement tables and the largest disagreements.
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean, pstdev

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
from pipeline.build.world import classify_relief, hex_lattice, is_valley_floor  # noqa: E402
from scripts.china_world import load_projection  # noqa: E402
from pipeline.core.hexgrid import HexGrid  # noqa: E402

TILES = Path(sys.argv[1] if len(sys.argv) > 1 else "../chinamap/data/raw/terrain_aws/7")  # iamchina cache
Z = 7
cache = {}


def tile(x, y):
    if (x, y) not in cache:
        p = TILES / str(x) / f"{y}.png"
        if not p.exists():
            cache[(x, y)] = None
        else:
            a = np.asarray(Image.open(p).convert("RGB"), dtype=np.float64)
            cache[(x, y)] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return cache[(x, y)]


def elev(lon, lat):
    n = 2 ** Z
    fx = (lon + 180) / 360 * n
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    t = tile(int(fx), int(fy))
    if t is None:
        return None
    px, py = int((fx % 1) * 256), int((fy % 1) * 256)
    return float(t[min(py, 255), min(px, 255)])


w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
grid = HexGrid(**w["grid"])
proj = load_projection(ROOT / "data/china_world_index.json")
names = ["平原", "丘陵", "山地", "高山"]
offsets_map = [(0.0, 0.0), *hex_lattice(25.0, 9.0)]
offsets_dense = [(0.0, 0.0), *hex_lattice(25.0, 3.0)]

conf_same = Counter()   # (map class, DEM class using the map's 9 km sampling)
conf_dense = Counter()  # (map class, DEM class using 3 km sampling)
diffs, worst = [], []
for i in range(grid.size):
    if w["owner"][i] < 0 or w["water"][i]:
        continue
    cx, cy = grid.center(*grid.col_row(i))
    res = {}
    for key, offs in (("same", offsets_map), ("dense", offsets_dense)):
        hs = [elev(*proj.inverse(cx + dx, cy + dy)) for dx, dy in offs]
        hs = [h for h in hs if h is not None and h >= -100]
        if len(hs) < 3:
            break
        k = classify_relief(max(fmean(hs), 0), pstdev(hs))
        if k in (1, 2) and is_valley_floor(hs):
            k -= 1
        res[key] = (k, fmean(hs))
    if len(res) < 2:
        continue
    m = min(w["relief"][i], 3)  # 高原 (4) and 高山 (3) share the ≥ 2,700 m rule here; scripts/verify/plateau.py checks the split
    conf_same[(m, res["same"][0])] += 1
    conf_dense[(m, res["dense"][0])] += 1
    diffs.append(res["dense"][1] - w["elev"][i])
    if abs(m - res["dense"][0]) >= 2:
        lon, lat = proj.inverse(cx, cy)
        worst.append((i, round(lon, 2), round(lat, 2), names[m], names[res["dense"][0]], w["elev"][i], round(res["dense"][1])))

n = sum(conf_dense.values())
for title, conf in (("same 9 km sampling", conf_same), ("dense 3 km sampling", conf_dense)):
    agree = sum(v for (a, b), v in conf.items() if a == b)
    near = sum(v for (a, b), v in conf.items() if abs(a - b) <= 1)
    print(f"\n{title}: {n} land hexes, exact class agreement {agree / n:.1%}, within one class {near / n:.1%}")
    print("map \\ DEM " + " ".join(f"{x:>6}" for x in names))
    for a in range(4):
        print(f"{names[a]:<8}" + " ".join(f"{conf[(a, b)]:>7}" for b in range(4)))
d = np.array(diffs)
print(f"\nmean elevation, SRTM-based minus ETOPO1: median {np.median(d):.0f} m, "
      f"|diff| p50 {np.percentile(abs(d), 50):.0f} m, p90 {np.percentile(abs(d), 90):.0f} m, p99 {np.percentile(abs(d), 99):.0f} m")
print(f"hexes two or more classes apart: {len(worst)}")
for row in worst[:40]:
    print("  ", row)
