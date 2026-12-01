"""Find each city's 2020 (seventh) census bulletin on tjgb.hongheiku.com and extract age shares and education per 100k.

usage: python -m scripts.collect.census7 out.jsonl 大连市 鞍山市 ...   (appends one JSON line per name)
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

OUT = Path(__file__).resolve().parents[2] / "data" / "raw" / "cn_bulletins" / "census7"  # git-ignored
OUT.mkdir(parents=True, exist_ok=True)
D = r"[-－—–~～至]"


def get(url):
    """Fetch with retries: the mirror answers an overloaded request with an empty body."""
    for wait in (0, 5, 20, 60):
        time.sleep(wait)
        body = subprocess.run(["curl", "-s", "-L", "-m", "90", url], capture_output=True).stdout
        if len(body) > 500:
            return body
    return body


def text_of(raw, url):
    if raw[:5] == b"%PDF-":
        import pymupdf
        doc = pymupdf.open(stream=raw, filetype="pdf")
        return "".join(p.get_text() for p in doc)
    return BeautifulSoup(raw, "lxml").get_text(" ")


def pct(t, pat):
    m = re.search(pat, t)
    return (float(m.group(1)), m.group(0)) if m else (None, None)


PER_10K = re.compile(r"每(?:1|一)?万人(?:口)?中[^。;]{0,10}(?:拥有|具有)大学")


def per_10k(t):
    """True when the education comparison sentence counts per 10,000 residents."""
    return bool(PER_10K.search(re.sub(r"\s+", "", t)))


def parse(t):
    t = re.sub(r"\s+", "", t).replace("％", "%").replace("，", ",").replace("；", ";")
    res, quotes = {}, []
    age = []
    for pat in (rf"0{D}14岁[^%;。]{{0,40}}?占[^\d]{{0,8}}([\d.]+)%",
                rf"15{D}59岁[^%;。]{{0,40}}?占[^\d]{{0,8}}([\d.]+)%",
                r"60岁及以上[^%;。]{0,40}?占[^\d]{0,8}([\d.]+)%",
                r"65岁及以上[^%;。]{0,40}?占[^\d]{0,8}([\d.]+)%"):
        v, q = pct(t, pat)
        age.append(v)
        if q:
            quotes.append(q)
    if all(v is not None for v in age):
        res["age"] = age
    edu = []
    for lvl in ("大学", "高中", "初中", "小学"):
        m = re.search(rf"(?:拥有|具有){lvl}[^由。;]{{0,24}}由\d+人?(?:上升|下降|增加|减少|提高)(?:为|到|至)(\d+)人", t)
        if not m:
            m = re.search(rf"每(?:10|十)万人(?:口)?中[^。]{{0,40}}?(?:拥有|具有){lvl}[^。;,]{{0,24}}?(?:为|有)(\d+)人", t)
        edu.append(int(m.group(1)) if m else None)
        if m:
            quotes.append(m.group(0))
    if all(v is not None for v in edu):
        # Some bulletins count per 10,000 residents (每万人 / 每1万人) instead of per 100,000.
        if per_10k(t):
            edu = [v * 10 for v in edu]
        res["education"] = edu
    return res, quotes


def find_all(tag):
    raw = get("https://tjgb.hongheiku.com/tag/" + urllib.parse.quote(tag))
    s = BeautifulSoup(raw, "lxml")
    out = {}
    for a in s.find_all("a"):
        t = a.get_text(strip=True)
        if ("七人普" in t or "第七次全国人口普查" in t) and tag[:2] in t and a.get("href", "").endswith(".html"):
            out.setdefault(a["href"], t)
    return list(out.items())


def find(tag):
    links = find_all(tag)
    return links[0] if links else (None, None)


def run(out_path, names):
    with open(out_path, "a", encoding="utf-8") as f:
        for name in names:
            rec = {"name": name}
            try:
                links = find_all(name)
                url, title = links[0] if links else (None, None)
                rec.update(page=url, title=title)
                for url, title in links:
                    if "age" in rec and "education" in rec:
                        break
                    raw = get(url)
                    page = raw.decode("utf-8", "ignore")
                    src = re.search(r"来源：\s*([^<\s]{2,30})", re.sub(r"<[^>]+>", " ", page))
                    rec["publisher"] = src.group(1) if src else None
                    texts = [(url, raw)]
                    for pdf in dict.fromkeys(re.findall(r"file=(/wp-content/uploads/[^&\"']+\.pdf)", page)):
                        purl = "https://tjgb.hongheiku.com" + urllib.parse.unquote(pdf)
                        texts.append((purl, get(purl)))
                    res, quotes, files = {}, [], []
                    for u, r in texts:
                        files.append({"url": u, "sha256": hashlib.sha256(r).hexdigest(), "bytes": len(r)})
                        (OUT / (hashlib.sha1(u.encode()).hexdigest()[:12] + (".pdf" if r[:5] == b"%PDF-" else ".html"))).write_bytes(r)
                        try:
                            got, q = parse(text_of(r, u))
                        except Exception as e:  # noqa: BLE001
                            got, q = {}, [f"parse error {e}"]
                        for k, v in got.items():
                            res.setdefault(k, v)
                        quotes += q
                    rec.setdefault("files", []).extend(files)
                    rec.setdefault("quotes", []).extend(quotes[:8])
                    rec.setdefault("pages", []).append(url)
                    for k, v in res.items():
                        if k not in rec:
                            rec[k], rec[k + "_page"] = v, url
                    rec["images"] = rec.get("images", 0) + len(re.findall(r"<img[^>]+wp-content/uploads/20(?:2[1-9])", page))
                    time.sleep(0.5)
            except Exception as e:  # noqa: BLE001
                rec["error"] = str(e)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(name, "age" in rec, "education" in rec, rec.get("page"))
            time.sleep(1)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2:])
