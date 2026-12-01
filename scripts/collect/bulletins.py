"""For each city, read its 2021-2024 statistical bulletins on tjgb.hongheiku.com and extract year-end resident
population (万人) and per-capita disposable income of all residents (元).

usage: python -m scripts.collect.bulletins out.jsonl 大连市 鞍山市 ...
"""
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from bs4 import BeautifulSoup

OUT = Path(__file__).resolve().parents[2] / "data" / "raw" / "cn_bulletins" / "bulletins"  # git-ignored
OUT.mkdir(parents=True, exist_ok=True)
YEARS = (2021, 2022, 2023, 2024)


def get(url):
    """Fetch with retries: the mirror answers an overloaded request with an empty body."""
    for wait in (0, 5, 20, 60):
        time.sleep(wait)
        body = subprocess.run(["curl", "-s", "-L", "-m", "90", url], capture_output=True).stdout
        if len(body) > 500:
            return body
    return body


def text_of(raw):
    if raw[:5] == b"%PDF-":
        import pymupdf
        return "".join(p.get_text() for p in pymupdf.open(stream=raw, filetype="pdf"))
    return BeautifulSoup(raw, "lxml").get_text(" ")


POP = [r"年末[^。;，,]{0,10}?常住(?:总)?人口[^\d。;]{0,8}?([\d.]+)万人",
       r"(?<![城乡镇村])常住(?:总)?人口[^\d。;]{0,8}?([\d.]+)万人"]
INC = [r"全(?:市|州|盟|区|地区|县)?(?:体|全体)?(?:常住)?居民人均可支配收入[^\d。;]{0,10}?([\d.]+)元",
       r"(?<![城镇乡村农住])居民人均可支配收入[^\d。;]{0,10}?([\d.]+)元"]


def first(t, pats):
    for p in pats:
        m = re.search(p, t)
        if m:
            try:
                return float(m.group(1)), t[max(0, m.start() - 10):m.end()]
            except ValueError:
                pass
    return None, None


def run(out_path, names):
    with open(out_path, "a", encoding="utf-8") as f:
        for name in names:
            rec = {"name": name, "years": {}}
            try:
                s = BeautifulSoup(get("https://tjgb.hongheiku.com/tag/" + urllib.parse.quote(name)), "lxml")
                links = {}
                for a in s.find_all("a"):
                    t = a.get_text(strip=True)
                    h = a.get("href", "")
                    if not h.endswith(".html") or "统计公报" not in t or "普查" in t or name[:2] not in t:
                        continue
                    for y in YEARS:
                        if f"{y}年" in t or t.startswith(str(y)) or t.endswith(str(y)):
                            if not re.search(r"20\d\d", t.replace(str(y), "")):
                                links.setdefault(y, (h, t))
                for y, (url, title) in sorted(links.items()):
                    raw = get(url)
                    page = raw.decode("utf-8", "ignore")
                    pdfs = ["https://tjgb.hongheiku.com" + urllib.parse.unquote(pdf) for pdf in
                            dict.fromkeys(re.findall(r"file=(/wp-content/uploads/[^&\"']+\.pdf)", page))]
                    src = re.search(r"来源：\s*([^<\s]{2,30})", re.sub(r"<[^>]+>", " ", page))
                    yr = {"page": url, "title": title, "publisher": src.group(1) if src else None, "files": []}
                    queue = [(url, raw)] + [(u, None) for u in pdfs]
                    for u, r in queue:
                        if "pop" in yr and "income" in yr:
                            break  # PDFs are fetched only when the page text lacks a figure
                        r = r if r is not None else get(u)
                        (OUT / (hashlib.sha1(u.encode()).hexdigest()[:12] + (".pdf" if r[:5] == b"%PDF-" else ".html"))).write_bytes(r)
                        yr["files"].append({"url": u, "sha256": hashlib.sha256(r).hexdigest()})
                        try:
                            t = re.sub(r"\s+", "", text_of(r)).replace("，", ",")
                        except Exception:  # noqa: BLE001
                            continue
                        for key, pats in (("pop", POP), ("income", INC)):
                            if key not in yr:
                                v, q = first(t, pats)
                                if v is not None:
                                    yr[key], yr[key + "_quote"] = v, q
                    rec["years"][y] = yr
                    time.sleep(0.7)
            except Exception as e:  # noqa: BLE001
                rec["error"] = str(e)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(name, {y: (v.get("pop"), v.get("income")) for y, v in rec["years"].items()})
            time.sleep(0.7)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2:])
