"""disasters.json for China: recorded urban flood events by city, and major flood disasters with their losses.

The China counterpart of pipeline/build/disasters.py, writing the same contract (docs/DATA_CONTRACTS.md). China
has no public register like FEMA's declarations or NOAA's billion-dollar list, so the two blocks hold their
closest open equivalents:

* `fema` (events by city): CUFED's urban flood events, 2005–2024, counted per prefecture-level city they name
  and per province, by flood type. CUFED is compiled from news reports, so a count says how often a city's
  flooding was reported, which also follows its size and media coverage.
* `noaa` (major disasters): CFDID's flood disasters, 1994–2023, from the China Water Resources Yearbook, the
  Yearbook of Meteorological Disasters and the national Top Ten Natural Disasters. A major disaster is a parent
  event (L1) with direct losses of at least MAJOR_YUAN at 2023 prices. Province figures count each event once
  in every province it touched; its loss is split only where CFDID has a record for that province alone.

CUFED names cities in English. They are matched to the map's cities by the pinyin of their Chinese names,
with ALIAS for the exonyms (Harbin, Urumqi, Ili ...); names that two cities share (Fuzhou: 福州 and 抚州) are
told apart by the counties an event lists.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from pipeline.core.store import load_interim

from ._china import ChinaMap, write_web

REQUIRES = ["cn_cufed", "cn_cfdid"]
PRODUCES = ["disasters.json"]

MAJOR_YUAN = 1e9  # 2023 prices
RECENT_DAYS = 365
FLOOD_TYPES = [
    {"id": "flood", "name": "Rain floods", "incident_types": ["Rainfall-induced"]},
    {"id": "hurricane", "name": "Storm surges", "incident_types": ["Storm surge-induced"]},
    {"id": "winter", "name": "Snowmelt floods", "incident_types": ["Snowmelt-induced"]},
    {"id": "other", "name": "Compound floods", "incident_types": ["Compound"]},
]
MAJOR_TYPES = [
    {"id": "flooding", "name": "Rainstorm flood", "category": "rainstorm flood"},
    {"id": "tropical_cyclone", "name": "Typhoon", "category": "typhoon"},
    {"id": "winter_storm", "name": "Snowmelt flood", "category": "snowmelt flood"},
    {"id": "freeze", "name": "Ice-jam flood", "category": "ice-jam flood"},
    {"id": "severe_storm", "name": "Dam-break flood", "category": "dam-break flood"},
]
PROVINCE_EN = {
    "Anhui": "安徽", "Beijing": "北京", "Chongqing": "重庆", "Fujian": "福建", "Gansu": "甘肃", "Guangdong": "广东",
    "Guangxi": "广西", "Guizhou": "贵州", "Hainan": "海南", "Hebei": "河北", "Heilongjiang": "黑龙江", "Henan": "河南",
    "Hubei": "湖北", "Hunan": "湖南", "Inner Mongolia": "内蒙古", "Jiangsu": "江苏", "Jiangxi": "江西", "Jilin": "吉林",
    "Liaoning": "辽宁", "Ningxia": "宁夏", "Qinghai": "青海", "Shaanxi": "陕西", "Shandong": "山东", "Shanghai": "上海",
    "Shanxi": "山西", "Sichuan": "四川", "Tianjin": "天津", "Xinjiang": "新疆", "Xizang": "西藏", "Yunnan": "云南",
    "Zhejiang": "浙江",
}
ALIAS = {  # CUFED's English names that are not plain pinyin → Chinese city name
    "Harbin": "哈尔滨市", "Hulunbuir": "呼伦贝尔市", "Ulanqab": "乌兰察布市", "Urumqi": "乌鲁木齐市", "Hohhot": "呼和浩特市",
    "Ordos": "鄂尔多斯市", "Xilingol": "锡林郭勒盟", "Qiqihar": "齐齐哈尔市", "Hinggan": "兴安盟", "Bayan Nur": "巴彦淖尔市",
    "Ili": "伊犁哈萨克自治州", "Aksu": "阿克苏地区", "Bayingolin": "巴音郭楞蒙古自治州", "Kizilsu": "克孜勒苏柯尔克孜自治州",
    "Hotan": "和田地区", "Altay": "阿勒泰地区", "Kashgar": "喀什地区", "Lüliang": "吕梁市", "Luohe": "漯河市",
    "Turpan": "吐鲁番市", "Lhasa": "拉萨市", "Bortala": "博尔塔拉蒙古自治州", "Shigatse": "日喀则市", "Chaoyang": "朝阳市",
    "Changzhi": "长治市", "Golog": "果洛藏族自治州", "Alxa": "阿拉善盟", "Karamay": "克拉玛依市", "Nagqu": "那曲市",
    "Ngari": "阿里地区", "Qamdo": "昌都市", "Nyingchi": "林芝市", "Hami": "哈密市", "Changji": "昌吉回族自治州",
    "Tacheng": "塔城地区", "Hong Kong": "香港特别行政区", "Macao": "澳门特别行政区", "Xining": "西宁市",
    "Haixi": "海西蒙古族藏族自治州", "Yushu": "玉树藏族自治州", "Garze": "甘孜藏族自治州", "Ngawa": "阿坝藏族羌族自治州",
    "Shannan": "山南市", "Xishuangbanna": "西双版纳傣族自治州", "Dehong": "德宏傣族景颇族自治州", "Dêqên": "迪庆藏族自治州",
    "Diqing": "迪庆藏族自治州", "Nujiang": "怒江傈僳族自治州", "Yanbian": "延边朝鲜族自治州", "Gannan": "甘南藏族自治州",
    "Linxia": "临夏回族自治州", "Haibei": "海北藏族自治州", "Huangnan": "黄南藏族自治州", "Hainan Tibetan": "海南藏族自治州",
}
SUFFIX = re.compile(r"(市|地区|盟|林区|特别行政区|自治州|自治县|县)$")
ETHNIC = re.compile(r"(蒙古族藏族|哈萨克|柯尔克孜|蒙古|回族|藏族羌族|藏族|彝族|苗族侗族|布依族苗族|土家族苗族|傣族景颇族|傣族|白族|"
                    r"哈尼族彝族|壮族苗族|傈僳族|景颇族|朝鲜族|侗族|苗族|羌族|黎族苗族|黎族)+$")
EN_TAIL = re.compile(r"\s+(?:City|Prefecture|League|Region|County|District|Forestry District|Autonomous|Kazakh|Mongol|"
                     r"Mongolian|Tibetan|Hui|Yi|Bai|Dai|Miao|Dong|Zhuang|Lisu|Korean|Qiang|Li|Tujia|Buyei|Hani|Kirghiz|"
                     r"Kirgiz|Jingpo|Qiang)\b.*$")


def _pinyin(zh: str) -> str:
    from pypinyin import lazy_pinyin

    return re.sub(r"[^a-z]", "", "".join(lazy_pinyin(zh)).lower().replace("ü", "v"))


def _zh_key(name: str) -> str:
    return _pinyin(ETHNIC.sub("", SUFFIX.sub("", name)) or name)


def _county_key(name: str) -> str:
    return _pinyin(re.sub(r"(区|县|市|自治县|旗)$", "", name))


class CityMatcher:
    def __init__(self, cities: list[dict], county_names: dict[str, list[str]]):
        self.by_name = {c["name"]: c["id"] for c in cities}
        self.by_key = defaultdict(list)
        for c in cities:
            self.by_key[_zh_key(c["name"])].append(c["id"])
        self.counties = {code: {_county_key(n) for n in names} for code, names in county_names.items()}
        self.unmatched, self.ambiguous = Counter(), Counter()

    def __call__(self, english: str, counties: list[str]) -> str | None:
        base = EN_TAIL.sub("", english).strip()
        if base in ALIAS:
            return self.by_name.get(ALIAS[base])
        ids = self.by_key.get(re.sub(r"[^a-z]", "", base.lower().replace("ü", "v")), [])
        if len(ids) == 1:
            return ids[0]
        if len(ids) > 1:
            keys = {re.sub(r"[^a-z]", "", EN_TAIL.sub("", c).lower()) for c in counties}
            hits = [i for i in ids if keys & self.counties.get(i, set())]
            if len(hits) == 1:
                return hits[0]
            self.ambiguous[base] += 1
            return None
        self.unmatched[base] += 1
        return None


def city_events(cmap: ChinaMap) -> dict:
    cufed = load_interim("cn_cufed")
    cities = cmap.cities
    match = CityMatcher(cities, cufed["counties"])
    state_of_city = {c["id"]: c["states"][0] for c in cities}
    type_of = {it: t["id"] for t in FLOOD_TYPES for it in t["incident_types"]}
    ids = [t["id"] for t in FLOOD_TYPES]
    per_city = defaultdict(lambda: {"total": 0, **{i: 0 for i in ids}, "last_date": None})
    per_state = defaultdict(lambda: {"total": 0, "statewide": 0, "by_type": {i: 0 for i in ids}})
    events = cufed["events"]
    as_of = max(e["end"] or e["start"] for e in events)
    recent, matched = [], 0
    for e in events:
        t = type_of.get(e["type"], "other")
        found = list(dict.fromkeys(c for c in (match(p, e["counties"]) for p in e["prefectures"]) if c))
        matched += bool(found)
        for c in found:
            row = per_city[c]
            row["total"] += 1
            row[t] += 1
            row["last_date"] = max(row["last_date"] or "", e["start"])
        for s in dict.fromkeys(state_of_city[c] for c in found):
            per_state[s]["total"] += 1
            per_state[s]["by_type"][t] += 1
        if found and _days(e["start"], as_of) <= RECENT_DAYS:
            recent.append({"disaster": e["id"], "type": t, "incident_type": e["type"],
                           "title": f"{'、'.join(next(c['name'] for c in cities if c['id'] == i) for i in found[:3])}"
                                    f"{'等' if len(found) > 3 else ''}城市内涝",
                           "date": e["start"], "state": state_of_city[found[0]], "counties": found,
                           "statewide": False, "areas": len(found)})
    print(f"    CUFED: {matched} of {len(events)} events matched to a city; unmatched names "
          f"{match.unmatched.most_common(8)}; ambiguous {match.ambiguous.most_common(5)}")
    rows = []
    for county in cmap.world["counties"]:  # world.json counties order, keyed by geoid
        city = per_city.get(cmap.city_of_geoid.get(county["geoid"]))
        rows.append([county["geoid"], *(city[k] for k in ("total", *ids)), city["last_date"]] if city
                    else [county["geoid"], 0, *(0 for _ in ids), None])
    first = min(e["start"] for e in events)
    return {
        "window": [first, as_of], "as_of": as_of,
        "rule": ("Urban flood events in CUFED (compiled from news reports, 2005–2024) that name the city; an event "
                 "touching several cities counts once in each. Counts follow how often flooding was reported, which "
                 "also rises with a city's size and press coverage."),
        "types": FLOOD_TYPES,
        "counties": {"columns": ["geoid", "total", *ids, "last_date"], "rows": rows},
        "states": dict(per_state), "recent_days": RECENT_DAYS,
        "recent": sorted(recent, key=lambda r: r["date"], reverse=True),
    }


def _days(a: str, b: str) -> int:
    from datetime import date

    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def major_events() -> dict:
    events = load_interim("cn_cfdid")["events"]
    cat_id = {t["category"]: t["id"] for t in MAJOR_TYPES}
    ids = [t["id"] for t in MAJOR_TYPES]
    parents = [e for e in events if e["level"] == "L1" and (e["loss_m_2023"] or 0) * 1e6 >= MAJOR_YUAN]
    children = defaultdict(list)
    for e in events:
        if e["level"] == "L2":
            children[e["id"].rsplit("-", 1)[0]].append(e)
    states = defaultdict(lambda: {"count": {i: 0 for i in ids}, "cost_usd": {i: 0.0 for i in ids}})
    by_year = defaultdict(lambda: {"events": 0, "cost_usd": 0.0})
    for e in parents:
        t = cat_id.get(e["category"], "flooding")
        loss = e["loss_m_2023"] * 1e6
        provs = [PROVINCE_EN[p] for p in e["provinces"] if p in PROVINCE_EN]
        share = {}
        if len(provs) == 1:
            share[provs[0]] = loss
        for ch in children[e["id"]]:
            if len(ch["provinces"]) == 1 and ch["loss_m_2023"] and ch["provinces"][0] in PROVINCE_EN:
                share[PROVINCE_EN[ch["provinces"][0]]] = share.get(PROVINCE_EN[ch["provinces"][0]], 0) + ch["loss_m_2023"] * 1e6
        for p in provs:
            states[p]["count"][t] += 1
            states[p]["cost_usd"][t] += share.get(p, 0.0)
        y = by_year[e["start"][0]]
        y["events"] += 1
        y["cost_usd"] += loss
    years = sorted({e["start"][0] for e in events})
    worst = sorted(parents, key=lambda e: -e["loss_m_2023"])[:10]

    def title(e):
        provs = "、".join(PROVINCE_EN.get(p, p) for p in e["provinces"][:3]) + ("等" if len(e["provinces"]) > 3 else "")
        what = f"台风{e['typhoon']}" if e["typhoon"] else {"rainstorm flood": "暴雨洪涝", "snowmelt flood": "融雪洪水",
                                                         "ice-jam flood": "凌汛", "dam-break flood": "溃坝洪水"}.get(e["category"], "洪涝")
        return f"{e['start'][0]} 年 {e['start'][1]} 月 {provs}{what}"

    return {
        "years": [years[0], years[-1]], "final": True, "unit": "CNY, 2023 prices",
        "rule": (f"Flood disasters in CFDID (1994–2023) with direct losses of at least ¥{MAJOR_YUAN / 1e8:.0f} 亿 at 2023 "
                 "prices (CFDID's own CPI adjustment), from the China Water Resources Yearbook, the Yearbook of "
                 "Meteorological Disasters in China and the national Top Ten Natural Disasters. A province counts every "
                 "such event that touched it; its cost is the part CFDID reports for that province alone, so "
                 "province costs do not add up to the national total."),
        "types": [{"id": t["id"], "name": t["name"]} for t in MAJOR_TYPES],
        "states": {p: {"count": v["count"], "cost_usd": {k: round(c) for k, c in v["cost_usd"].items()}}
                   for p, v in sorted(states.items())},
        "national": {
            "events": len(parents), "cost_usd": round(sum(e["loss_m_2023"] for e in parents) * 1e6),
            "deaths": round(sum(e["deaths"] or 0 for e in parents)),
            "by_year": [{"year": y, "events": by_year[y]["events"], "cost_usd": round(by_year[y]["cost_usd"])}
                        for y in range(years[0], years[-1] + 1)],
            "costliest": [{"name": title(e), "type": next(t["name"] for t in MAJOR_TYPES if t["id"] == cat_id.get(e["category"], "flooding")),
                           "begin": "-".join(f"{v:02d}" for v in e["start"] if v), "cost_usd": round(e["loss_m_2023"] * 1e6),
                           "deaths": round(e["deaths"]) if e["deaths"] is not None else None} for e in worst],
        },
    }


def build() -> None:
    cmap = ChinaMap()
    fema = city_events(cmap)
    noaa = major_events()
    write_web("disasters.json", {
        "version": 1, "sources": ["cn_cufed", "cn_cfdid"],
        "vintage": {"fema": f"CUFED urban flood events, {fema['window'][0][:4]}–{fema['as_of'][:4]}",
                    "noaa": f"CFDID flood disasters {noaa['years'][0]}–{noaa['years'][1]}"},
        "fema": fema, "noaa": noaa,
    })
    print(f"    {sum(r[1] > 0 for r in fema['counties']['rows'])} cities with a recorded flood event; "
          f"{noaa['national']['events']} major flood disasters ≥ ¥{MAJOR_YUAN / 1e8:.0f} 亿")
