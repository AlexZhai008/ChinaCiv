"""Cross-check mapped hydro and coal plant positions (2025 China plant dataset → resources.json) against an
independent source: WRI Global Power Plant Database v1.3 (China rows). For each mapped plant, the nearest GPPD
plant of the same fuel: distance (km on the map projection) and capacities. Also the reverse: large GPPD hydro
plants with no mapped plant nearby.
"""
import csv
import io
import json
import math
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
from scripts.china_world import load_projection  # noqa: E402

proj = load_projection(ROOT / "data/china_world_index.json")
res = json.loads((ROOT / "web/data/resources.json").read_text(encoding="utf-8"))
z = zipfile.ZipFile(next((ROOT / "data/raw/cn_gppd_nuclear").glob("*.zip")))
name = next(n for n in z.namelist() if n.endswith("global_power_plant_database.csv"))
rows = [r for r in csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8")) if r["country"] in ("CHN", "TWN")]
gppd = {}
for r in rows:
    x, y = proj.forward(float(r["longitude"]), float(r["latitude"]))
    gppd.setdefault(r["primary_fuel"], []).append((x, y, float(r["capacity_mw"]), r["name"]))
print({k: len(v) for k, v in gppd.items() if k in ("Hydro", "Coal", "Nuclear")})

for t, fuel, big in (("hydro", "Hydro", 1000), ("coal_plant", "Coal", 2000), ("nuclear", "Nuclear", 1000)):
    items = [i for i in res["items"] if i["type"] == t]
    ds = []
    far = []
    for it in items:
        d, g = min((math.hypot(it["x"] - gx, it["y"] - gy), (gx, gy, mw, n)) for gx, gy, mw, n in gppd[fuel])
        ds.append(d)
        if d > 15:
            far.append((round(d), it["name"], it["value"], g[3], round(g[2])))
    ds.sort()
    pct = lambda q: ds[min(len(ds) - 1, int(q * len(ds)))]  # noqa: E731
    print(f"\n{t}: {len(items)} mapped; nearest GPPD {fuel} plant: median {pct(.5):.1f} km, p90 {pct(.9):.1f} km; "
          f"{sum(d <= 5 for d in ds)} within 5 km, {sum(d <= 15 for d in ds)} within 15 km")
    for f in sorted(far, reverse=True)[:25]:
        print("   far:", f)
    # Reverse: big GPPD plants with no mapped plant of that type within 15 km.
    miss = []
    for gx, gy, mw, n in gppd[fuel]:
        if mw >= big and not any(math.hypot(gx - i["x"], gy - i["y"]) <= 15 for i in items):
            miss.append((round(mw), n))
    print(f"   GPPD {fuel} ≥{big} MW with no mapped site within 15 km: {len(miss)}", sorted(miss, reverse=True)[:20])
