"""Tile resources for China: the large power plants and the shale plays, placed on the hex map.

The China counterpart of pipeline/build/resources.py, writing the same resources.json contract (see
docs/DATA_CONTRACTS.md). As upstream, only meaningful sites count: single plants (coal, gas, hydro)
need a size threshold, every nuclear plant counts, and wind and solar are summed per hex first because
a large base is filed as many projects. China's fleet is several times the US one, so the thresholds
are higher than upstream's to keep a comparable number of icons. Shale plays are thinned to the same
regular lattice of hexes (about one in four), using upstream's helpers.

Not built (no openly licensed China source with coordinates and size): coal and metal mines, battery
storage and pumped storage. Global Energy Monitor's coal-mine tracker would fill the first; it needs
a registration form, so it is not fetched automatically.
"""

from __future__ import annotations

import re
from collections import defaultdict

from pipeline.build.resources import _on_lattice, _settle, _t, _wmean, summarize
from pipeline.core.geo import Shape
from pipeline.core.store import load_interim

from ._china import ChinaMap, read_web, write_web

REQUIRES = ["cn_power_plants", "cn_gppd_nuclear", "cn_shale_plays"]
PRODUCES = ["resources.json", "states.json"]  # states.json: each province's mapped capacity (`energy`)

PLANT_MIN = {"coal": 2000, "oil/gas": 1500, "hydropower": 1000}  # MW, single plants
CLUSTER_MIN = {"wind": 1000, "solar": 1000}  # MW summed per hex
TYPE_OF = {"nuclear": "nuclear", "hydropower": "hydro", "coal": "coal_plant", "oil/gas": "gas_plant",
           "wind": "wind", "solar": "solar"}
SRC = "cn_power_plants"
OFFSHORE_RINGS = 3
PLACEHOLDER_AREAS = 3
NUCLEAR_MIN = 100  # MW; drops the 20 MW experimental fast reactor
NUCLEAR_MERGE_KM = 15
# GPPD coal plants of 2,000 MW or more that the 2025 dataset lacks (all coastal), with their Chinese names.
# Added only when the 2025 dataset has less than half that capacity within COAL_MERGE_KM.
COAL_MERGE_KM = 10
COAL_ZH = {
    "Taizhong Taichung": "台中发电厂", "Waigaoqiao power station": "外高桥电厂", "Guodian Beilun power station": "国电北仑电厂",
    "Guohua Taishan power station": "国华台山电厂", "Jiaxing power station": "嘉兴电厂", "Ninghai power station": "国华宁海电厂",
    "Houshi power station": "后石电厂", "Huaneng Yuhuan power station": "华能玉环电厂", "Mailao": "麦寮电厂",
    "Huaneng Haimen power station": "华能海门电厂", "Castle Peak power station": "青山发电厂",
    "Shidongkou power station": "石洞口电厂", "Suizhong power station": "绥中电厂", "SDIC Qinzhou power station": "国投钦州电厂",
    "Chaozhou Sanbaimen power station": "潮州三百门电厂", "Fujian Hongshan power station": "鸿山热电厂",
    "Guangdong Huilai power station": "惠来电厂", "Tianjin Beijiang power station": "北疆电厂",
    "Meizhou Wan power station": "湄洲湾电厂", "Huaneng Fuzhou power station": "华能福州电厂", "Lusigang power station": "吕四港电厂",
    "Fangchenggang Coal": "防城港电厂", "Datang Ningde power station": "大唐宁德电厂", "Huanghua Cangzhou power station": "沧州黄骅电厂",
    "Shanwei Honghaiwan power station": "红海湾电厂", "Yangxi Zhujiang power station": "阳西电厂",
    "Zheneng Wenzhou power station": "浙能温州电厂", "Zheneng Yueqing power station": "浙能乐清电厂", "CKI Lamma power station": "南丫发电厂",
    "Datang Wushashan power station": "大唐乌沙山电厂", "Fuzhou Kemen power station": "可门电厂", "Hsinta (coal)": "兴达发电厂",
    "Rizhao power station": "日照电厂", "Binhai Port Unit 1": "滨海港电厂", "Guohua Shouguang power station": "国华寿光电厂",
    "Huarun Cangnan power station": "华润苍南电厂", "Shanghai Caojing power station": "漕泾电厂",
    "Zhejiang Taizhou-2 power station": "台州第二发电厂", "Zheneng Liuheng power station": "浙能六横电厂",
}
# GPPD hydro plants of 1,000 MW or more that the 2025 dataset lacks (checked one by one; GPPD's "Gongzui" 2,100 MW
# is left out: the 2025 dataset has 龚嘴 at its actual 770 MW).
HYDRO_ZH = {"Pushihe": "蒲石河抽水蓄能电站", "Ming-Tan": "明潭抽水蓄能电站", "Ming-Hu": "明湖抽水蓄能电站"}
NUCLEAR_ZH = {"Changjiang": "昌江核电站", "Daya Bay": "大亚湾核电站", "Fangchenggang": "防城港核电站",
              "Fangjiashan": "方家山核电站", "Fuqing": "福清核电站", "Hongyanhe": "红沿河核电站", "Ling Ao": "岭澳核电站",
              "Ningde": "宁德核电站", "Qinshan 2": "秦山第二核电站", "Tianwan": "田湾核电站", "Yangjiang": "阳江核电站"}

CLUSTER = "Projects are summed per hex, since a large base is filed as many projects."
TYPES = [
    _t("nuclear", "Nuclear plant", "energy", "☢️", "#e8d44d", "MW",
       "Nuclear power plants in the 2025 China plant dataset, plus those only in WRI's Global Power Plant Database "
       f"(2021) at least {NUCLEAR_MIN} MW. Value is the installed capacity listed; plants and units newer than those "
       "sources are missing, so this undercounts China's fleet.", SRC),
    _t("hydro", "Hydroelectric dam", "energy", "💧", "#3fa7d6", "MW",
       f"Hydropower plants of at least {PLANT_MIN['hydropower']:,} MW installed capacity. Value is the whole plant. "
       "Three pumped-storage plants missing from the 2025 China dataset are added from WRI's Global Power Plant Database "
       "(2021).", SRC),
    _t("coal_plant", "Coal power plant", "energy", "🏭", "#5a5a5a", "MW",
       f"Coal plants of at least {PLANT_MIN['coal']:,} MW installed capacity, the phases of one plant summed. "
       "Value is the whole plant. The 2025 China dataset lacks most large coastal coal plants: those are added from WRI's "
       "Global Power Plant Database (2021).", SRC),
    _t("gas_plant", "Gas power plant", "energy", "⚡", "#f08a24", "MW",
       f"Gas and oil plants of at least {PLANT_MIN['oil/gas']:,} MW installed capacity. Value is the whole plant.", SRC),
    _t("wind", "Wind farms", "energy", "🌬️", "#9fd8cb", "MW",
       f"Wind capacity, shown where a hex totals at least {CLUSTER_MIN['wind']:,} MW. {CLUSTER} "
       f"Offshore farms are placed on the nearest coastal hex (up to {OFFSHORE_RINGS} hexes away). Projects the source "
       "places at a shared stand-in point (a province centroid) are left out: about a sixth of the listed wind "
       "capacity.", SRC),
    _t("solar", "Solar farms", "energy", "☀️", "#ffc93c", "MW",
       f"Utility-scale solar capacity, shown where a hex totals at least {CLUSTER_MIN['solar']:,} MW "
       f"(rooftop solar is not included). {CLUSTER}", SRC),
    _t("oil", "Oil (shale play)", "energy", "🛢️", "#3a2f2a", "km² play area",
       "Hexes inside a shale-oil play of EIA/ARI's 2013 world assessment (Songliao, Junggar, Tarim), thinned to about "
       "one hex in four. Outlines are prospective geological plays, not production; value is the play's area.",
       "cn_shale_plays"),
    _t("gas", "Natural gas (shale play)", "energy", "🔥", "#8fb3c9", "km² play area",
       "Hexes inside a shale-gas play of EIA/ARI's 2013 world assessment (Sichuan, Jianghan, Subei, Tarim), thinned "
       "to about one hex in four. Outlines are prospective geological plays, not production; value is the play's area.",
       "cn_shale_plays"),
]
RANK = {t["id"]: i for i, t in enumerate(TYPES)}
PHASE = re.compile(r"(（[^）]*）|\([^)]*\)|[一二三四五六七八九十\d]+期.*|扩建.*|改扩建.*|[#＃]\d.*)$")


# Chinese names for the EIA/ARI plays, basins and stratigraphic ages (the source is in English).
PLAY_ZH = {"Permian": "二叠系", "Qiongzhusi": "筇竹寺组", "Longmaxi": "龙马溪组", "Niutitang/Shuijintuo": "牛蹄塘组／水井沱组",
           "Qixia/Maokou": "栖霞组／茅口组", "Ketuer": "柯吐尔组", "Pingdiquan/Lucaogou": "平地泉组／芦草沟组",
           "Qingshankou": "青山口组", "Mufushan": "幕府山组", "Wufeng/Gaobiajian": "五峰组／高家边组",
           "Upper Permian": "上二叠统", "Lower Ordovician": "下奥陶统", "Middle-Upper Ordovician": "中—上奥陶统",
           "Lower Cambrian": "下寒武统"}
BASIN_ZH = {"Sichuan": "四川盆地", "Jianghan": "江汉盆地", "Tarim": "塔里木盆地", "Junggar": "准噶尔盆地",
            "Songliao": "松辽盆地", "Greater Subei": "苏北盆地"}
AGE_ZH = {"Permian": "二叠系", "Lower Cambrian": "下寒武统", "Lower Silurian": "下志留统", "Lower Triassic": "下三叠统",
          "Triassic": "三叠系", "Cretaceous": "白垩系", "Cambrian": "寒武系", "Upper Ordovician-Lower Siluran": "上奥陶统—下志留统",
          "Upper Permian": "上二叠统", "Lower Ordovician": "下奥陶统", "Middle-Upper Ordovician": "中—上奥陶统"}
HAN = re.compile(r"[一-鿿]")


def _zh_name(name: str) -> str:
    """Dataset names keep their language; only the English unit label inside a Chinese name is converted."""
    return re.sub(r"[（(]\s*Unit\s*(\d+)\s*[）)]", r"（\g<1>号机组）", name)


def _state_name(cmap: ChinaMap, cell: int) -> str | None:
    return cmap.states[cmap.owner[cell]]["name"] if cell >= 0 and cmap.owner[cell] >= 0 else None


def _base(name: str) -> str:
    """The plant a phase belongs to: '国家能源集团泰州电厂二期' → '国家能源集团泰州电厂'."""
    prev = None
    while prev != name:
        prev, name = name, PHASE.sub("", name).strip()
    return name or prev


def _years(ys) -> str:
    ys = sorted(y for y in ys if y)
    if not ys:
        return ""
    return f"，{ys[0]} 年投运" if ys[0] == ys[-1] else f"，{ys[0]}–{ys[-1]} 年投运"


def _plants(cmap: ChinaMap) -> list[dict]:
    """The 2025 dataset, plus GPPD nuclear plants with no 2025 nuclear unit within NUCLEAR_MERGE_KM.

    A point shared by projects filed in PLACEHOLDER_AREAS or more different prefectures is a stand-in
    position (a province centroid, or a whole-degree point), not a site: those projects are left out."""
    plants = load_interim("cn_power_plants")["plants"]
    areas = defaultdict(set)
    for p in plants:
        areas[(p["lat"], p["lon"])].add(p["area"])
    placeholder = {k for k, a in areas.items() if len(a) >= PLACEHOLDER_AREAS}
    kept = [p for p in plants if (p["lat"], p["lon"]) not in placeholder]
    print(f"    {len(plants) - len(kept)} projects at {len(placeholder)} placeholder points left out "
          f"({sum(p['mw'] for p in plants if (p['lat'], p['lon']) in placeholder):,.0f} MW)")
    plants = kept
    nuclear = [cmap.proj.forward(p["lon"], p["lat"]) for p in plants if p["type"] == "nuclear"]
    for p in load_interim("cn_gppd_nuclear")["plants"]:
        x, y = cmap.proj.forward(p["lon"], p["lat"])
        if p["type"] != "nuclear":
            continue
        if p["mw"] >= NUCLEAR_MIN and all((x - a) ** 2 + (y - b) ** 2 > NUCLEAR_MERGE_KM ** 2 for a, b in nuclear):
            plants.append({**p, "name": NUCLEAR_ZH.get(p["name"], p["name"])})
    coal = [(*cmap.proj.forward(p["lon"], p["lat"]), p["mw"]) for p in plants if p["type"] == "coal"]
    for p in load_interim("cn_gppd_nuclear")["plants"]:
        if p["type"] == "hydro" and p["name"] in HYDRO_ZH:
            plants.append({**p, "type": "hydropower", "name": HYDRO_ZH[p["name"]], "source": "cn_gppd_nuclear"})
            continue
        if p["type"] != "coal" or p["name"] not in COAL_ZH or p["mw"] < 2000:
            continue
        x, y = cmap.proj.forward(p["lon"], p["lat"])
        if sum(mw for a, b, mw in coal if (x - a) ** 2 + (y - b) ** 2 <= COAL_MERGE_KM ** 2) < p["mw"] / 2:
            plants.append({**p, "name": COAL_ZH[p["name"]], "source": "cn_gppd_nuclear"})
            coal.append((x, y, p["mw"]))
    return plants


def power_plants(cmap: ChinaMap) -> list[dict]:
    singles = defaultdict(list)  # (type, base name) → [(plant, x, y, cell)]
    clusters = defaultdict(list)  # (type, cell) → [(plant, x, y)]
    for p in _plants(cmap):
        t = TYPE_OF.get(p["type"])
        if not t:
            continue
        x, y, cell = cmap.place(p["lon"], p["lat"], rings=OFFSHORE_RINGS if t == "wind" else 2)
        if cell < 0:
            continue
        if t in CLUSTER_MIN:
            clusters[(t, cell)].append((p, x, y))
        else:
            singles[(t, _base(p["name"]))].append((p, x, y, cell))

    items = []
    for (t, base), group in singles.items():
        mw = sum(g[0]["mw"] for g in group)
        if t != "nuclear" and mw < PLANT_MIN[group[0][0]["type"]]:
            continue
        group.sort(key=lambda g: -g[0]["mw"])
        x, y = _wmean(group, lambda p: p["mw"])
        cell = group[0][3]
        word = "台机组" if t == "nuclear" else "个项目"
        detail = (f"{len(group)} {word}{_years(g[0]['year'] for g in group)}" if len(group) > 1
                  else _years([group[0][0]["year"]]).lstrip("，") or "已投运")
        item = {"type": t, "name": _zh_name(base), "x": x, "y": y, "cell": cell, "value": round(mw), "detail": detail}
        if group[0][0].get("source"):
            item["source"] = group[0][0]["source"]
            item["detail"] = f"{detail}；装机据 WRI 全球电厂数据库（2021）"
        items.append(item)

    for (t, cell), group in clusters.items():
        mw = sum(p["mw"] for p, _, _ in group)
        if mw < CLUSTER_MIN[t]:
            continue
        group.sort(key=lambda g: -g[0]["mw"])
        x, y = _wmean(group, lambda p: p["mw"])
        lead = group[0][0]
        city = next((c["name"] for c in cmap.cities if c["id"] == cmap.city_at(cell)), None)
        word = "风电" if t == "wind" else "光伏"
        # The 2025 dataset names most wind and solar projects only in English: those get a place-based name.
        if len(group) == 1:
            name = lead["name"] if HAN.search(lead["name"]) else f"{city or _state_name(cmap, cell) or ''}{word}项目"
        else:
            name = f"{city or _state_name(cmap, cell) or ''}{word}（{len(group)} 个项目）"
        detail = (f"最大单个项目 {lead['mw']:,.0f} MW" if len(group) > 1 else "") + _years(p["year"] for p, _, _ in group)
        items.append({"type": t, "name": name, "x": x, "y": y, "cell": cell, "value": round(mw),
                      "detail": detail.lstrip("，") or "已投运"})
    return items


def shale_plays(cmap: ChinaMap) -> list[dict]:
    grid, proj = cmap.grid, cmap.proj
    plays = []
    for p in load_interim("cn_shale_plays")["plays"]:
        kind = "oil" if p["hydrocarbon"] == "Oil" else "gas"
        shape = Shape([[proj.forward(lon, lat) for lon, lat in ring] for ring in p["rings"]])
        plays.append((kind, p, shape))
    # Bigger plays name a hex where plays overlap.
    plays.sort(key=lambda t: -(t[1]["area_km2"] or 0))

    in_cell = defaultdict(list)
    for k, (_, _, shape) in enumerate(plays):
        x0, y0, x1, y1 = shape.bbox
        for cell in range(grid.size):
            cx, cy = cmap.center(cell)
            if x0 <= cx <= x1 and y0 <= cy <= y1 and cmap.owner[cell] >= 0 and shape.contains(cx, cy):
                in_cell[cell].append(k)

    cells_of = defaultdict(list)
    for cell, ks in in_cell.items():
        cells_of[ks[0]].append(cell)
    keep = {c for c in in_cell if _on_lattice(grid, c)}
    for k, cells in sorted(cells_of.items()):
        if keep.intersection(cells):
            continue
        free = [c for c in cells if not keep.intersection(grid.neighbours(c))]
        pts = [cmap.center(c) for c in cells]
        mid = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
        keep.add(min(free or cells, key=lambda c: (cmap.center(c)[0] - mid[0]) ** 2 + (cmap.center(c)[1] - mid[1]) ** 2))

    print(f"    shale plays: {len(in_cell)} hexes inside a play, {len(keep)} carry an icon")
    items = []
    for cell in sorted(keep):
        ks = in_cell[cell]
        kind, p, _ = plays[ks[0]]
        basin = p["basin"].split(" (")[0]
        also = list(dict.fromkeys(PLAY_ZH[plays[k][1]["name"]] for k in ks[1:] if plays[k][1]["name"] != p["name"]))
        x, y = cmap.center(cell)
        detail = f"{BASIN_ZH[basin]}，{AGE_ZH[p['age']]}"
        if also:
            detail += f"；同时位于{'、'.join(also)}页岩区"
        items.append({"type": kind, "name": f"{PLAY_ZH[p['name']]}页岩区（{BASIN_ZH[basin]}）", "x": x, "y": y, "cell": cell,
                      "value": round(p["area_km2"]) if p["area_km2"] else None, "detail": detail})
    return items


ENERGY_NOTE = ("Only the power plants and wind/solar clusters mapped as resources, each above its type's size threshold "
               "(e.g. coal plants of 2,000 MW or more), are counted: this is not the province's total generating capacity.")


def add_energy_to_states(items: list[dict], types: list[dict]) -> None:
    """states.json rows get `energy` {unit, total, by_type, sites, note}, as upstream's states.py adds it."""
    mw_types = [t["id"] for t in types if t["unit"] == "MW"]
    mw, sites = defaultdict(lambda: dict.fromkeys(mw_types, 0)), defaultdict(lambda: dict.fromkeys(mw_types, 0))
    for it in items:
        if it["type"] in mw_types and it.get("state"):
            mw[it["state"]][it["type"]] += it["value"] or 0
            sites[it["state"]][it["type"]] += 1
    rows = read_web("states.json")
    for row in rows:
        by_type = {k: round(v) for k, v in mw[row["abbr"]].items()}
        row["energy"] = {"unit": "MW", "total": sum(by_type.values()), "by_type": by_type,
                         "sites": dict(sites[row["abbr"]]), "note": ENERGY_NOTE}
    write_web("states.json", rows)


def _settle_near(items: list[dict], grid) -> int:
    """Like upstream _settle, but a site whose true position lies outside its (land) hex, typically a coastal
    plant in a hex the map draws as sea, keeps the point of its hex nearest the true position (just inside the
    edge) instead of jumping to the hex centre. Returns how many points were moved."""
    moved = 0
    for it in items:
        x, y = round(it["x"], 1), round(it["y"], 1)
        if grid.cell_at(x, y) != it["cell"]:
            cx, cy = grid.center(*grid.col_row(it["cell"]))
            lo, hi = 0.0, 1.0  # largest t with centre + t·(true − centre) still inside the cell
            for _ in range(24):
                mid = (lo + hi) / 2
                if grid.cell_at(cx + mid * (x - cx), cy + mid * (y - cy)) == it["cell"]:
                    lo = mid
                else:
                    hi = mid
            t = lo * 0.9  # a little inside the edge, so the icon reads as on land
            x, y = round(cx + t * (x - cx), 1), round(cy + t * (y - cy), 1)
            moved += 1
        it["x"], it["y"] = x, y
    return moved


def build() -> None:
    cmap = ChinaMap()
    items = power_plants(cmap) + shale_plays(cmap)
    items.sort(key=lambda it: (RANK[it["type"]], -(it["value"] or 0)))
    moved = _settle_near(items, cmap.grid)
    src = {t["id"]: t["source"] for t in TYPES}
    for it in items:
        it["source"] = it.get("source") or src[it["type"]]
        it["state"] = cmap.state_of(it["cell"])
        it["cbsa"] = cmap.city_at(it["cell"])
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]
    summary = summarize(items, types)
    summary["note"] = ("Totals of the mapped sites only: each type has a size threshold (see its description), so these "
                       "are not a province's or the nation's full capacity. Oil and gas values are play areas, not summed.")
    write_web("resources.json", {"types": types, "items": items, "summary": summary})
    add_energy_to_states(items, types)
    counts = defaultdict(int)
    for it in items:
        counts[it["type"]] += 1
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in TYPES) + f"; {moved} moved inside their hex (nearest point to the true position)")
