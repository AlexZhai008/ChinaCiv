"""Match mapped hydro/nuclear/coal plants to Wikidata items by Chinese name and compare positions (km)."""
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
res = json.loads((ROOT / "web/data/resources.json").read_text(encoding="utf-8"))
wd = json.loads((DATA / "wd_plants.json").read_text(encoding="utf-8"))["results"]["bindings"]


def key(s):
    s = re.sub(r"[（(].*?[）)]", "", s)
    for w in ("国家能源集团", "国家电投", "华能", "大唐", "华电", "国电", "中广核", "中核", "抽水蓄能", "水电站", "水电厂", "核电站",
              "核电厂", "电站", "发电厂", "电厂", "水利枢纽", "枢纽", "工程", "金沙江", "雅砻江", "大渡河", "澜沧江", "乌江", "黄河",
              "红水河", "长江", "黔江", "清江"):
        s = s.replace(w, "")
    return s.strip()


points = {}
for b in wd:
    zh = b.get("zh", {}).get("value")
    if not zh:
        continue
    lon, lat = map(float, re.findall(r"[-\d.]+", b["coord"]["value"])[:2])
    k = key(zh)
    if len(k) >= 2:
        points.setdefault(k, []).append((zh, *proj.forward(lon, lat)))

for t in ("hydro", "nuclear", "coal_plant"):
    out, unmatched = [], 0
    for it in (i for i in res["items"] if i["type"] == t):
        k = key(it["name"].split(";")[0])
        cands = points.get(k) or [p for kk, ps in points.items() if len(kk) >= 2 and (kk in k or k in kk) for p in ps]
        if not cands:
            unmatched += 1
            continue
        d, zh = min((math.hypot(it["x"] - x, it["y"] - y), zh) for zh, x, y in cands)
        out.append((round(d, 1), it["name"], zh))
    out.sort(reverse=True)
    ds = sorted(d for d, _, _ in out)
    if ds:
        print(f"\n{t}: matched {len(out)}, unmatched {unmatched}; median {ds[len(ds) // 2]} km; "
              f"≤5 km {sum(d <= 5 for d in ds)}, ≤15 km {sum(d <= 15 for d in ds)}")
    for row in out[:15]:
        print("  ", row)
