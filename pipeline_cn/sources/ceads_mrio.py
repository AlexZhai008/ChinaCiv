"""CEADs China provincial multi-regional input-output table, 2020 (Figshare, CC BY 4.0)."""

from __future__ import annotations

from pipeline.core.source import SourceInfo

from ._files import FileSource

XLSX = "MRIO 2020.xlsx"
N, S = 31, 42  # provinces, sectors
ALIAS = {"内蒙": "内蒙古"}  # the table spells it both ways


class CeadsMrio(FileSource):
    info = SourceInfo(
        id="cn_mrio_2020",
        title="China's Provincial Multi-Regional Input-Output Database for 2018 and 2020",
        publisher="CEADs (Carbon Emission Accounts and Datasets); Jie Li et al., Scientific Data 2025",
        homepage="https://figshare.com/articles/dataset/_/29927291",
        license="CC BY 4.0",
        description="Estimated transactions in yuan between 31 provinces × 42 sectors, with each province's final "
                    "demand, exports and imports; the 2020 table.",
        used_for=["trade.json"],
    )
    FILES = [("https://ndownloader.figshare.com/files/57245024", XLSX)]

    def process(self) -> dict:
        """Province × province flows (万元 → yuan) by supplying sector, intermediate plus final use.

        The table's rows are 31 supplying provinces × 42 sectors; its first 31 × 42 columns are the
        buyers' intermediate use and, after the total, each province's five final-demand columns."""
        import openpyxl

        ws = openpyxl.load_workbook(self.path(XLSX), read_only=True)["Table_2020"]
        rows = ws.iter_rows(min_row=1, max_row=4 + N * S, values_only=True)
        header = [next(rows) for _ in range(4)]
        provinces, current = [], None
        for v in header[1][3:]:  # province names, written once over each block of columns
            current = ALIAS.get(v.strip(), v.strip()) if isinstance(v, str) and v.strip() else current
            provinces.append(current)
        codes = [str(v) if v is not None else "" for v in header[3][3:]]
        names, buyer = [], []
        for j, (prov, code) in enumerate(zip(provinces, codes)):
            if prov and (code.isdigit() or code.startswith("FU")):
                buyer.append((j + 3, prov, "final" if code.startswith("FU") else "intermediate"))
        ex_col = 3 + codes.index("EX")
        order = list(dict.fromkeys(p for _, p, _ in buyer))
        assert len(order) == N, order
        flows = {}  # (sector, from, to) → yuan
        sector_names, exports = {}, {}
        for i, row in enumerate(rows):
            if i >= N * S:
                break
            origin = order[i // S]
            sector = f"{i % S + 1:02d}"
            sector_names[sector] = row[1]
            acc = {}
            for col, dest, _ in buyer:
                v = row[col]
                if isinstance(v, (int, float)) and v > 0:
                    acc[dest] = acc.get(dest, 0.0) + v
            ex = row[ex_col]
            if isinstance(ex, (int, float)) and ex > 0:
                exports[f"{sector}|{origin}"] = round(ex * 1e4)
            for dest, v in acc.items():
                flows[f"{sector}|{origin}|{dest}"] = round(v * 1e4)
        return {"provinces": order, "sectors": sector_names, "unit": "yuan", "flows": flows, "exports": exports,
                "vintage": "CEADs MRIO 2020", "_files": [XLSX]}
