"""China's power plants, 2025 (Fu et al., Figshare, CC BY 4.0): plant points with technology and MW."""

from __future__ import annotations

from pipeline.core.source import SourceInfo

from ._files import FileSource, read_vector

FIG = "https://ndownloader.figshare.com/files/"
ZIP = "power_infrastructure_2025.zip"


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class FuPower(FileSource):
    info = SourceInfo(
        id="cn_power_plants",
        title="A spatial dataset of China's power transmission network for 2015, 2020 and 2025",
        publisher="Jingying Fu, Weiwei Liu, Yitong Yin, Gang Lin (Figshare)",
        homepage="https://doi.org/10.6084/m9.figshare.31569094",
        license="CC BY 4.0",
        description="Operating power plants in China (wind, coal, solar, hydropower, oil/gas, bioenergy, nuclear) "
                    "with point coordinates, installed capacity in MW and start year; the 2025 snapshot.",
        used_for=["resources.json"],
    )
    FILES = [(FIG + "67161407", ZIP), (FIG + "67161515", "DATA_DICTIONARY.md"), (FIG + "67161521", "README.md")]

    def process(self) -> dict:
        rows = read_vector(f"/vsizip/{self.path(ZIP).as_posix()}/power_infrastructure_2025/power_plant_2025.shp")
        plants = []
        for r in rows:
            lat, lon, mw = _num(r["Latitude"]), _num(r["Longitude"]), _num(r["capacity"])
            if lat is None or lon is None or not mw or r["Status"] != "operating":
                continue
            year = _num(r["Start_year"])
            plants.append({"type": r["Type"], "name": (r["Plant____1"] or r["Plant___Pr"] or "").strip(),
                           "name_en": (r["Plant___Pr"] or "").strip(), "lat": round(lat, 5), "lon": round(lon, 5),
                           "mw": mw, "year": int(year) if year else None, "province": r["Subnationa"],
                           "area": r["Major_area"]})
        return {"plants": plants, "vintage": "2025 snapshot (Figshare v4, 2026)", "_files": [ZIP]}
