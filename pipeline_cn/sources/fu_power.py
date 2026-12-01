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
        title="中国电力传输网络空间数据集（2015、2020、2025 年）",
        publisher="Jingying Fu, Weiwei Liu, Yitong Yin, Gang Lin (Figshare)",
        homepage="https://doi.org/10.6084/m9.figshare.31569094",
        license="CC BY 4.0",
        description="中国在运电厂（风电、煤电、光伏、水电、油气、生物质、核电）的点位坐标、装机容量（MW）和投运年份；"
                    "使用 2025 年快照。",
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
        return {"plants": plants, "vintage": "2025 年快照（Figshare 第 4 版，2026）", "_files": [ZIP]}
