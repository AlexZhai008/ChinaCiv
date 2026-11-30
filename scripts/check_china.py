"""Check the Chinese browser data and spatial references."""
import json
import math
from pathlib import Path

from pipeline.core.hexgrid import HexGrid


DATA = Path(__file__).resolve().parents[1] / "web" / "data"


def load(name):
    return json.loads((DATA / f"{name}.json").read_bytes())


def component_sizes(links):
    graph = {}
    for a, b, *_ in links:
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    unseen = set(graph)
    sizes = []
    while unseen:
        pending = [unseen.pop()]
        size = 0
        while pending:
            adjacent = graph[pending.pop()] & unseen
            pending.extend(adjacent)
            unseen.difference_update(adjacent)
            size += 1
        sizes.append(size)
    return sizes


def main():
    world, cities, provinces, lenses = map(load, ("world", "cities", "states", "lenses"))
    grid = HexGrid(**world["grid"])
    for key in ("owner", "county", "elev", "water", "cover", "relief"):
        assert len(world[key]) == grid.size, key
    assert len(provinces) == 34 and len(cities) == 370
    assert all(-2 <= o < len(provinces) for o in world["owner"])
    assert all(-1 <= c < len(world["counties"]) for c in world["county"])
    assert len({c["id"] for c in cities}) == len(cities)
    assert len({s["fips"] for s in provinces}) == len(provinces)
    assert [s["fips"] for s in provinces] == [s["fips"] for s in world["states"]]
    sources = {s["id"] for s in load("sources")}
    for city in cities:
        assert all(0 <= c < grid.size for c in city["footprint"])
        assert all(world["owner"][c] >= 0 for c in city["footprint"])
        position = city["position"]
        assert position["source"] in sources and position["datum"] == "GCJ-02"
        assert 70 < position["lon"] < 140 and 15 < position["lat"] < 55
        cell = city["cell"]
        if cell is not None:
            assert cell in city["footprint"]
            assert math.dist((city["x"], city["y"]), grid.center(*grid.col_row(cell))) <= 2.5 * grid.radius + 0.01
    assert next(c for c in cities if c["id"] == "460300")["cell"] is None
    for record in [*cities, *provinces, load("nation")["nation"]]:
        if record["gdp"] is not None:
            assert record["gdp"] > 0 and record["gdp_year"] == 2024 == record["metric_meta"]["gdp"]["year"]
        if record["population"] is not None:
            assert record["population"] > 0 and record["metric_meta"]["pop"]["year"] == 2024
        for metric, info in record["metric_meta"].items():
            assert set(info["sources"]) <= sources, (metric, info["sources"])
    areas = load("counties")
    assert [r[0] for r in areas["rows"]] == [c["geoid"] for c in world["counties"]]
    assert all(len(r) == len(areas["columns"]) for r in areas["rows"])
    for lens in lenses["lenses"]:
        assert len(lens["values"]) == grid.size and lens["source"] in sources, lens["id"]
        assert lens["domain"][0] < lens["domain"][1], lens["id"]
        assert all(v is None or world["county"][i] >= 0 for i, v in enumerate(lens["values"])), lens["id"]
    infrastructure = load("infrastructure")
    for key in ("roads", "rail"):
        assert all(a < b and b in grid.neighbours(a) for a, b, *_ in infrastructure[key]), key
        assert all(-2 not in (world["owner"][a], world["owner"][b]) and max(world["owner"][a], world["owner"][b]) >= 0
                   for a, b, *_ in infrastructure[key]), key
    for links, minimum in ((infrastructure["roads"], 0.90), ([r for r in infrastructure["rail"] if r[2] == 0], 0.85)):
        sizes = component_sizes(links)
        assert sizes and max(sizes) / sum(sizes) >= minimum, sizes
    resources = load("resources") or {}
    for resource in resources.get("types", []):
        assert resource["category"] in ("energy", "mineral"), resource["id"]
    placed_ports = []
    for port in infrastructure["ports"]:
        if port["coordinate_source"] == "poi_datav_lookup":
            assert port["cell"] is port["x"] is port["y"] is None and port["source"] in sources
        else:
            placed_ports.append(port)
    for sites in (resources.get("items", []), load("wonders")["wonders"], infrastructure["airports"], placed_ports):
        assert all(0 <= item["cell"] < grid.size and item["source"] in sources for item in sites)
    census = load("citizens")
    for data in [census["national"], *census["cities"].values()]:
        for key in ("age", "education"):
            if key in data:
                assert abs(sum(data[key]["shares"].values()) - 1) <= .001
                assert data[key]["source"].startswith("https://")
    print(f"PASS {grid.size:,} hexes, {len(cities)} city rows, {len(provinces)} province rows, "
          f"{len(lenses['lenses'])} lenses, {len(sources)} source entries, "
          f"{len(census['cities'])} city census views.")


if __name__ == "__main__":
    main()
