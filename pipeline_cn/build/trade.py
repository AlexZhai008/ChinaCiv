"""Trade routes for China: the largest inter-provincial flows of goods, as caravan routes between provinces.

The China counterpart of pipeline/build/trade.py, writing the same trade.json contract. China publishes no
FAF-style freight survey; the closest open source is CEADs' 2020 provincial multi-regional input-output
table, which estimates what each province's goods sectors sell to every other province (intermediate
and final use, in yuan). Here:

* A zone is a province-level region (31 mainland provinces; the table has no Hong Kong, Macao or Taiwan).
* Only the goods sectors count (01–24: agriculture, mining and manufacturing), so a route is trade in
  goods, comparable to freight. Services, utilities and construction are left out.
* Both directions are summed; flows within a province are not routes. Anchors (each province's most
  populous mapped city) must be at least MIN_KM apart, and the TOP_N largest by value are kept.
* The table splits no transport mode, so every route has the single mode "not split"; there is no tonnage.

Values are in million current yuan (the contract's `value_musd` field, read with the yuan currency of
nation.json). Each route's `path` follows the road links in infrastructure.json, as upstream: a drawing aid.
"""

from __future__ import annotations

import math
from collections import defaultdict

from pipeline.build.trade import road_graph, shortest_path
from pipeline.core.store import load_interim, load_interim_payload

from ._china import ChinaMap, read_web, write_web

REQUIRES = ["cn_mrio_2020"]
PRODUCES = ["trade.json"]

TOP_N = 40
MIN_KM = 250
PARTNERS = 5
GOODS = {f"{i:02d}" for i in range(1, 25)}
MODE = "multiple"
SHORT_SECTOR = {
    "01": "Farm products", "02": "Coal", "03": "Oil and gas", "04": "Metal ores", "05": "Other minerals",
    "06": "Food and tobacco", "07": "Textiles", "08": "Clothing and leather", "09": "Wood and furniture",
    "10": "Paper and printing", "11": "Refined fuels", "12": "Chemicals", "13": "Building materials",
    "14": "Metals", "15": "Metal products", "16": "General machinery", "17": "Special machinery",
    "18": "Transport equipment", "19": "Electrical equipment", "20": "Electronics", "21": "Instruments",
    "22": "Other manufactures", "23": "Scrap and waste", "24": "Machinery repair",
}
RULE = (f"The {TOP_N} largest flows of goods between provinces in CEADs' 2020 multi-regional input-output table: "
        "what the agriculture, mining and manufacturing sectors of one province sell to firms, households, "
        "government and investment in another. Both directions are summed; trade inside a province is left out, as "
        f"are pairs whose anchor cities are less than {MIN_KM} km apart. Values are model estimates in current "
        "yuan; the table gives no tonnage or transport mode.")
PATH_NOTE = ("The table says which province sells to which, not how the goods travel or between which cities: the "
             "line between the two provinces' largest cities is a drawing aid.")
CALLOUT = ("Values are estimates from an input-output model (CEADs 2020), in current yuan: what each province's goods "
           "sectors sell to other provinces, not freight that was weighed. Exports abroad are counted separately.")


def build() -> None:
    cmap = ChinaMap()
    payload = load_interim_payload("cn_mrio_2020")
    mrio = payload["data"]
    states = {s["abbr"]: s for s in cmap.states}
    cities = read_web("cities.json")

    # Zones: one per province, anchored on its most populous city on the map.
    zones = {}
    for prov in mrio["provinces"]:
        s = states[prov]
        members = sorted((c for c in cities if prov in c.get("states", [])),
                         key=lambda c: -(c.get("population") or 0))
        lead = next((c for c in members if c.get("cell") is not None), None)
        anchor = {"cell": lead["cell"], "x": lead["x"], "y": lead["y"], "city": lead["id"]} if lead else None
        zones[s["fips"]] = {"id": s["fips"], "faf": [s["fips"]], "name": s["name"], "short": prov, "kind": "province",
                            "states": [prov], "cities": [c["id"] for c in members], "counties": len(members),
                            "anchor": anchor}
    zid = {prov: states[prov]["fips"] for prov in mrio["provinces"]}

    pair = defaultdict(float)  # (a, b) a < b → million yuan
    by_sector = defaultdict(lambda: defaultdict(float))
    partner = defaultdict(lambda: defaultdict(float))
    within, out, inflow = defaultdict(float), defaultdict(float), defaultdict(float)
    for key, yuan in mrio["flows"].items():
        sector, o, d = key.split("|")
        if sector not in GOODS:
            continue
        v = yuan / 1e6
        a, b = zid[o], zid[d]
        if a == b:
            within[a] += v
            continue
        out[a] += v
        inflow[b] += v
        k = (a, b) if a < b else (b, a)
        pair[k] += v
        by_sector[k][sector] += v
        partner[a][b] += v
        partner[b][a] += v
    exports = defaultdict(float)
    for key, yuan in mrio["exports"].items():
        sector, o = key.split("|")
        if sector in GOODS:
            exports[zid[o]] += yuan / 1e6

    cands = []
    for (a, b), value in pair.items():
        za, zb = zones[a]["anchor"], zones[b]["anchor"]
        if not za or not zb:
            continue
        dist = math.dist((za["x"], za["y"]), (zb["x"], zb["y"]))
        if dist >= MIN_KM:
            cands.append((value, dist, a, b))
    cands.sort(key=lambda t: (-t[0], t[2], t[3]))

    infra = read_web("infrastructure.json")
    links = road_graph(infra)
    routes, used = [], set()
    for rank, (value, dist, a, b) in enumerate(cands[:TOP_N], 1):
        top = max(by_sector[(a, b)].items(), key=lambda kv: kv[1])[0]
        used.add(top)
        routes.append({"a": a, "b": b, "rank": rank, "value_musd": round(value, 1), "tons_k": None, "tmiles_m": None,
                       "modes": {MODE: 1.0}, "top_mode": MODE, "top_commodity": top, "dist_km": round(dist),
                       "path": shortest_path(cmap.grid, cmap.owner, links, zones[a]["anchor"]["cell"],
                                             zones[b]["anchor"]["cell"])})

    for z, zone in zones.items():
        ps = sorted(([o, round(v, 1), MODE] for o, v in partner[z].items() if v > 0), key=lambda p: (-p[1], p[0]))
        zone["partners"] = ps[:PARTNERS]
        zone["totals_musd"] = {"within": round(within[z], 1), "other_zones": round(out[z] + inflow[z], 1),
                               "import": None, "export": round(exports[z], 1)}

    write_web("trade.json", {
        "version": 1, "vintage": payload["vintage"], "year": 2020, "sources": ["cn_mrio_2020"],
        "rule": RULE, "path_note": PATH_NOTE, "callout": CALLOUT,
        "zones_note": ("Each province-level region is one zone. Value of goods it sells to or buys from other "
                       "provinces, what stays inside it, and its exports abroad. Hover to outline its cities; click "
                       "to see its routes and partners."),
        "units": {"value_musd": "million current yuan"},
        "modes": [{"id": MODE, "name": "Not split by mode"}],
        "commodities": {k: SHORT_SECTOR[k] for k in sorted(used)},
        "national_musd": {"domestic": round(sum(within.values()) + sum(out.values()), 1), "import": None,
                          "export": round(sum(exports.values()), 1)},
        "zones": sorted(zones.values(), key=lambda z: z["id"]),
        "routes": routes,
    })
    if routes:
        r = routes[0]
        print(f"    {len(zones)} zones, {len(cands)} pairs ≥ {MIN_KM} km, {len(routes)} routes; top: "
              f"{zones[r['a']]['short']} – {zones[r['b']]['short']} ¥{r['value_musd'] / 100:,.0f} 亿")
