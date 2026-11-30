"""The China map the builders place things on: grid, projection, owners and the city of each hex.

world.json and cities.json are made by scripts/china_world.py and scripts/china_data.py; the
projection comes from data/china_world_index.json. Point placement follows those scripts: a point
maps to the hex under it, or to the nearest China land hex within SNAP_RINGS (coastal and border sites).
"""

from __future__ import annotations

import json
from functools import cached_property

from pipeline.core.hexgrid import HexGrid
from pipeline.core.paths import DATA, WEB_DATA
from pipeline.core.store import atomic_write_text
from scripts.china_world import load_projection

SNAP_RINGS = 2


def read_web(name: str):
    return json.loads((WEB_DATA / name).read_bytes())


def write_web(name: str, data) -> None:
    """Like pipeline.core.store.write_web, but UTF-8 text unescaped, as scripts/china_data.py writes web/data."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    atomic_write_text(WEB_DATA / name, text)
    print(f"    → web/data/{name} ({len(text.encode()) / 1e3:.0f} kB)")


class ChinaMap:
    def __init__(self):
        self.world = read_web("world.json")
        self.grid = HexGrid(**self.world["grid"])
        self.proj = load_projection(DATA / "china_world_index.json")
        self.owner = self.world["owner"]
        self.county = self.world["county"]
        self.states = self.world["states"]  # [{fips, abbr, name}]
        self.abbr = [s["abbr"] for s in self.states]

    @cached_property
    def cities(self) -> list[dict]:
        return read_web("cities.json")

    @cached_property
    def city_of_geoid(self) -> dict[str, str]:
        """world.json county geoid → cities.json id (a city row lists its member county geoids)."""
        return {g: c["id"] for c in self.cities for g in c.get("counties", [])}

    def center(self, cell: int) -> tuple[float, float]:
        return self.grid.center(*self.grid.col_row(cell))

    def land_cell(self, x: float, y: float, rings: int = SNAP_RINGS) -> int:
        """The China land hex at x/y, else the nearest one up to `rings` away; -1 if none."""
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in self.grid.neighbours(c) if n not in seen]
            seen.update(ring)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: (self.center(n)[0] - x) ** 2 + (self.center(n)[1] - y) ** 2)
            frontier = ring
        return -1

    def place(self, lon: float, lat: float, rings: int = SNAP_RINGS) -> tuple[float, float, int]:
        x, y = self.proj.forward(lon, lat)
        return x, y, self.land_cell(x, y, rings)

    def state_of(self, cell: int) -> str | None:
        return self.abbr[self.owner[cell]] if cell >= 0 and self.owner[cell] >= 0 else None

    def city_at(self, cell: int) -> str | None:
        c = self.county[cell] if cell >= 0 else -1
        return self.city_of_geoid.get(self.world["counties"][c]["geoid"]) if c >= 0 else None
