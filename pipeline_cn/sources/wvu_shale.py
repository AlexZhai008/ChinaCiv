"""World shale plays (WRI and West Virginia University, after EIA/ARI 2013): the Chinese play outlines."""

from __future__ import annotations

from pipeline.core.source import SourceInfo

from ._files import FileSource, read_vector

ZIP = "playsAndBasins.zip"


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None

GDB = "playsAndBasins/Data_02142014.gdb"
LAYER = "World_Unconventional_Shale_Plays_2013_v2"


def _lonlat(x, y, z=None):
    import numpy as np

    lon = np.degrees(np.asarray(x) / 6378137.0)
    lat = np.degrees(2 * np.arctan(np.exp(np.asarray(y) / 6378137.0)) - np.pi / 2)
    return lon, lat


class WvuShale(FileSource):
    info = SourceInfo(
        id="cn_shale_plays",
        title="全球非常规油气资源：页岩区带",
        publisher="世界资源研究所；西弗吉尼亚大学 GIS 技术中心（依据 EIA/ARI 2013）",
        homepage="https://energydata.info/dataset/world-unconventional-hydrocarbon-resources-shale-basins",
        license="CC BY 4.0",
        description="美国能源信息署（EIA/ARI）2013 年全球页岩资源评估中的页岩区带轮廓，含盆地、层位、油气类型和远景面积。"
                    "此处使用中国境内的 16 个区带。",
        used_for=["resources.json"],
    )
    FILES = [("https://mapwv.gov/unconventionalresources/dev/documents/playsAndBasins.zip", ZIP)]

    def process(self) -> dict:
        from shapely import wkb
        from shapely.geometry import MultiPolygon
        from shapely.ops import transform

        plays = []
        for r in read_vector(f"/vsizip/{self.path(ZIP).as_posix()}/{GDB}", LAYER, geometry=True):
            if r.get("Country") != "China":
                continue
            # The geodatabase is in Web Mercator (EPSG:3857).
            g = transform(_lonlat, wkb.loads(r["geometry"])).simplify(0.02)
            polys = g.geoms if isinstance(g, MultiPolygon) else [g]
            rings = [[(round(x, 3), round(y, 3)) for x, y in ring.coords]
                     for p in polys for ring in (p.exterior, *p.interiors)]
            plays.append({"basin": r["Basin_Name"], "name": r["Shale_Formation"], "hydrocarbon": r["Hydrocarbon_Type"],
                          "age": r["Geologic_Age"], "lithology": r["Lithology"],
                          "area_km2": _num(r["Prospective_Area_SqKm"]), "rings": rings})
        return {"plays": plays, "vintage": "EIA/ARI 2013 年评估（WRI/WVU 2014 年 GIS）", "_files": [ZIP]}
