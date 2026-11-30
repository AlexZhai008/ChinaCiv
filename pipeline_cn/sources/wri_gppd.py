"""WRI Global Power Plant Database v1.3.0 (CC BY 4.0): used for China's nuclear plants only."""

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
        title="Global Power Plant Database v1.3.0",
        publisher="World Resources Institute",
        homepage="https://datasets.wri.org/datasets/global-power-plant-database",
        license="CC BY 4.0",
        description="Power plants worldwide with coordinates and capacity (data to 2021; no longer maintained). "
                    "Used only to add Chinese nuclear plants missing from the 2025 China plant dataset.",
        used_for=["resources.json"],
    )
    FILES = [("https://wri-dataportal-prod.s3.amazonaws.com/manual/global_power_plant_database_v_1_3.zip", ZIP)]

    def process(self) -> dict:
        with zipfile.ZipFile(self.path(ZIP)) as z:
            rows = csv.DictReader(io.TextIOWrapper(z.open("global_power_plant_database.csv"), encoding="utf-8"))
            plants = [{"type": "nuclear", "name": r["name"], "name_en": r["name"], "lat": float(r["latitude"]),
                       "lon": float(r["longitude"]), "mw": float(r["capacity_mw"]),
                       "year": int(float(r["commissioning_year"])) if r["commissioning_year"] else None}
                      for r in rows if r["country"] == "CHN" and r["primary_fuel"] == "Nuclear"]
        return {"plants": plants, "vintage": "v1.3.0 (2021)", "_files": [ZIP]}
