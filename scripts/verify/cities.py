"""Compare each map city's position (cities.json x/y, from DataV centre points) with Wikidata's coordinate for the
item carrying the same administrative code (P442), and check the city sits in a hex of its own prefecture."""
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
from scripts.china_world import load_projection  # noqa: E402

proj = load_projection(ROOT / "data/china_world_index.json")
cities = json.loads((ROOT / "web/data/cities.json").read_text(encoding="utf-8"))
w = json.loads((ROOT / "web/data/world.json").read_text(encoding="utf-8"))
wd = json.loads((DATA / "wd_admin.json").read_text(encoding="utf-8"))["results"]["bindings"]
by_code = {}
for b in wd:
    code = b["code"]["value"].replace(" ", "")
    lon, lat = map(float, re.findall(r"[-\d.]+", b["coord"]["value"])[:2])
    by_code.setdefault(code, []).append((b.get("zh", {}).get("value"), lon, lat))

rows, missing = [], []
for c in cities:
    code = c["id"][:4] if not c["id"].endswith("0000") or c["id"][:2] in ("71", "81", "82") else c["id"][:2]
    code = c["id"][:2] if c["id"][:2] in ("11", "12", "31", "50", "71", "81", "82") else c["id"][:4]
    cands = by_code.get(code)
    if not cands:
        missing.append(c["name"])
        continue
    d, zh = min((math.hypot(c["x"] - x, c["y"] - y), zh) for zh, x, y in
                ((zh, *proj.forward(lon, lat)) for zh, lon, lat in cands))
    own = c["cell"] is not None and c["cell"] >= 0 and w["county"][c["cell"]] >= 0 and \
        w["counties"][w["county"][c["cell"]]]["geoid"] in c.get("counties", [])
    rows.append((round(d, 1), c["name"], zh, own))

ds = sorted(r[0] for r in rows)
q = lambda f: ds[min(len(ds) - 1, int(f * len(ds)))]  # noqa: E731
print(f"{len(rows)} cities compared, {len(missing)} without a Wikidata coordinate: {missing}")
print(f"distance map → Wikidata: median {q(.5)} km, p90 {q(.9)} km, p99 {q(.99)} km; "
      f"≤10 km {sum(d <= 10 for d in ds)}, ≤25 km {sum(d <= 25 for d in ds)}")
print("city hex in its own prefecture:", sum(r[3] for r in rows), "of", len(rows),
      "; not:", [r[1] for r in rows if not r[3]])
for r in sorted(rows, reverse=True)[:25]:
    print("  ", r)
