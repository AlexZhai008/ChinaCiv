"""Check 2020 census figures that a Codex search returned (JSON arrays in the given files) against the cited pages.

For each unit and each figure set (age, education), download the cited URL, extract its text (HTML or PDF) and keep
the set only if every number appears in that text. Kept values go to scripts/inputs/census7_cities_checked.json with
the URL, the SHA-256 of the file read and the quote; everything rejected is listed with the reason.

usage: python -m scripts.collect.check_codex_census answer1.md [answer2.md ...]
"""
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cn_bulletins" / "codex_checked"
RAW.mkdir(parents=True, exist_ok=True)
_cache = {}


def fetch(url):
    if url not in _cache:
        body = b""
        for wait in (0, 5, 20):
            time.sleep(wait)
            body = subprocess.run(["curl", "-s", "-L", "-m", "90", url], capture_output=True).stdout
            if len(body) > 500:
                break
        _cache[url] = body
        (RAW / (hashlib.sha1(url.encode()).hexdigest()[:12] + (".pdf" if body[:5] == b"%PDF-" else ".html"))).write_bytes(body)
    return _cache[url]


def text_of(body):
    if body[:5] == b"%PDF-":
        import pymupdf
        return "".join(p.get_text() for p in pymupdf.open(stream=body, filetype="pdf"))
    from bs4 import BeautifulSoup
    for enc in ("utf-8", "gb18030"):
        try:
            return BeautifulSoup(body.decode(enc), "lxml").get_text(" ")
        except UnicodeDecodeError:
            continue
    return BeautifulSoup(body, "lxml").get_text(" ")


def answers(path):
    s = Path(path).read_text(encoding="utf-8")
    m = re.search(r"\[\s*\{.*\}\s*\]", s, re.S)
    return json.loads(m.group(0)) if m else []


def main(paths):
    cities = {c["name"]: c["id"] for c in json.loads((ROOT / "web/data/cities.json").read_text(encoding="utf-8"))}
    kept, rejected = {}, []
    # Tables published only as images: a value counts as found when a recorded by-eye check covers that page, figure
    # set and unit (scripts/inputs/census7_image_checks.json).
    image_checks = json.loads((ROOT / "scripts/inputs/census7_image_checks.json").read_text(encoding="utf-8"))["checks"]
    by_image = {(c["page"], c["kind"], u): c for c in image_checks for u in c["units"]}
    for path in paths:
        for a in answers(path):
            code = cities.get(a.get("name"))
            if not code:
                rejected.append((a.get("name"), "not a map unit"))
                continue
            for kind, fmt in (("age", lambda v: f"{v:g}"), ("education", lambda v: str(int(v)))):
                vals, url = a.get(kind), a.get(f"{kind}_url")
                if not vals or not url:
                    continue
                if len(vals) != 4 or any(v is None for v in vals):
                    rejected.append((a["name"], kind, "incomplete"))
                    continue
                body = fetch(url)
                if len(body) < 500:
                    rejected.append((a["name"], kind, f"page not readable: {url}"))
                    continue
                text = re.sub(r"\s+", "", text_of(body)).replace(",", "")
                missing = [v for v in vals if fmt(v) not in text and f"{v:.2f}" not in text]
                image = by_image.get((url, kind, a["name"]))
                if missing and not image:
                    rejected.append((a["name"], kind, f"not on the cited page: {missing} ({url})"))
                    continue
                if kind == "age" and not (99 <= sum(vals[:3]) <= 101 and vals[3] < vals[2]):
                    rejected.append((a["name"], kind, f"shares do not add up: {vals}"))
                    continue
                row = kept.setdefault(code, {"source": {"files": [], "quotes": [], "publisher": a.get("publisher"),
                                                        "found_by": "Codex 检索；数值已逐项在所引网页原文中核对"}})
                row[kind] = vals
                row[f"{kind}_source"] = url
                row["source"]["files"].append({"url": url, "sha256": hashlib.sha256(body).hexdigest()})
                if missing:  # numbers are in a table image, checked by eye
                    row["source"]["files"].append({"url": image["image"], "sha256": image["image_sha256"]})
                    row["source"]["image_check"] = image["checked"]
                    if image.get("unit_note", {}).get(a["name"]):
                        row["source"]["note"] = image["unit_note"][a["name"]]
                row["source"]["quotes"].append(a.get(f"{kind}_quote"))
    out = ROOT / "scripts" / "inputs" / "census7_cities_checked.json"
    out.write_text(json.dumps({"note": "第七次全国人口普查各地级单元年龄构成（%）与每 10 万人受教育程度人数：Codex 检索所得，"
                                       "每个数值均已在所引官方网页或文件原文中找到。", "cities": dict(sorted(kept.items()))},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"kept {len(kept)} units ({sum('age' in v for v in kept.values())} age, "
          f"{sum('education' in v for v in kept.values())} education); rejected {len(rejected)}")
    for r in rejected:
        print("  -", r)


if __name__ == "__main__":
    main(sys.argv[1:])
