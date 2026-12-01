"""WRI Global Power Plant Database v1.3.0 (CC BY 4.0): China's nuclear plants, and coal plants of 2,000 MW or more
(the 2025 China dataset lacks most large coastal coal plants; the builder adds those with no 2025 plant nearby)."""

from __future__ import annotations

import csv
import io
import zipfile

from pipeline.core.source import SourceInfo

from ._files import FileSource

ZIP = "global_power_plant_database_v_1_3.zip"


class WriGppd(FileSource):
    info = SourceInfo(
        id="cn_gppd_nuclear",
        title="全球电厂数据库 v1.3.0",
        publisher="世界资源研究所（WRI）",
        homepage="https://datasets.wri.org/datasets/global-power-plant-database",
        license="CC BY 4.0",
        description="全球电厂的坐标和装机容量（数据截至 2021 年，已停止维护）。用于补充 2025 年中国电厂数据集中缺少的核电站，"
                    "以及该数据集缺少的 2,000 兆瓦及以上沿海燃煤电厂。",
        used_for=["resources.json"],
    )
    FILES = [("https://wri-dataportal-prod.s3.amazonaws.com/manual/global_power_plant_database_v_1_3.zip", ZIP)]

    def process(self) -> dict:
        with zipfile.ZipFile(self.path(ZIP)) as z:
            rows = csv.DictReader(io.TextIOWrapper(z.open("global_power_plant_database.csv"), encoding="utf-8"))
            plants = [{"type": r["primary_fuel"].lower(), "name": r["name"], "name_en": r["name"], "lat": float(r["latitude"]),
                       "lon": float(r["longitude"]), "mw": float(r["capacity_mw"]),
                       "year": int(float(r["commissioning_year"])) if r["commissioning_year"] else None}
                      for r in rows if (r["country"] == "CHN" and r["primary_fuel"] == "Nuclear") or (r["country"] in ("CHN", "TWN") and
                                                                         r["primary_fuel"] in ("Coal", "Hydro") and float(r["capacity_mw"]) >= 1000)]
        return {"plants": plants, "vintage": "v1.3.0（2021）", "_files": [ZIP]}
