"""Calibrate the plateau / alpine split for hexes whose mean elevation is ≥ 2,700 m.

For each such hex: the elevation spread (population std) from the map's own ETOPO1 samples, and from an independent,
denser SRTM-based sample (AWS terrain tiles, 3 km lattice). A threshold on the ETOPO spread is good when the hexes
it calls plateau are also low-relief in SRTM, and vice versa.

usage: python -m scripts.verify.plateau <terrain_aws/7 directory> [etopo csv]
"""
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean, pstdev

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pipeline.build.world import hex_lattice  # noqa: E402
from pipeline.core.hexgrid import HexGrid  # noqa: E402
from scripts.china_world import load_projection, open_relief  # noqa: E402
import math  # noqa: E402

from PIL import Image  # noqa: E402

TILES = Path(sys.argv[1] if len(sys.argv) > 1 else "../chinamap/data/raw/terrain_aws/7")  # iamchina cache, z7
_tiles = {}


def srtm_elev(lon, lat, z=7):
    n = 2 ** z
    fx = (lon + 180) / 360 * n
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    key = (int(fx), int(fy))
    if key not in _tiles:
        p = TILES / str(key[0]) / f"{key[1]}.png"
        a = np.asarray(Image.open(p).convert("RGB"), dtype=np.float64) if p.exists() else None
        _tiles[key] = None if a is None else a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    t = _tiles[key]
    return None if t is None else float(t[min(int((fy % 1) * 256), 255), min(int((fx % 1) * 256), 255)])

etopo = open_relief(Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "data/raw/chinaciv/etopo1-east-asia.csv"))
w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
grid = HexGrid(**w["grid"])
proj = load_projection(ROOT / "data/china_world_index.json")
coarse = [(0.0, 0.0), *hex_lattice(25.0, 9.0)]
dense = [(0.0, 0.0), *hex_lattice(25.0, 3.0)]
cover_name = {c["id"]: c["name"] for c in w["tables"]["cover"]}

rows = []
for i in range(grid.size):
    if w["owner"][i] < 0 or w["water"][i] or w["relief"][i] != 3:
        continue
    cx, cy = grid.center(*grid.col_row(i))
    e = [h for h in etopo([proj.inverse(cx + dx, cy + dy) for dx, dy in coarse]) if h >= -100]
    s = [h for h in (srtm_elev(*proj.inverse(cx + dx, cy + dy)) for dx, dy in dense) if h is not None]
    rows.append((i, pstdev(e), pstdev(s) if len(s) > 3 else None, fmean(e), w["cover"][i]))

e_std = np.array([r[1] for r in rows])
s_std = np.array([r[2] for r in rows if r[2] is not None])
print(f"{len(rows)} hexes ≥ 2,700 m. ETOPO spread p10/p50/p90: {np.percentile(e_std, [10, 50, 90]).round()}; "
      f"SRTM 3 km spread p10/p50/p90: {np.percentile(s_std, [10, 50, 90]).round()}")
print("threshold | plateau hexes | agree with SRTM (same side of the same threshold) | plateau cover mix")
for t in (85, 120, 150, 180, 220, 260):
    plat = [r for r in rows if r[1] < t]
    both = [r for r in rows if r[2] is not None]
    agree = sum((r[1] < t) == (r[2] < t) for r in both) / len(both)
    mix = Counter(cover_name[r[4]] for r in plat).most_common(4)
    print(f"  std < {t:>3} m | {len(plat):>4} ({len(plat) / len(rows):.0%}) | {agree:.1%} | {mix}")
json.dump([dict(cell=r[0], etopo_std=round(r[1]), srtm_std=None if r[2] is None else round(r[2]), mean=round(r[3]))
           for r in rows], open(ROOT / "scripts/verify/data/plateau_spread.json", "w"), indent=0)
