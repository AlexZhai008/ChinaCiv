"""2024 resident population, GDP and sector value added for prefecture-level units the iamchina snapshot lacks.

Two kinds of input, all official publications:

* Machine-readable provincial yearbook tables (2025 editions, 2024 data), downloaded and parsed here: Henan,
  Yunnan, Guizhou, Inner Mongolia, Jiangsu (sectors), Heilongjiang (sectors), Anhui (sectors).
* Values read from table images, scanned PDFs and bulletin text, kept in scripts/inputs/city_stats_transcribed.json
  with each publication's URL, SHA-256 of the file read and the sentence or table row quoted.

process() also writes scripts/inputs/city_stats_2024.json, which scripts/china_data.py reads (--city-stats) to fill
only the values the snapshot lacks for 2024. Units: pop in 万人, money in 亿元, as the snapshot stores them.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from pipeline.core.paths import ROOT
from pipeline.core.source import SourceInfo

from ._files import FileSource

INPUTS = ROOT / "scripts" / "inputs"
TRANSCRIBED = INPUTS / "city_stats_transcribed.json"
OUTPUT = INPUTS / "city_stats_2024.json"
KEYS = ("pop", "gdp", "gdp_1st", "gdp_2nd", "gdp_3rd")

HN = "https://oss.henan.gov.cn/sbgt-wztipt/attachment/hntjj/hntj/lib/tjnj/2025/zk/html/"
GZ = "https://hgk.guizhou.gov.cn/publish/tj/2025/zk/html/"
NMG = "https://tj.nmg.gov.cn/files_pub/content/PAGEPACK/a73e78d1e1d149ffbcb24a69bd36e4d1/zk/html/"
AH = "https://tjj.ah.gov.cn/oldfiles/tjj/tjjweb/tjnj/2025/statics/"
TABLES = {
    "henan_gdp.xls": (HN + "0210.xls", "河南统计年鉴2025 表2-10 各市生产总值(2024年)", "河南省统计局"),
    "henan_pop.xls": (HN + "0303.xls", "河南统计年鉴2025 表3-3 各市常住人口数", "河南省统计局"),
    "yunnan_2025.zip": ("https://stats.yn.gov.cn/zwgk/zfxxgk/fdzdgknr/tjsj/tjnj/202605/P020260723540390408353.zip",
                        "2025云南统计年鉴 表2-6 各州市生产总值（2024年）、表15-2 各州市人口数及构成（2024年）", "云南省统计局"),
    **{f"guizhou_25-01-{i}.xls": (GZ + f"25-01-{i}.xls", "贵州统计年鉴2025 表25-1 各市(州)地区生产总值及增速", "贵州省统计局")
       for i in range(1, 10)},
    "guizhou_25-02.xls": (GZ + "25-02.xls", "贵州统计年鉴2025 表25-2 各市(州)年末常住人口", "贵州省统计局"),
    "nmg_19-02.xls": (NMG + "19-02.xls", "内蒙古统计年鉴2025 表19-2 各盟市年末常住人口(2024年)", "内蒙古自治区统计局"),
    "nmg_19-03.xls": (NMG + "19-03.xls", "内蒙古统计年鉴2025 表19-3 各盟市生产总值(2024年)", "内蒙古自治区统计局"),
    "jiangsu_0209.htm": ("https://tj.jiangsu.gov.cn/2025/nj02/nj0209.htm", "江苏统计年鉴2025 表2-9 分市地区生产总值", "江苏省统计局"),
    "hlj_0309.xls": ("https://tjj.hlj.gov.cn/tjjnianjian/2025/zk/html/03-09.xls",
                     "黑龙江统计年鉴2025 表3-9 分地区三次产业增加值(2024年)", "黑龙江省统计局"),
    **{f"anhui_{n}.html": (AH + f"{n}.html", f"安徽统计年鉴2025 表{n.replace('-', '—')}", "安徽省统计局")
       for n in ("2-9", "2-11", "2-13", "2-15")},
}
ALIAS = {"济源示范区": "济源市"}  # the yearbook's name for the unit the map calls 济源市
GUIZHOU = ["贵阳市", "六盘水市", "遵义市", "安顺市", "毕节市", "铜仁市", "黔西南布依族苗族自治州", "黔东南苗族侗族自治州",
           "黔南布依族苗族自治州"]


def _name(s) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


class CityStats(FileSource):
    info = SourceInfo(
        id="cn_city_stats_2024",
        title="各省统计年鉴2025分市表与地级单元2024年统计公报（补缺）",
        publisher="各省（自治区）统计局；各地级市（州、盟、地区）统计局",
        homepage="https://www.stats.gov.cn/",
        license="政府网站公开数据，引用请注明来源",
        description="为 iamchina 快照中缺少 2024 年数据的地级单元补充年末常住人口、地区生产总值和三次产业增加值："
                    "河南、云南、贵州、内蒙古的年鉴分市表，江苏、黑龙江、安徽的分市三次产业表（机器解析），以及宁夏、浙江、"
                    "辽宁、甘肃、西藏、青海、新疆、海南从表格图片、扫描件和统计公报逐项转录的数值（含原文和文件 SHA-256）。",
        used_for=["地级市常住人口、GDP 与三次产业（补缺）"],
    )
    FILES = [(url, rel) for rel, (url, _, _) in TABLES.items()]

    def fetch(self, force: bool = False) -> None:
        for url, rel in self.FILES:
            self.download(url, rel, force=force)

    # ---------------------------------------------------------------- parsers
    def _xls(self, rel):
        import pandas as pd

        return pd.read_excel(self.path(rel), header=None)

    def _rows(self, df, name_col=0):
        for _, r in df.iterrows():
            n = _name(r[name_col])
            if n:
                yield n, list(r)

    def parse(self, match) -> list[dict]:
        import openpyxl
        import pandas as pd

        out = []

        def put(name, table, **vals):
            code = match(name)
            if code:
                out.append({"adcode": code, "source": table, **{k: v for k, v in vals.items() if v is not None}})

        for n, r in self._rows(self._xls("henan_gdp.xls")):
            if _num(r[2]) and n not in ("全省",):
                put(n, "henan_gdp.xls", gdp=_num(r[2]), gdp_1st=_num(r[3]), gdp_2nd=_num(r[4]), gdp_3rd=_num(r[5]))
        pop = self._xls("henan_pop.xls")
        col = next(j for j in pop.columns if _num(pop.iloc[4, j]) == 2024)
        for n, r in self._rows(pop):
            if _num(r[col]) and n != "全省":
                put(n, "henan_pop.xls", pop=_num(r[col]))

        with zipfile.ZipFile(self.path("yunnan_2025.zip")) as z:
            def book(key):
                for i in z.infolist():
                    name = i.filename if i.flag_bits & 0x800 else i.filename.encode("cp437").decode("gbk", "ignore")
                    if key in name:
                        return openpyxl.load_workbook(io.BytesIO(z.read(i)), read_only=True, data_only=True)
            for r in book("二、国民经济核算")["2-6各州市生产总值（2024年）"].iter_rows(values_only=True):
                if _num(r[2]) and _name(r[0]) != "全省":
                    put(_name(r[0]), "yunnan_2025.zip", gdp=_num(r[2]), gdp_1st=_num(r[3]), gdp_2nd=_num(r[4]),
                        gdp_3rd=_num(r[5]))
            for r in book("十五、人口与就业")["15-2各州市人口数及构成（2024年）"].iter_rows(values_only=True):
                if _num(r[2]) and _name(r[0]) != "全省":
                    put(_name(r[0]), "yunnan_2025.zip", pop=_num(r[2]))

        for i, name in enumerate(GUIZHOU, 1):
            df = self._xls(f"guizhou_25-01-{i}.xls")
            row = next(list(r) for _, r in df.iterrows() if _num(r[0]) == 2024)
            put(name, f"guizhou_25-01-{i}.xls", gdp=_num(row[1]), gdp_1st=_num(row[2]), gdp_2nd=_num(row[3]),
                gdp_3rd=_num(row[4]))
        pop = self._xls("guizhou_25-02.xls")
        col = next(j for j in pop.columns if _num(pop.iloc[4, j]) == 2024)
        for n, r in self._rows(pop):
            if _num(r[col]):
                put(n, "guizhou_25-02.xls", pop=_num(r[col]))

        for n, r in self._rows(self._xls("nmg_19-02.xls")):
            if _num(r[2]):
                put(n, "nmg_19-02.xls", pop=_num(r[2]))
        for n, r in self._rows(self._xls("nmg_19-03.xls")):
            if _num(r[2]):
                put(n, "nmg_19-03.xls", gdp=_num(r[2]), gdp_1st=_num(r[3]), gdp_2nd=_num(r[4]), gdp_3rd=_num(r[7]))

        # Jiangsu 2-9: blocks of 13 cities for GDP, primary, secondary, tertiary (2024 is the last column).
        js = pd.read_html(self.path("jiangsu_0209.htm"))[0]
        seen = {}
        for _, r in js.iterrows():
            n = _name(r[0])
            if n.endswith("市") and _num(r[8]) is not None:
                seen.setdefault(n, []).append(_num(r[8]))
        for n, v in seen.items():
            if len(v) >= 4:
                put(n, "jiangsu_0209.htm", gdp_1st=v[1], gdp_2nd=v[2], gdp_3rd=v[3])

        for n, r in self._rows(self._xls("hlj_0309.xls")):
            if _num(r[2]) and _num(r[3]):
                put(n, "hlj_0309.xls", gdp_1st=round(_num(r[3]), 2), gdp_2nd=round(_num(r[4]), 2),
                    gdp_3rd=round(_num(r[5]), 2))

        tabs = {k: pd.read_html(self.path(f"anhui_{k}.html"))[0] for k in ("2-11", "2-13", "2-15")}
        for i in range(len(tabs["2-11"])):
            n = _name(tabs["2-11"].iloc[i, 0])
            v = [_num(tabs[k].iloc[i, 8]) for k in ("2-11", "2-13", "2-15")]
            if n.endswith("市") and all(x is not None for x in v):
                put(n, "anhui_2-11.html", gdp_1st=v[0], gdp_2nd=v[1], gdp_3rd=v[2])
        return out

    def process(self) -> dict:
        from pipeline.core.fetch import read_manifest

        cities = json.loads((ROOT / "web" / "data" / "cities.json").read_bytes())
        by_name = {c["name"]: c["id"] for c in cities}

        def match(name):
            name = ALIAS.get(_name(name), _name(name))
            if name in by_name:
                return by_name[name]
            hits = [cid for full, cid in by_name.items() if full.startswith(name) or full.startswith(name.rstrip("市州盟"))]
            return hits[0] if len(hits) == 1 else None

        manifest = read_manifest(self.id)
        sources = {rel: {"title": t, "publisher": p, "url": u, "sha256": manifest.get(rel, {}).get("sha256")}
                   for rel, (u, t, p) in TABLES.items()}
        values = self.parse(match)
        transcribed = json.loads(TRANSCRIBED.read_bytes())
        sources.update(transcribed["sources"])
        values += transcribed["values"]

        cities_out: dict[str, dict] = {}
        for v in values:
            row = cities_out.setdefault(v["adcode"], {})
            for k in KEYS:
                if v.get(k) is not None:
                    row[k] = {"v": round(v[k], 2), "y": 2024, "s": self.id, "ref": v["source"]}
        doc = {"note": "2024 values for units missing from the iamchina snapshot; 'ref' names the table or bulletin "
                       "in 'sources'. pop: 万人; gdp and sectors: 亿元, current prices.",
               "sources": sources, "cities": dict(sorted(cities_out.items()))}
        OUTPUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"    {len(cities_out)} units, {sum(len(r) for r in cities_out.values())} values → {OUTPUT.name}")
        return {"cities": cities_out, "vintage": "2024 (provincial yearbooks 2025 and 2024 bulletins)",
                "_files": list(TABLES)}
