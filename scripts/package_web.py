"""Prepare the static website, including upstream and data attribution."""
from pathlib import Path
from shutil import copy2, copytree


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DIST = ROOT / "dist"


def main():
    DIST.mkdir(exist_ok=True)
    for directory in ("css", "data", "js"):
        copytree(WEB / directory, DIST / directory, dirs_exist_ok=True)
    copy2(WEB / "index.html", DIST)
    for name in ("LICENSE", "README.zh-CN.md"):
        copy2(ROOT / name, DIST)


if __name__ == "__main__":
    main()
