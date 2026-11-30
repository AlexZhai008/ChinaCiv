"""A source that is a fixed list of published files (a dataset deposit): fetch downloads each one."""

from __future__ import annotations

from pipeline.core.source import Source


class FileSource(Source):
    FILES: list[tuple[str, str]] = []  # (url, path under data/raw/<id>/)

    def fetch(self, force: bool = False) -> None:
        for url, rel in self.FILES:
            self.download(url, rel, force=force, expect_binary=not rel.endswith((".html", ".csv", ".md")))

    def path(self, rel: str):
        return self.raw_dir / rel


def read_vector(path: str, layer: str | None = None, *, geometry: bool = False):
    """Rows (dicts) of a shapefile/geodatabase layer via pyogrio (GDAL), with 'geometry' as WKB when asked."""
    import pyogrio

    meta, _, geoms, fields = pyogrio.raw.read(path, layer=layer, read_geometry=geometry)
    names = list(meta["fields"])
    rows = [dict(zip(names, vals)) for vals in zip(*fields)]
    if geometry:
        for row, g in zip(rows, geoms):
            row["geometry"] = g
    return rows
