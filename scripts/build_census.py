"""Normalize selected 2020 census bulletins and the 2024 provincial GDP table."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import fitz

from fetch_sources import URLS

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources"
GEO = ROOT.parent / "web" / "data" / "geo"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


class Tables(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(compact("".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def geo_codes(filename, key, province=None):
    features = read_json(GEO / filename)["features"]
    return {
        compact(p[key]): str(p["adcode"])
        for item in features if (p := item["properties"])
        if province is None or p["province_adcode"] == province
    }


def html_rows(filename, codes, numeric):
    full = re.compile(numeric).fullmatch
    seen = {}
    rows = Tables((SOURCES / filename).read_text(encoding="utf-8-sig")).rows
    for row in rows:
        if len(row) != 5 or row[0] not in codes or not all(map(full, row[1:])):
            continue
        if row[0] in seen:
            assert seen[row[0]] == row[1:], (filename, row)
        seen[row[0]] = row[1:]
    return {codes[name]: values for name, values in seen.items()}


def pdf_rows(filename, pages, codes, numeric):
    row_re = re.compile(r"\s*([\u3400-\u9fff]+)\s+(" + numeric + r")\s+(" + numeric +
                        r")\s+(" + numeric + r")\s+(" + numeric + r")\s*")
    seen = {}
    with fitz.open(SOURCES / filename) as document:
        for page in pages:
            for line in document[page].get_text(sort=True).splitlines():
                row = row_re.fullmatch(line)
                if row and row[1] in codes:
                    assert row[1] not in seen, (filename, row[1])
                    seen[row[1]] = row.groups()[1:]
    return {codes[name]: values for name, values in seen.items()}


def census_record(age, education, age_file, edu_file):
    age = list(map(float, age))
    education = list(map(int, education))
    assert abs(sum(age[:3]) - 100) < 0.021 and 0 <= age[3] <= age[2]
    assert all(0 < v < 100000 for v in education) and sum(education) <= 100000
    return {
        "age": age, "education": education,
        "age_source": URLS[age_file], "education_source": URLS[edu_file],
    }


def make_census(provinces):
    national_codes = {"全国": "100000", **provinces}
    age_filename, edu_filename = "nbs-age.html", "nbs-education.html"
    ages = html_rows(age_filename, national_codes, r"\d+\.\d+")
    educations = html_rows(edu_filename, national_codes, r"\d{4,5}")
    assert len(ages) == len(educations) == 32, (ages.keys(), educations.keys())
    national = {
        code: census_record(age, educations[code], age_filename, edu_filename)
        for code, age in ages.items()
    }
    cities = {code: national[code] for code in ("110000", "120000", "310000", "500000")}

    sichuan_codes = geo_codes("cities.geojson", "name", province=510000)
    age_filename, edu_filename = "sichuan-age.pdf", "sichuan-education.pdf"
    ages = pdf_rows(age_filename, [1], sichuan_codes, r"\d+\.\d+")
    educations = pdf_rows(edu_filename, [0], sichuan_codes, r"\d{4,5}")
    assert len(ages) == len(educations) == 21, (ages.keys(), educations.keys())
    for code, age in ages.items():
        cities[code] = census_record(age, educations[code], age_filename, edu_filename)

    # Whole-city values are published in bulletin prose as well as separate tables.
    city_bulletins = {
        "440100": ([13.87, 74.72, 11.41, 7.82], [27277, 22005, 29480, 13777], "guangzhou-age.html", "guangzhou-education.html"),
        "440300": ([15.11, 79.53, 5.36, 3.22], [28849, 20695, 31220, 11512], "shenzhen.html", "shenzhen.html"),
        "420100": ([13.05, 69.72, 17.23, 11.81], [33867, 19690, 25342, 13649], "wuhan-age.html", "wuhan-education.html"),
        "330100": ([13.02, 70.12, 16.87, 11.66], [29317, 15366, 26227, 20642], "hangzhou.html", "hangzhou.html"),
    }
    for code, (age, edu, age_filename, edu_filename) in city_bulletins.items():
        evidence = ([(f"{v:.2f}", age_filename) for v in age] + [(str(v), edu_filename) for v in edu])
        for text, filename in evidence:
            assert text in (SOURCES / filename).read_text(encoding="utf-8-sig"), (code, filename, text)
        cities[code] = census_record(age, edu, age_filename, edu_filename)

    for province, prefix, expected in [(320000, "jiangsu", 13), (420000, "hubei", 17)]:
        codes = geo_codes("cities.geojson", "name", province=province)
        short = {name.removesuffix("市"): code for name, code in codes.items()}
        if province == 420000:
            short.update({"恩施": codes["恩施土家族苗族自治州"], "神农架": codes["神农架林区"]})
        age_file, edu_file = f"{prefix}-age.html", f"{prefix}-education.html"
        ages = html_rows(age_file, short, r"\d+\.\d+")
        educations = html_rows(edu_file, short, r"\d{4,5}")
        assert len(ages) == len(educations) == expected, (prefix, ages.keys(), educations.keys())
        for code, age in ages.items():
            record = census_record(age, educations[code], age_file, edu_file)
            if code in cities:
                assert record["age"] == cities[code]["age"] and record["education"] == cities[code]["education"]
            else:
                cities[code] = record

    write_json(ROOT / "census.json", {
        "year": 2020, "national": national.pop("100000"), "provinces": national, "cities": cities,
        "age_columns": ["0—14岁", "15—59岁", "60岁及以上", "其中：65岁及以上"],
        "age_unit": "占常住人口比例（%）", "education_columns": ["大专及以上", "高中（含中专）", "初中", "小学"],
        "education_unit": "每10万常住人口中的人数（各学段含在校生、毕业生和肄业生）",
    })


def main():
    provinces = geo_codes("provinces.geojson", "short")
    provinces.update({"内蒙古": "150000", "广西": "450000", "西藏": "540000", "宁夏": "640000", "新疆": "650000"})
    make_census(provinces)
    filename = "gdp-2024.pdf"
    rows = pdf_rows(filename, [80, 81], provinces, r"\d+")
    assert len(rows) == 31, rows.keys()
    out = {}
    for code, values in rows.items():
        gdp, primary, secondary, tertiary = map(int, values)
        assert abs(gdp - primary - secondary - tertiary) <= 1
        out[code] = {"gdp": gdp, "gdp_primary": primary, "gdp_secondary": secondary,
                     "gdp_tertiary": tertiary, "source": URLS[filename]}
    write_json(ROOT / "sector_2024.json", {
        "year": 2024, "unit": "现价人民币亿元",
        "title": "《2025年城口统计年鉴》表14.2 全国各省（自治区、直辖市）国民经济主要指标（2024年）",
        "provinces": out,
    })
    manifest_path = SOURCES / "manifest.json"
    manifest = read_json(manifest_path)
    for filename, url in URLS.items():
        content = (SOURCES / filename).read_bytes()
        retrieved = manifest.get(filename, {}).get("retrieved")
        manifest[filename] = {
            "url": url, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(),
            "retrieved": retrieved or datetime.fromtimestamp((SOURCES / filename).stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        }
    write_json(manifest_path, manifest)
    print("2020 census: 31 provinces + 58 cities. 2024 GDP: 31 provinces.")


if __name__ == "__main__":
    main()
