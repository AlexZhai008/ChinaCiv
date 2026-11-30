"""Download and mosaic nearest-neighbor overview samples from ESA WorldCover 2021."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
if (ROOT / "_python").exists():
    sys.path.insert(0, str(ROOT / "_python"))

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling

URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"
PREFIX = "v200/2021/map/"
BOUNDS = 69, 9, 141, 57
SAMPLES_PER_TILE = 60
CATEGORIES = {0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100}
PATTERN = re.compile(r"ESA_WorldCover_10m_2021_v200_N(\d{2})E(\d{3})_Map.tif$")


def discover():
    more = True
    params = {"list-type": 2, "prefix": PREFIX + "ESA_WorldCover_10m_2021_v200_N"}
    entries = []
    west, south, east, north = BOUNDS
    while more:
        with urlopen(f"{URL}/?{urlencode(params)}", timeout=25) as result:
            xml = ET.fromstring(result.read())
        for item in xml.findall("{*}Contents"):
            key = item.findtext("{*}Key")
            match = PATTERN.search(key)
            if not match:
                continue
            lat, lon = map(int, match.groups())
            if west <= lon < east and south <= lat < north:
                entries.append((lat, lon, key, item.findtext("{*}ETag").strip('"')))
        token = xml.findtext("{*}NextContinuationToken")
        more = bool(token)
        params["continuation-token"] = token
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--output", type=Path, default=ROOT / "worldcover")
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    cache = root / "tiles"
    cache.mkdir(exist_ok=True)
    print("Discovering ESA WorldCover 2021 tiles", flush=True)
    entries = discover()
    print(f"Found {len(entries)} tiles", flush=True)
    west, south, east, north = BOUNDS
    samples = SAMPLES_PER_TILE
    resolution = 3 / samples
    mosaic = np.zeros((round((north-south)/resolution), round((east-west)/resolution)), dtype="uint8")
    manifest = []

    def read(entry):
        lat, lon, key, etag = entry
        url = f"{URL}/{key}"
        file = cache / f"N{lat:02}E{lon:03}-{etag}.png"
        if file.exists():
            array = np.asarray(Image.open(file))
        else:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=20, GDAL_HTTP_MAX_RETRY=2):
                with rasterio.open(url) as dataset:
                    assert tuple(dataset.bounds) == (lon, lat, lon+3, lat+3)
                    array = dataset.read(1, out_shape=(samples, samples), resampling=Resampling.nearest)
            Image.fromarray(array).save(file)
        assert array.shape == (samples, samples) and set(np.unique(array)) <= CATEGORIES
        return lat, lon, array, {"url": url, "etag": etag, "sample_sha256": hashlib.sha256(file.read_bytes()).hexdigest()}

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for i, (lat, lon, array, metadata) in enumerate(executor.map(read, entries), 1):
            y, x = round((north-lat-3)/resolution), round((lon-west)/resolution)
            mosaic[y:y+samples, x:x+samples] = array
            manifest.append(metadata)
            if i % 20 == 0 or i == len(entries):
                print(f"{i}/{len(entries)}", flush=True)
    destination = root / "landcover.png"
    Image.fromarray(mosaic).save(destination, optimize=True)
    (root / "landcover.json").write_text(json.dumps({
        "bounds": BOUNDS, "resolution_degrees": resolution,
        "width": mosaic.shape[1], "height": mosaic.shape[0], "north_up": True, "crs": "EPSG:4326",
        "year": 2021, "license": "CC BY 4.0", "homepage": "https://doi.org/10.5281/zenodo.7254221",
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "retrieved": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "attribution": "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium",
        "method": "Nearest overview samples at 0.05 degrees; suitable for stylized national visualization, not official statistics.",
        "files": manifest
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(destination, flush=True)

if __name__ == "__main__":
    main()
