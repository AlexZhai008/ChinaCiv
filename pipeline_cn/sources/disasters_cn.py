"""China disaster records: floods (CFDID, CUFED) and typhoon losses, all CC BY 4.0 deposits on Zenodo."""

from __future__ import annotations

from pipeline.core.source import SourceInfo

from ._files import FileSource

Z = "https://zenodo.org/api/records/{rec}/files/{name}/content"


# Prefecture-level cities that share a romanization: 苏州/宿州, 福州/抚州, 台州/泰州, 玉林/榆林, 宜春/伊春.
AMBIGUOUS = ["320500", "341300", "350100", "361000", "331000", "321200", "450900", "610800", "360900", "230700"]


def _z(rec, name, rel=None):
    return Z.format(rec=rec, name=name.replace(" ", "%20").replace("(", "%28").replace(")", "%29")), rel or name


def _num(v):
    import math

    if v is None or v in ("", "NA") or (isinstance(v, float) and math.isnan(v)):
        return None
    return float(v)


class Cfdid(FileSource):
    info = SourceInfo(
        id="cn_cfdid",
        title="CFDID: China Flood Disaster Impact Database (1994–2023)",
        publisher="Shibo Cui et al. (Zenodo; Earth System Science Data 2026)",
        homepage="https://zenodo.org/records/22918521",
        license="CC BY 4.0",
        description="Flood disaster events in China compiled from official and published records, each with its "
                    "province, dates, flood type, deaths and missing, affected population and direct loss in yuan.",
        used_for=["disasters.json"],
    )
    FILES = [_z(22918521, "China Flood Disaster Impact Database.csv", "cfdid.csv"),
             _z(22918521, "data_dictionary.csv"), _z(22918521, "README.md")]

    def process(self) -> dict:
        import csv

        events = []
        with open(self.path("cfdid.csv"), encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                n = lambda k: _num(float(r[k])) if r[k] not in ("", None) else None
                events.append({
                    "level": r["Event level"], "id": r["Event ID"],
                    "start": [int(r["Start year"]), int(r["Start month"]), int(float(r["Start day"])) if r["Start day"] else None],
                    "provinces": [p.strip() for p in r["Province"].split(",") if p.strip()],
                    "where": r["Specific location"] or None, "category": r["Disaster category"],
                    "typhoon": r["Typhoon information"] or None,
                    "deaths": n("Deaths and missing persons (persons)"),
                    "affected_k": n("Affected population (thousand persons)"),
                    "loss_m": n("Direct economic losses (million CNY)"),
                    "loss_m_2023": n("Direct economic losses (2023 constant prices, million CNY)"),
                    "source": r["Data source"]})
        return {"events": events, "vintage": "CFDID v1 (1994–2023)", "_files": ["cfdid.csv"]}


class Cufed(FileSource):
    info = SourceInfo(
        id="cn_cufed",
        title="CUFED: a multi-scale urban flood event dataset for China (2005–2024)",
        publisher="Haipeng Lu et al. (Zenodo)",
        homepage="https://zenodo.org/records/22322159",
        license="CC BY 4.0",
        description="Urban flood events in China derived from news reports, each naming the prefecture-level "
                    "cities and counties affected, with dates, flood type and reported losses.",
        used_for=["disasters.json"],
    )
    FILES = [_z(22322159, "CUFED_event_records_2005_2024.xlsx", "cufed.xlsx")] + [
        (f"https://geo.datav.aliyun.com/areas_v3/bound/{code}_full.json", f"datav/{code}_full.json")
        for code in AMBIGUOUS]

    def process(self) -> dict:
        """Tidy event rows, plus the county names of the cities whose names share a romanization
        (Fuzhou, Suzhou, ...), so a builder can tell them apart by the counties an event names."""
        import json

        import openpyxl

        ws = openpyxl.load_workbook(self.path("cufed.xlsx"), read_only=True).worksheets[0]
        rows = ws.iter_rows(values_only=True)
        head = next(rows)
        events = []
        for r in rows:
            d = dict(zip(head, r))
            if not d.get("event_id"):
                continue
            split = lambda v: [p.strip() for p in str(v or "").split(";") if p.strip()]
            events.append({"id": d["event_id"], "start": str(d["start_date"])[:10], "end": str(d["end_date"])[:10],
                           "prefectures": split(d["prefecture_unit"]), "counties": split(d["county_unit"]),
                           "type": d["flood_type"], "affected_10k": _num(d["affected_population_10k"]),
                           "loss_100m": _num(d["economic_loss_100m_cny"]), "records": d["record_count"]})
        counties = {code: [f["properties"]["name"] for f in json.loads(self.path(f"datav/{code}_full.json").read_bytes())["features"]]
                    for code in AMBIGUOUS}
        return {"events": events, "counties": counties, "vintage": "CUFED (2005–2024)",
                "_files": ["cufed.xlsx"] + [f"datav/{c}_full.json" for c in AMBIGUOUS]}
