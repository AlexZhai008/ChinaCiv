"""Add this package's sources to web/data/sources.json (the Almanac's bibliography), as upstream's catalog does.

scripts/china_data.py writes sources.json for the map and statistics; this replaces or appends the entries for
the sources here, with the files each one's latest process() used, their URLs, retrieval times and SHA-256.
Run pipeline_cn after scripts/china_data.py.
"""

from pipeline.core.fetch import read_manifest
from pipeline.core.store import load_interim_payload

from ..sources import SOURCES
from ._china import read_web, write_web

REQUIRES: list[str] = []
PRODUCES = ["sources.json"]
RUN_LAST = True


def build() -> None:
    mine = {}
    for s in SOURCES:
        try:
            payload = load_interim_payload(s.id)
        except FileNotFoundError:
            continue
        manifest = read_manifest(s.id)
        used = payload.get("files")
        names = sorted(manifest) if used is None else [f for f in sorted(used) if f in manifest]
        files = [{"file": n, "url": m["url"], "retrieved": m["retrieved"], "sha256": m["sha256"], "bytes": m["bytes"]}
                 for n in names for m in [manifest[n]]]
        mine[s.id] = {**s.info.to_dict(), "vintage": payload.get("vintage"), "files": files}
    out = [e for e in read_web("sources.json") if e["id"] not in mine] + list(mine.values())
    write_web("sources.json", out)
    print(f"    {len(mine)} China layer sources in the catalog ({len(out)} in all)")
