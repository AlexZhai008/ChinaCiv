"""China layers, built the USACIV way:  python -m pipeline_cn <command> [names...]

  fetch   [source ...]   download raw files into data/raw/<source>/ (cached, with manifest.json)
  process [source ...]   raw → data/interim/<source>.json
  build   [builder ...]  interim + the China map (web/data/world.json, cities.json) → web/data/*.json
  all                    fetch + process + build
  list                   show sources and builders

This package holds the China sources and builders for the layers the original pipeline/ makes for
the US (resources.json, trade.json, disasters.json). It reuses pipeline/core (cached downloads with
SHA-256 provenance, interim files, atomic writes) and pipeline/__main__'s build planner, so a source
here works exactly like an upstream one. The US sources and builders in pipeline/ are kept for reference.

--offline: use cached downloads only (see pipeline/__main__.py).
"""

from __future__ import annotations

import argparse
import sys
import time

from pipeline.__main__ import cmd_build
from pipeline.core import fetch
from pipeline.core.store import save_interim

from .build import BUILDERS
from .sources import BY_ID, SOURCES


def _pick(names, registry, kind):
    unknown = [n for n in names if n not in registry]
    if unknown:
        sys.exit(f"unknown {kind}: {', '.join(unknown)}  (try: list)")
    return names or list(registry)


def cmd_fetch(names, force=False):
    missing = []
    for sid in _pick(names, BY_ID, "source"):
        print(f"[fetch] {sid}")
        try:
            BY_ID[sid].fetch(force=force)
        except (fetch.OfflineError, FileNotFoundError) as exc:
            print(f"    ! {exc}")
            missing.append(sid)
    if missing:
        sys.exit(f"raw files missing for {', '.join(missing)}")


def cmd_process(names):
    for sid in _pick(names, BY_ID, "source"):
        t = time.time()
        print(f"[process] {sid}")
        data = BY_ID[sid].process()
        save_interim(sid, data, vintage=data.pop("vintage", None))
        print(f"    done in {time.time() - t:.1f}s")


def cmd_list():
    print("sources:")
    for s in SOURCES:
        print(f"  {s.id:22} {s.info.title}")
    print("builders (in order):")
    for name, mod in BUILDERS.items():
        print(f"  {name:22} needs {', '.join(mod.REQUIRES) or '-'}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="pipeline_cn", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=["fetch", "process", "build", "all", "list"])
    p.add_argument("names", nargs="*")
    p.add_argument("--force", action="store_true")
    p.add_argument("--offline", action="store_true")
    a = p.parse_args(argv)
    fetch.OFFLINE = a.offline
    if a.command in ("fetch", "all"):
        cmd_fetch(a.names if a.command == "fetch" else [], a.force)
    if a.command in ("process", "all"):
        cmd_process(a.names if a.command == "process" else [])
    if a.command in ("build", "all"):
        cmd_build(a.names if a.command == "build" else [], force=a.force, builders=BUILDERS)
    if a.command == "list":
        cmd_list()


if __name__ == "__main__":
    main()
