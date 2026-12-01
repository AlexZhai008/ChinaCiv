"""For each official HSR line record (国铁集团/新华社/人民日报 opening reports, iamchina hsr_official), check that the
map's rail links connect the two end cities, and compare the shortest mapped path with the official length."""
import heapq
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
from pipeline.core.hexgrid import HexGrid  # noqa: E402

w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
grid = HexGrid(**w["grid"])
infra = json.loads((ROOT / "web/data/infrastructure.json").read_text(encoding="utf-8"))
cities = json.loads((ROOT / "web/data/cities.json").read_text(encoding="utf-8"))
hsr = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "../chinamap/data/interim/hsr_official.json").read_text(encoding="utf-8"))  # iamchina
hsr = hsr.get("data", hsr)["hsr"]

center = lambda c: grid.center(*grid.col_row(c))  # noqa: E731
adj = defaultdict(list)
for a, b, tier in infra["rail"]:
    (x1, y1), (x2, y2) = center(a), center(b)
    d = math.hypot(x1 - x2, y1 - y2)
    adj[a].append((b, d))
    adj[b].append((a, d))


def city(name):
    hits = [c for c in cities if name and c["name"].startswith(name)]
    return hits[0] if hits else None


def near_cells(c, rings=1):
    cells = {c["cell"]}
    for _ in range(rings):
        cells |= {n for x in cells for n in grid.neighbours(x)}
    return [x for x in cells if x in adj]


def path_len(src, dst):
    dist = {s: 0.0 for s in src}
    pq = [(0.0, s) for s in src]
    goal = set(dst)
    while pq:
        d, u = heapq.heappop(pq)
        if u in goal:
            return d
        if d > dist.get(u, 1e18):
            continue
        for v, e in adj[u]:
            if d + e < dist.get(v, 1e18):
                dist[v] = d + e
                heapq.heappush(pq, (d + e, v))
    return None


rows, skipped = [], []
for r in hsr:
    if r.get("segment"):
        continue
    a, b = city(r["from"]), city(r["to"])
    if not a or not b:
        skipped.append((r["official_name"], r["from"], r["to"]))
        continue
    d = path_len(near_cells(a), near_cells(b))
    rows.append((r["official_name"], r["from"], r["to"], r["length_km"], None if d is None else round(d)))

ok = [x for x in rows if x[4] is not None]
print(f"{len(rows)} official lines checked ({len(skipped)} skipped: end city not a map city {skipped[:6]})")
print(f"connected on the map: {len(ok)}/{len(rows)}")
for name, f, t, L, d in rows:
    flag = "NOT CONNECTED" if d is None else ("" if 0.75 <= d / L <= 1.25 else f"ratio {d / L:.2f}")
    if flag:
        print(f"  {name} {f}–{t}: official {L} km, map path {d} km  {flag}")
ratios = sorted(d / L for _, _, _, L, d in ok)
print(f"map path ÷ official length: median {ratios[len(ratios) // 2]:.2f}")
