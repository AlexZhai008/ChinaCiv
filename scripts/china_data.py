"""Adapt sourced China observations to the original USACIV browser contracts."""

import argparse
from collections import Counter, defaultdict
import json
import math
import re
from pathlib import Path

from pipeline.build.infrastructure import links_of, sample_cells
from pipeline.core.hexgrid import HexGrid
from scripts.china_world import load_projection


YEAR = 2024
SECTORS = {"primary": "Primary sector", "secondary": "Secondary sector", "tertiary": "Tertiary sector"}
SECTOR_METRICS = dict(zip(SECTORS, ("gdp_1st", "gdp_2nd", "gdp_3rd")))
YIELDS = [
    dict(key="food", icon="y-food", emoji="🌾", label="Food", color="#7fbf3f", unit="cny",
         description="Primary sector value added in 2024, including agriculture, forestry, animal husbandry and fisheries."),
    dict(key="production", icon="y-production", emoji="⚒️", label="Production", color="#d68b47", unit="cny",
         description="Secondary sector value added in 2024, including industry and construction."),
    dict(key="gold", icon="y-gold", emoji="🪙", label="Gold", color="#e8bc53", unit="cny",
         description="2024 gross domestic or regional product at current prices, shown in CNY."),
    dict(key="science", icon="y-science", emoji="🎓", label="Science", color="#77b8ef", unit="sites",
         description="Located undergraduate institutions in the imported Ministry of Education directory."),
    dict(key="culture", icon="y-culture", emoji="🏛️", label="Culture", color="#d493e4", unit="sites",
         description="UNESCO World Heritage entries with a coordinate in the imported directory."),
]


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")


def obs(record, key, year=None):
    result = record.get(key)
    if result and (year is None or result["y"] == year):
        return result
    return None


def value(record, key, year=None, scale=1):
    result = obs(record, key, year)
    return round(result["v"] * scale, 8) if result is not None else None


def merge_history(record, history):
    for key, item in history.items():
        record.update({f"{key}:{year}": {"v": val, "y": year, "s": item["s"]}
                       for year, val in item["series"] if val is not None})
        if key not in record or record[key]["y"] != YEAR:
            candidate = record.get(f"{key}:{YEAR}")
            if candidate:
                record[key] = candidate
    return record


def simple_metric(record, n):
    return {k: {"year": v["y"], "sources": v["s"].split(","), **({"note": v["note"]} if v.get("note") else {})}
            for k in n if (v := obs(record, k))}


def stat_record(d, counts, history=None):
    data = merge_history(dict(d), history or {})
    gdp = value(data, "gdp", YEAR, 1e8)
    population = value(data, "pop", YEAR, 1e4)
    sectors = {label: value(data, key, YEAR, 1e8) for label, key in SECTOR_METRICS.items()}
    series = {k.split(":")[1]: round(v["v"] * 1e4) for k, v in data.items() if k.startswith("pop:") and v["y"] <= YEAR}
    growth = series[str(YEAR)] / series["2021"] - 1 if str(YEAR) in series and series.get("2021") else None
    return dict(population=population, employed=None, gdp=gdp, gdp_year=YEAR if gdp is not None else None,
                gdp_per_capita=(gdp / population if gdp is not None and population else None),
                gdp_by_industry=sectors,
                growth=growth, growth_years=[2021, YEAR] if growth is not None else None, pop_series=series or None,
                jobs={}, median_income=None, median_rent=None, home_value=None, unemployment=None, rent_burden=None,
                yields=dict(food=sectors["primary"], production=sectors["secondary"], gold=gdp,
                            science=counts["university"], culture=counts["heritage"]),
                indicators=dict(primary_gdp=sectors["primary"], secondary_gdp=sectors["secondary"],
                                tertiary_gdp=sectors["tertiary"], income_pc=value(data, "income_pc"),
                                net_migration=value(data, "net_migration", 2020, 1e4),
                                net_migration_rate=value(data, "net_migration_rate", 2020, .01)),
                metric_meta=simple_metric(data, ["pop", "gdp", "income_pc", *SECTOR_METRICS.values()]))


def add_ranks(rows):
    metrics = {k: lambda r, k=k: r[k] for k in ("population", "gdp", "gdp_per_capita", "growth")}
    metrics.update({y["key"]: lambda r, k=y["key"]: r["yields"][k] for y in YIELDS})
    for row in rows:
        row["ranks"] = dict.fromkeys(metrics)
    for metric, get in metrics.items():
        entries = sorted((r for r in rows if get(r) is not None), key=get, reverse=True)
        for pos, item in enumerate(entries, 1):
            item["ranks"][metric] = pos


SOURCE_ZH = {
    "datav_geoatlas": dict(license="按 DataV.GeoAtlas 条款免费使用；边界源自高德地图数据，非标准地图。",
                           vintage="DataV.GeoAtlas areas_v3（2026-11-28 下载）"),
    "geo_labels": dict(vintage="人工标注表"),
    "poi_ourairports": dict(license="公有领域"),
    "natural_earth": dict(publisher="Natural Earth（北美制图信息学会 NACIS）", license="公有领域",
                          vintage="Natural Earth v5.1.2（1:10m）"),
    "poi_osm_education": dict(license="ODbL 1.0（开放数据库许可）· 署名：© OpenStreetMap 贡献者"),
    "poi_osm_motorway": dict(license="ODbL 1.0（开放数据库许可）· 署名：© OpenStreetMap 贡献者"),
    "poi_osm_rail": dict(license="ODbL 1.0（开放数据库许可）· 署名：© OpenStreetMap 贡献者"),
    "poi_unesco_whc": dict(title="联合国教科文组织《世界遗产名录》（XML）", publisher="联合国教科文组织世界遗产中心"),
    "terrain_aws": dict(title="地形瓦片（AWS 开放数据，terrarium 编码高程瓦片）",
                        license="开放数据，需署名。来源包括 SRTM、GMTED2010、ETOPO1（公有领域）等，"
                                "详见 https://github.com/tilezen/joerd/blob/master/docs/attribution.md",
                        vintage="AWS 地形瓦片（terrarium），z7"),
}


def build(data, destination, index_path, supplemental):
    world = read(destination / "world.json")
    world_index = read(index_path)
    projection = load_projection(index_path)
    grid = HexGrid(**world["grid"])
    xy = [grid.center(*grid.col_row(c)) for c in range(grid.size)]
    geodata = lambda name: read(data / name)["features"]
    owner, county = world["owner"], world["county"]
    state_ids = {s["fips"]: s for s in world["states"]}
    county_ids = [c["geoid"] for c in world["counties"]]
    region_owner = defaultdict(list)
    region_footprint = defaultdict(list)
    for cell, (s, c) in enumerate(zip(owner, county)):
        if s >= 0:
            region_owner[world["states"][s]["fips"]].append(cell)
        if c >= 0:
            region_footprint[county_ids[c]].append(cell)
    owned = [cell for cell, s in enumerate(owner) if s >= 0]

    def location(lon, lat, city=None, province=None, *, retain_unmapped=False):
        x, y = projection.forward(lon, lat)
        cell = grid.cell_at(x, y)
        candidates = region_footprint.get(city) or region_owner.get(province)
        if candidates and cell not in candidates:
            cell = min(candidates, key=lambda c: (xy[c][0] - x) ** 2 + (xy[c][1] - y) ** 2)
        fallback = cell < 0 or owner[cell] < 0
        if fallback:
            # Sub-grid territories can use the nearest land tile as a banner
            # anchor without assigning the other territory's cells their data.
            cell = min(owned, key=lambda c: (xy[c][0] - x) ** 2 + (xy[c][1] - y) ** 2)
        if (retain_unmapped or fallback) and math.dist(xy[cell], (x, y)) > grid.radius * 2.5:
            if not retain_unmapped:
                return None
            cell = None
        return dict(x=round(x, 2), y=round(y, 2), cell=cell)

    points = defaultdict(list)
    city_counts, state_counts, national_counts = defaultdict(Counter), defaultdict(Counter), Counter()
    for category, fname in (("airport", "airports"), ("port", "ports"), ("university", "universities"),
                            ("heritage", "scenic")):
        for feature in geodata(f"poi/{fname}.geojson"):
            p = feature["properties"]
            if category == "heritage" and not p.get("whc_id"):
                continue
            city, province = str(p.get("city_adcode")), str(p.get("province_adcode"))
            if province not in state_ids or feature["geometry"]["type"] != "Point":
                continue
            if category == "port" and p.get("s_coord") == "poi_datav_lookup":
                loc = dict(x=None, y=None, cell=None)
            else:
                loc = location(*feature["geometry"]["coordinates"], city, province)
            if not loc:
                continue
            item = dict(id=p["id"], name=p["name"], **loc, cbsa=city if city in county_ids else None,
                        county=city if city in county_ids else None, state=state_ids[province]["abbr"],
                        source=p["s"], coordinate_source=p.get("s_coord"), note=p.get("note"), year=p.get("y"))
            points[category].append((item, p))
            national_counts[category] += 1
            city_counts[city][category] += 1
            state_counts[province][category] += 1

    raw_cities = read(data / "stats/cities.json")["items"]
    raw_states = read(data / "stats/provinces.json")["items"]
    series = read(data / "stats/timeseries.json")
    sector_table = supplemental.get("sectors", {}).get("provinces", {})
    city_supplement = supplemental.get("city_stats", {}).get("cities", {})
    bulletins = supplemental.get("bulletins", {})
    gdp_table_id = "nbs_provincial_gdp_2024"

    def sector_observations(code):
        result = sector_table.get(code)
        if not result:
            return {}
        return {key: dict(v=result[raw], y=YEAR, s=gdp_table_id)
                for key, raw in (("gdp", "gdp"), ("gdp_1st", "gdp_primary"), ("gdp_2nd", "gdp_secondary"),
                                 ("gdp_3rd", "gdp_tertiary"))}

    stats, cities = {}, []
    for feature in geodata("geo/cities.geojson"):
        p = feature["properties"]
        code, province = str(p["adcode"]), str(p["province_adcode"])
        if code not in county_ids or province not in state_ids or not p.get("center"):
            continue
        lon, lat = p["center"]
        loc = location(lon, lat, code, province, retain_unmapped=True)
        footprint = set(region_footprint[code])
        if loc["cell"] is not None:
            footprint.add(loc["cell"])
        data_row = dict(raw_cities.get(code, {}).get("m", {}))
        for key, obs_ in city_supplement.get(code, {}).items():
            # Fill only what the snapshot lacks for YEAR (pipeline_cn source cn_city_stats_2024).
            if (data_row.get(key) or {}).get("y") != YEAR and f"{key}:{YEAR}" not in data_row:
                data_row[key] = {k: obs_[k] for k in ("v", "y", "s")}
        if code == province and code in ("110000", "120000", "310000", "500000"):
            data_row.update(sector_observations(code))
        # Year-end population 2021–2023 and 2024 income from the unit's own bulletins (scripts/collect).
        if (data_row.get("pop") or {}).get("y") == YEAR and f"pop:{YEAR}" not in data_row:
            data_row[f"pop:{YEAR}"] = dict(data_row["pop"])
        if f"pop:{YEAR}" in data_row:
            for y, obs_ in bulletins.get("population", {}).get(code, {}).items():
                data_row.setdefault(f"pop:{y}", dict(v=obs_["v"], y=int(y), s="cn_city_bulletins"))
        inc = bulletins.get("income_pc_2024", {}).get(code)
        if inc and not data_row.get("income_pc"):
            data_row["income_pc"] = dict(v=inc["v"], y=YEAR, s="cn_city_bulletins")
        history = series["province"].get(code) if code == province else None
        stats[code] = merge_history(dict(data_row), history or {})
        city = stat_record(stats[code], city_counts[code])
        city.update(id=code, name=p["name"], full=p["name"], states=[state_ids[province]["abbr"]], metro=True,
                    kind=p.get("level"), capital=code == "110000", **loc,
                    position=dict(lon=lon, lat=lat, datum="GCJ-02", source="datav_geoatlas"),
                    counties=[code], footprint=sorted(footprint))
        cities.append(city)
    cities.sort(key=lambda item: (item["population"] or 0, item["gdp"] or 0), reverse=True)
    add_ranks(cities)
    with_pop = [c for c in cities if c["population"]]
    for city in cities:
        pop = city["population"]
        city["peers"] = [c["id"] for c in sorted((c for c in with_pop if c != city),
                                                key=lambda c: abs(math.log(c["population"] / pop)))[:5]] if pop else []

    states = []
    for state in world["states"]:
        code = state["fips"]
        cells = region_owner[code]
        covered = [c for c in cells if world["cover"][c] > 0]
        land = {k: sum(world["pct"][k][c] for c in covered) / (len(covered) * 100)
                for k in world["pct"]} if covered else None
        center = None
        if cells:
            x, y = (sum(xy[c][a] for c in cells) / len(cells) for a in (0, 1))
            cx, cy = xy[min(cells, key=lambda c: (xy[c][0] - x)**2 + (xy[c][1] - y)**2)]
            center = dict(x=cx, y=cy, angle=0, size=max(17, min(94, 4 * math.sqrt(len(cells)))))
        raw = dict(raw_states.get(code, {}).get("m", {}))
        raw.update(sector_observations(code))
        row = stat_record(raw, state_counts[code], series["province"].get(code))
        row.update(state, land=land, label=center, energy=None)
        states.append(row)
    add_ranks(states)

    sources = [s for s in read(data / "sources.json") if s["id"] != "codex_mct_5a"]
    for s in sources:  # English fields left in the snapshot's catalog
        s.update(SOURCE_ZH.get(s["id"], {}))
    if sector_table:
        sources.append(dict(id=gdp_table_id, title="2024 年全国各地区生产总值（表 14.2）",
                            publisher="城口县统计局年度统计资料", vintage="2024",
                            homepage=next(iter(sector_table.values()))["source"], license="政府公开统计资料，标注来源",
                            description="同表、同年公布的各地现价 GDP 和三次产业增加值，单位亿元。",
                            used_for=["省级及四个直辖市的 GDP 和产业结构"], files=[]))
    for sid, title, publisher, homepage, terms in (
        ("noaa_etopo1", "NOAA ETOPO1 全球地形起伏模型", "美国国家海洋和大气管理局（NOAA）", "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "NOAA 公开数据"),
        ("esa_worldcover_2021", "ESA WorldCover 2021 v200 全球地表覆盖", "欧洲航天局（ESA）",
         "https://esa-worldcover.org/en/data-access", "CC BY 4.0"),
    ):
        files = [{**item, "file": item["filename"]} for item in world_index.get("sources", []) if
                 ("etopo" in item.get("filename", "").lower()) == (sid == "noaa_etopo1")]
        sources.append(dict(id=sid, title=title, publisher=publisher, homepage=homepage, license=terms,
                            vintage="2021" if sid.startswith("esa") else "ETOPO1，5 弧分抽样",
                            description="用于地图地形取样。WorldCover WMS 取样仅用于确定渲染地类。",
                            used_for=["地形渲染"], files=files))
    gdp_source = dict(id="nbs_gdp_final_2024", title="2024 年国内生产总值最终核实",
                      publisher="国家统计局", vintage="2024（2025-12-26 发布）",
                      homepage="https://www.stats.gov.cn/sj/zxfb/202512/t20251226_1962144.html",
                      license="政府公开资料，标注来源", files=[],
                      description="现价 GDP 和三次产业增加值的最终核实数。", used_for=["全国统计"])
    national_data = merge_history({}, series["national"])
    # Published values in units of CNY 100 million, final annual revision.
    for key, val in zip(("gdp", *SECTOR_METRICS.values()), (1348066, 91636, 490305, 766125)):
        national_data[key] = dict(v=val, y=YEAR, s=gdp_source["id"])
    sources.append(gdp_source)
    # 2024 national per-capita disposable income, for comparison with the 2024 city values.
    national_data["income_pc"] = dict(v=41314, y=YEAR, s="nbs_bulletin_2024")
    sources.append(dict(id="nbs_bulletin_2024", title="中华人民共和国 2024 年国民经济和社会发展统计公报",
                        publisher="国家统计局", vintage="2024（2025-02-28 发布）",
                        homepage="https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html",
                        license="政府公开资料，标注来源", used_for=["全国居民人均可支配收入"],
                        description="“全国居民人均可支配收入41314元，比上年增长5.3%”。",
                        files=[dict(url="https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html",
                                    sha256="3e732426d3cbdb84b13168a3fa2daa7aa30663e05d7247e090abd4506aa03e39")]))
    if bulletins:
        def bulletin_files(rows):
            seen = {}
            for row in rows:
                for f in row.get("files", []):
                    seen.setdefault(f["url"], dict(url=f["url"], sha256=f["sha256"]))
            return list(seen.values())
        pop_rows = [o for v in bulletins.get("population", {}).values() for o in v.values()]
        inc_rows = list(bulletins.get("income_pc_2024", {}).values())
        sources.append(dict(id="cn_city_bulletins", title="各地级单元国民经济和社会发展统计公报（2021–2024）",
                            publisher="各地级市（州、盟、地区）统计局；经红黑统计公报库（tjgb.hongheiku.com）转载原文",
                            vintage="2021–2024 年公报", homepage="https://tjgb.hongheiku.com/",
                            license="政府公开统计资料，引用请注明原发布机构",
                            description=f"年末常住人口（{len(bulletins.get('population', {}))} 个地级单元 2021–2023 年）与 "
                                        f"2024 年全体居民人均可支配收入（{len(inc_rows)} 个地级单元）。每个数值的原文、页面和文件 "
                                        "SHA-256 见 scripts/inputs/city_bulletins.json；与年鉴 2024 年人口相差超过 1.5% 的序列未采用。",
                            used_for=["城市人口序列与 2021–2024 年人口增长", "居民人均可支配收入（2024）"],
                            files=bulletin_files(pop_rows + inc_rows)))
    census_extra = supplemental.get("census_extra", {}).get("cities", {})
    if census_extra:
        sources.append(dict(id="census7_bulletins", title="各地级单元第七次全国人口普查公报（2020）",
                            publisher="各省（自治区）及地级市（州、盟、地区）统计局、人口普查领导小组办公室",
                            vintage="2020-11-01 标准时点", homepage="https://tjgb.hongheiku.com/",
                            license="政府公开统计资料，引用请注明原发布机构",
                            description=f"{len(census_extra)} 个地级单元的年龄构成与每 10 万人受教育程度人数，补充普查年鉴未覆盖的地区。"
                                        "多数取自各地公报（经红黑统计公报库转载，见 scripts/inputs/census7_cities.json）；"
                                        "其余由 Codex 检索各省、市官方公报，每个数值均在所引网页原文中核对后采用"
                                        "（见 scripts/inputs/census7_cities_checked.json）。",
                            used_for=["城市人口年龄与受教育程度构成"],
                            files=bulletin_files([v["source"] for v in census_extra.values()])))
    national = stat_record(national_data, national_counts)
    nation = dict(year=YEAR, vintage="China · same-year statistics", gdp_vintage="国家统计局 · 2024",
                  country="China", currency="CNY", nation=national, yields=YIELDS, industries={},
                  gdp_industries=SECTORS,
                  stat_sources=["nbs_fsnd", "nbs_main_cities", "prov_city_stats", "nbs_gdp_final_2024", gdp_table_id,
                                "census7_yearbook", "census7_bulletins", "cn_city_bulletins", "nbs_bulletin_2024"],
                  advisors=["economy", "people", "land", "commerce", "energy", "culture", "explorer"])

    city_by_id = {city["id"]: city for city in cities}
    columns, fields, rows, lenses = build_area_metrics(world, county_ids, city_by_id, stats,
                                                     supplemental.get("census", {}).get("cities", {}))
    infrastructure = build_transport(geodata, projection, grid, owner, points)
    wonders = build_wonders(points["heritage"])
    bundle = dict(cities=cities, states=states, nation=nation,
                  counties=dict(vintage="Prefecture-level data · see indicator years", columns=columns,
                                fields=fields, rows=rows),
                  lenses=dict(vintage="China public statistics", groups=[dict(id="people", name="People"),
                              dict(id="economy", name="Economy"), dict(id="land", name="Land")], lenses=lenses),
                  infrastructure=infrastructure, wonders=wonders, sources=sources)
    apply_census(bundle, supplemental, city_by_id)
    bundle["districts"] = build_districts(cities, national)
    # resources.json, trade.json and disasters.json are built by pipeline_cn (run it after this script);
    # military.json stays empty: public maps of China may not show military facilities.
    for name in ("military", "districts", "citizens"):
        bundle.setdefault(name, None)
    for name, obj in bundle.items():
        write(destination / f"{name}.json", obj)
    for name, count in (("cities", len(cities)), ("population", sum(c["population"] is not None for c in cities)),
                        ("gdp", sum(c["gdp"] is not None for c in cities)), ("lenses", len(lenses)),
                        ("roads", len(infrastructure["roads"])), ("rail", len(infrastructure["rail"])),
                        ("wonders", len(wonders["wonders"]))):
        print(f"{name}: {count}")


AREA_FIELDS = [
    ("geoid", "Administrative code", "text", "", "", None, None),
    ("name", "Name", "text", "", "", None, None),
    ("state", "Province", "text", "", "", None, None),
    ("population", "Resident population", "int", "people", "pop", YEAR, 1e4),
    ("land_km2", "Area of mapped boundaries", "km2", "km²", "area", None, 1),
    ("density", "Resident population density", "float", "people / km²", "", None, None),
    ("gdp", "GDP", "money", "CNY", "gdp", YEAR, 1e8),
    ("gdp_pc", "GDP per resident", "usd", "CNY", "", None, None),
    ("primary_gdp", "Primary sector value added", "money", "CNY", "gdp_1st", YEAR, 1e8),
    ("secondary_gdp", "Secondary sector value added", "money", "CNY", "gdp_2nd", YEAR, 1e8),
    ("tertiary_gdp", "Tertiary sector value added", "money", "CNY", "gdp_3rd", YEAR, 1e8),
    ("retail", "Retail sales", "money", "CNY", "retail", YEAR, 1e8),
    ("fiscal_rev", "General public budget revenue", "money", "CNY", "fiscal_rev", YEAR, 1e8),
    ("aged65", "Age 65+ (2020 census)", "pct", "share of residents", "", None, None),
    ("college", "College education (2020 census)", "pct", "share of residents", "", None, None),
    ("forest", "Forest cover", "pct", "share of classified hexes", "", None, None),
    ("crop", "Cropland", "pct", "share of classified hexes", "", None, None),
    ("developed", "Built-up cover", "pct", "share of classified hexes", "", None, None),
    ("cbsa", "City view", "text", "", "", None, None),
    ("cell", "Map index", "int", "", "", None, None),
]


def build_area_metrics(world, ids, cities, stats, census):
    fields, rows = [], []
    covered = defaultdict(list)
    for c, idx in enumerate(world["county"]):
        if idx >= 0 and world["cover"][c] > 0:
            covered[idx].append(c)
    for key, label, fmt, unit, metric, year, _ in AREA_FIELDS:
        src = ("datav_geoatlas" if key == "land_km2" else
               "esa_worldcover_2021" if key in ("forest", "crop", "developed") else
               "census7_yearbook" if key in ("aged65", "college") else
               "prov_city_stats" if metric or key in ("density", "gdp_pc") else "")
        description = label + (f" ({year}). See Source detail for individual records." if year else ".")
        fields.append(dict(key=key, label=label, description=description, source=src, format=fmt, unit=unit))
    for i, code in enumerate(ids):
        city = cities.get(code, {})
        metrics = stats.get(code, {})
        pop, gdp, area = city.get("population"), city.get("gdp"), value(metrics, "area")
        demographics = census.get(code, {})
        row = dict(geoid=code, name=world["counties"][i]["name"], state=next(iter(city.get("states", [])), None),
                   density=pop / area if pop is not None and area else None,
                   gdp_pc=gdp / pop if gdp is not None and pop else None,
                   aged65=demographics["age"][3] / 100 if demographics.get("age") else None,
                   college=demographics["education"][0] / 100000 if demographics.get("education") else None,
                   cbsa=city.get("id"), cell=city.get("cell"))
        for key, _, _, _, metric, year, scale in AREA_FIELDS:
            if metric:
                row[key] = value(metrics, metric, year, scale)
        for key in ("forest", "crop", "developed"):
            samples = covered[i]
            row[key] = sum(world["pct"][key][c] for c in samples) / (100 * len(samples)) if samples else None
        rows.append(row)

    offers = [
        ("density", "density", "people", "l-people"), ("population", "population", "people", "l-people"),
        ("aged65", "aged65", "people", "l-age"), ("college", "college", "people", "l-bachelors"),
        ("gdp", "gdp", "economy", "y-gold"), ("gdp_pc", "gdp_pc", "economy", "y-gold"),
        ("primary_gdp", "primary_gdp", "economy", "y-food"), ("secondary_gdp", "secondary_gdp", "economy", "y-production"),
        ("tertiary_gdp", "tertiary_gdp", "economy", "y-gold"), ("retail", "retail", "economy", "y-gold"),
        ("fiscal_rev", "fiscal_rev", "economy", "y-gold"), ("forest", "forest", "land", "l-forest"),
        ("farmland", "crop", "land", "l-farmland"), ("developed", "developed", "land", "l-developed"),
    ]
    field_by_key = {f["key"]: f for f in fields}
    lenses = []
    for lens, key, group, icon in offers:
        field = field_by_key[key]
        vals = [row.get(key) for row in rows]
        known = sorted(x for x in vals if x is not None)
        if not known:
            continue
        log = group != "land" and known[0] > 0
        lo, hi = (known[round((len(known) - 1) * a)] for a in (0.02, 0.98))
        if lo == hi:
            hi = lo + 1
        fmt = "usd" if field["format"] in ("usd", "money") else field["format"]
        lenses.append(dict(id=lens, group=group, name=field["label"], source=field["source"], icon=icon, emoji="◈",
                           scale="log" if log else "linear", domain=[lo, hi], higher_is="neutral",
                           ramp=["#223e67", "#436b99", "#3baa9e", "#e2b54b", "#e3774f"], format=fmt,
                           unit=field["unit"], description=field["description"],
                           note=f"{len(known)} of {len(rows)} areas have data. Missing areas are uncoloured.",
                           values=[vals[c] if c >= 0 else None for c in world["county"]]))
    return [f["key"] for f in fields], fields, [[r.get(f["key"]) for f in fields] for r in rows], lenses


ROAD_TRUNK = re.compile(r"^G[1-9]\d?$")          # national trunk expressways G1-G99
ROAD_CONNECTOR = re.compile(r"^G(\d{3,4}|[1-9]\d?[A-Z]\d*)$")  # G0111, G1511, G4W2 ...


def road_class(ref):
    """Mirror USACIV's Interstate / major-highway split for China's expressways.

    Class 0: national trunk lines (G1-G99). Class 1: national connectors and
    alternates (4-digit G routes, G4W2). Provincial S routes and unnumbered OSM
    pieces return None and are left off the map, as USACIV leaves off minor roads.
    """
    best = None
    for token in (ref or "").replace(";", " ").split():
        cls = 0 if ROAD_TRUNK.match(token) else 1 if ROAD_CONNECTOR.match(token) else None
        if cls is not None and (best is None or cls < best[0]):
            best = (cls, token)
    return best


def build_transport(geodata, projection, grid, owner, points):
    def network(files, road=False):
        edges = {}
        for tier, fname in enumerate(files):
            for feature in geodata(f"poi/{fname}.geojson"):
                p = feature["properties"]
                g = feature["geometry"]
                lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
                label = p.get("ref") or p.get("name")
                if road:
                    picked = road_class(p.get("ref"))
                    if picked is None:
                        continue
                    tier, label = picked
                for line in lines:
                    xy = [projection.forward(*point[:2]) for point in line]
                    # Like USACIV, derive links from the whole line before filtering
                    # foreign and water-only edges. A coastal land link may cross water.
                    for run in sample_cells(grid, xy):
                        for a, b in links_of(grid, run):
                            if owner[a] == -2 or owner[b] == -2 or (owner[a] < 0 and owner[b] < 0):
                                continue
                            old = edges.get((a, b))
                            if old is None or tier < old[2]:
                                edges[(a, b)] = [a, b, tier, label] if road else [a, b, tier]
        return [edges[key] for key in sorted(edges)]

    airports = [dict(item, hub=None, city=p.get("caac_name"), enplanements=p.get("pax"),
                     enplanements_prev=p.get("pax_prev"), cargo_tonnes=p.get("cargo"), cargo_lbs=None,
                     movements=p.get("movements"), iata=p.get("iata")) for item, p in points["airport"]]
    ports = [dict(item, type="inland" if p.get("zone") == "内河" else "coastal", rank=p.get("rank"),
                  tons=p["throughput"] * 10000 if p.get("throughput") is not None else None,
                  foreign=p["foreign"] * 10000 if p.get("foreign") is not None else None,
                  teu=p["teu"] * 10000 if p.get("teu") is not None else None)
             for item, p in points["port"]]
    return dict(version=1, vintage={"roads": "OpenStreetMap snapshot", "rail": "OpenStreetMap snapshot",
                                    "ports": "MOT 2025", "airports": "CAAC 2025"},
                sources=["poi_osm_motorway", "poi_osm_rail", "poi_mot_ports", "poi_caac_airports", "poi_ourairports"],
                rules={"roads": "OpenStreetMap expressways shown as 25 km radius hex links. Class 0: national trunk "
                                "expressways G1-G99. Class 1: national connector routes (four-digit G numbers). "
                                "Provincial S routes and unnumbered pieces are left off.",
                       "rail": "OpenStreetMap mapped high-speed and conventional main lines shown as hex links.",
                       "ports": "MOT cargo throughput in metric tonnes. Ports with only a city-centre estimate appear in the table only.",
                       "airports": "CAAC passenger throughput includes arrivals and departures."},
                road_classes=[dict(id="interstate", name="National trunk expressway"), dict(id="major", name="National connector expressway")], hubs={},
                rail_tiers=[dict(id="main", name="High-speed rail"), dict(id="secondary", name="Conventional rail")],
                roads=network(["motorways"], road=True), rail=network(["hsr_lines", "rail_lines"]),
                airports=airports, ports=ports)


def build_wonders(heritage):
    wonders = [
        dict(item, short=p["name"], kind="landmark", rule="landmark", rank=rank,
             metrics={"designated": p["y"], "url": p.get("url")},
             curated=False, cells=None, listed_as="UNESCO World Heritage")
        for rank, (item, p) in enumerate(heritage, 1)
    ]
    return dict(version=1, vintage={"landmarks": "UNESCO World Heritage List"},
                sources=["poi_unesco_whc", "poi_wikidata_scenic"],
                rules=[dict(id="landmark", kind="landmark", kinds=["landmark"],
                            text="UNESCO World Heritage entries in the source with a map location. Order is not a ranking.")],
                national={}, wonders=wonders)


def apply_census(bundle, supplemental, city_by_id):
    census = supplemental.get("census")
    if not census:
        return
    age = [("cn_0_14", "Ages 0–14", "c-child"), ("cn_15_59", "Ages 15–59", "c-midlife"),
           ("cn_60_up", "Ages 60+", "c-elder")]
    edu = [("cn_college", "College or higher", "c-scholar"), ("cn_high", "Senior secondary", "c-clerk"),
           ("cn_middle", "Junior secondary", "c-young"), ("cn_primary", "Primary", "c-child"),
           ("cn_unclassified", "Other or no level reported", "c-young")]
    groups = {cat: [dict(key=k, label=lbl, icon=icon) for k, lbl, icon in vals]
              for cat, vals in (("age", age), ("education", edu))}

    def convert(raw):
        result = dict(specialists=[])
        for kind, spec, divisor in (("age", age, 100), ("education", edu, 100000)):
            vals = raw.get(kind)
            if not vals:
                continue
            counts = vals[:3] if kind == "age" else [*vals[:4], max(0, divisor - sum(vals[:4]))]
            rates = dict(zip((key for key, _, _ in spec), (v / divisor for v in counts)))
            result[kind] = dict(total=None, counts=dict(zip(rates, counts)), shares=rates, source=raw.get(f"{kind}_source"))
        return result

    cities = {**{k: v for k, v in census.get("provinces", {}).items() if k in ("110000", "120000", "310000", "500000")},
              **census.get("cities", {})}
    nationwide = census.get("national", {})
    for obj, raw in [(row, census.get("provinces", {}).get(row["fips"], {})) for row in bundle["states"]] + [
            (row, cities.get(row["id"], {})) for row in city_by_id.values()]:
        if raw.get("age"):
            obj["indicators"]["aged65"] = raw["age"][3] / 100
        if raw.get("education"):
            obj["indicators"]["college"] = raw["education"][0] / 100000
    bundle["citizens"] = dict(version=1, year=census["year"], vintage="中国第七次全国人口普查 · 2020",
                              sources=["census7_yearbook"], groups=groups, figures={"age": 10, "education": 10},
                              rows={"age": "All residents", "education": "Education levels per 100,000 residents"},
                              rule={}, national=convert(nationwide),
                              cities={k: convert(v) for k, v in cities.items() if k in city_by_id})


def build_districts(cities, national):
    catalog = [dict(id="industrial_zone", name="Secondary sector", color="#ce8c54", icon="y-production"),
               dict(id="commercial_hub", name="Tertiary sector", color="#7daede", icon="y-gold"),
               dict(id="farm_belt", name="Primary sector", color="#90bc61", icon="y-food")]
    sector_ids = dict(zip(("secondary", "tertiary", "primary"), [c["id"] for c in catalog]))
    shares = {k: v / national["gdp"] for k, v in national["gdp_by_industry"].items() if v}
    by_city = {}
    for row in cities:
        if not row["gdp"] or not all(row["gdp_by_industry"].values()):
            continue
        districts = []
        for sector, val in row["gdp_by_industry"].items():
            share = val / row["gdp"]
            quotient = share / shares[sector]
            if quotient >= 1.25:
                districts.append(dict(id=sector_ids[sector], lq=round(quotient, 4), value=val, share=share,
                                      strength=quotient, via="broad"))
        districts.sort(key=lambda district: district["lq"], reverse=True)
        top = districts[0] if districts else None
        badge = dict(id=top["id"], label=next(c["name"] for c in catalog if c["id"] == top["id"]),
                     text=f'{top["lq"]:.2f}× its mainland share of GDP', district=top["id"], basis="value_added") if top else None
        by_city[row["id"]] = dict(districts=districts, badge=badge, top=[], emp=None, avg_pay=None)
    return dict(version=1, vintage="China · sector value added 2024", year=YEAR,
                sources=["nbs_gdp_final_2024", "nbs_provincial_gdp_2024", "prov_city_stats"],
                catalog=catalog, industries={}, national={},
                rule={"text": "Sector share of city GDP divided by its share of national GDP. A district is drawn at 1.25× or above."},
                cities=by_city, counties={})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Pinned iamchina web/data directory")
    parser.add_argument("--world-index", required=True, type=Path, help="Output index from scripts.china_world")
    parser.add_argument("--output", default=Path("web/data"), type=Path)
    parser.add_argument("--census", type=Path, default=Path("scripts/inputs/census.json"))
    parser.add_argument("--sectors", type=Path, default=Path("scripts/inputs/sector_2024.json"))
    parser.add_argument("--census-extra", type=Path, default=Path("scripts/inputs/census7_cities.json"),
                        help="2020 census figures from city bulletins (scripts/collect/merge_bulletins.py)")
    parser.add_argument("--bulletins", type=Path, default=Path("scripts/inputs/city_bulletins.json"),
                        help="population series and 2024 income from city bulletins (scripts/collect/merge_bulletins.py)")
    parser.add_argument("--city-stats", type=Path, default=Path("scripts/inputs/city_stats_2024.json"),
                        help="2024 city values from pipeline_cn (python -m pipeline_cn process cn_city_stats_2024)")
    args = parser.parse_args()
    extra = {k: read(path) for k, path in (("census", args.census), ("sectors", args.sectors),
                                           ("city_stats", args.city_stats), ("census_extra", args.census_extra),
                                           ("bulletins", args.bulletins)) if path.is_file()}
    checked = Path("scripts/inputs/census7_cities_checked.json")
    if checked.is_file():  # Codex-found figures, each checked on its cited page (scripts/collect/check_codex_census.py)
        merged = extra.setdefault("census_extra", {"cities": {}})["cities"]
        for code, row in read(checked)["cities"].items():
            have = merged.setdefault(code, {"source": row["source"]})
            for kind in ("age", "education"):
                if kind in row and kind not in have:
                    have[kind], have[f"{kind}_source"] = row[kind], row[f"{kind}_source"]
    if "census" in extra and "census_extra" in extra:  # bulletin figures fill units the census input lacks
        for code, row in extra["census_extra"]["cities"].items():
            extra["census"]["cities"].setdefault(code, {k: v for k, v in row.items() if k != "source"})
    build(args.source, args.output, args.world_index, extra)


if __name__ == "__main__":
    main()
