"""Turn the bulletin extracts (scripts/collect/census7.py → census7.jsonl, scripts/collect/bulletins.py →
bulletins.jsonl) into checked inputs for scripts/china_data.py:

* scripts/inputs/census7_cities.json: 2020 census age shares (%) and education per 100,000 residents for
  prefecture-level units the existing census input lacks, in census.json's layout.
* scripts/inputs/city_bulletins.json: year-end resident population 2021–2023 (万人) and 2024 per-capita disposable
  income of all residents (元) from each unit's statistical bulletins.

Every value keeps the bulletin page, its publisher (the bureau the mirror names), the SHA-256 of the files read
and the sentence quoted. Values failing a consistency check are left out and listed in the printed report.

usage: python -m scripts.collect.merge_bulletins census7.jsonl[,rerun.jsonl] bulletins.jsonl[,more.jsonl]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUTS = ROOT / "scripts" / "inputs"


CACHES = [ROOT / "data" / "raw" / "cn_bulletins" / "census7", ROOT.parent / "cityraw" / "c7"]


def per_10k_files(r):
    """Whether the bulletin files behind a census record state education per 10,000 residents."""
    import hashlib

    from scripts.collect.census7 import per_10k, text_of
    for f in r.get("files", []):
        h = hashlib.sha1(f["url"].encode()).hexdigest()[:12]
        for d in CACHES:
            for ext in (".pdf", ".html"):
                path = d / (h + ext)
                if path.exists():
                    try:
                        if per_10k(text_of(path.read_bytes(), f["url"])):
                            return True
                    except Exception:  # noqa: BLE001
                        pass
    return False


def score(r):
    """How much a record holds: census fields, or bulletin years with a value."""
    if "years" in r:
        return sum(("pop" in y) + ("income" in y) for y in r["years"].values())
    return ("age" in r) + ("education" in r)


def load(paths):
    """Records from one or more JSON-lines files (comma-separated); per name, the fullest record wins, then the
    later one (reruns are appended after the first pass)."""
    out = {}
    for path in paths.split(","):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            n = r["name"].strip()
            if n not in out or score(r) >= score(out[n]):
                out[n] = r
    return out


def main(census_path, bulletin_path):
    cities = json.loads((ROOT / "web/data/cities.json").read_text(encoding="utf-8"))
    by_name = {c["name"]: c for c in cities}
    census = json.loads((INPUTS / "census.json").read_text(encoding="utf-8"))

    # ---- census
    out, rejected = {}, []
    for name, r in load(census_path).items():
        c = by_name.get(name)
        if not c or c["id"] in census["cities"]:
            continue
        row = {}
        age, edu = r.get("age"), r.get("education")
        if age and 99 <= age[0] + age[1] + age[2] <= 101 and age[3] < age[2]:
            row["age"] = age
        elif age:
            rejected.append((name, "age", age))
        if edu and per_10k_files(r):
            edu = [v * 10 for v in edu]
            r = {**r, "quotes": ["（原文为每万人口指标，已乘以 10 换算为每 10 万人）"] + r.get("quotes", [])}
        if edu and all(0 < v < 100000 for v in edu) and sum(edu) < 100000 and edu[0] < 60000:
            row["education"] = edu
        elif edu:
            rejected.append((name, "education", edu))
        if row:
            page = r.get("age_page") or r.get("education_page") or r.get("page")
            src = {"page": page, "publisher": r.get("publisher"), "mirror": "tjgb.hongheiku.com（红黑统计公报库，转载原文）",
                   "files": r.get("files", []), "quotes": r.get("quotes", [])[:8]}
            row.update(age_source=r.get("age_page") or page, education_source=r.get("education_page") or page, source=src)
            out[c["id"]] = row
    (INPUTS / "census7_cities.json").write_text(json.dumps(
        {"note": "第七次全国人口普查（2020-11-01）各地级单元公报：年龄构成（%）与每 10 万人受教育程度人数。"
                 "列顺序同 census.json。", "cities": dict(sorted(out.items()))}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(f"census: {len(out)} units ({sum('age' in v for v in out.values())} age, "
          f"{sum('education' in v for v in out.values())} education); rejected {rejected}")

    # ---- bulletins: population series and income
    series, income, notes = {}, {}, []
    for name, r in load(bulletin_path).items():
        c = by_name.get(name)
        if not c:
            continue
        years = {int(y): v for y, v in r.get("years", {}).items()}
        pop24 = c["population"] / 1e4 if c.get("population") else None
        b24 = years.get(2024, {}).get("pop")
        if pop24 and b24 and abs(b24 / pop24 - 1) > 0.015:
            notes.append(f"{name}: bulletin 2024 population {b24} vs map {pop24:.2f} 万 — series left out")
        elif pop24:
            pts = {}
            for y in (2021, 2022, 2023):
                v = years.get(y, {}).get("pop")
                if v and 0.9 < v / pop24 < 1.1:
                    pts[y] = v
                elif v:
                    notes.append(f"{name}: {y} population {v} out of range vs 2024 {pop24:.2f} — left out")
            if pts:
                series[c["id"]] = {str(y): {"v": v, "page": years[y]["page"], "publisher": years[y].get("publisher"),
                                            "files": years[y]["files"], "quote": years[y].get("pop_quote")}
                                   for y, v in sorted(pts.items())}
        inc = years.get(2024, {}).get("income")
        prev = years.get(2023, {}).get("income")
        if inc and 12000 <= inc <= 110000 and (not prev or 0.98 <= inc / prev <= 1.12):
            y = years[2024]
            income[c["id"]] = {"v": inc, "page": y["page"], "publisher": y.get("publisher"), "files": y["files"],
                               "quote": y.get("income_quote")}
        elif inc:
            notes.append(f"{name}: 2024 income {inc} (2023: {prev}) failed the range/growth check — left out")
    (INPUTS / "city_bulletins.json").write_text(json.dumps(
        {"note": "各地级单元国民经济和社会发展统计公报：年末常住人口（万人，2021–2023）与 2024 年全体居民人均可支配收入"
                 "（元）。经 tjgb.hongheiku.com 转载的原文，publisher 为原发布机构。",
         "population": dict(sorted(series.items())), "income_pc_2024": dict(sorted(income.items()))},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"population series: {len(series)} units; income 2024: {len(income)} units")
    for n in notes:
        print("  -", n)


if __name__ == "__main__":
    main(*sys.argv[1:3])
