"""Build the Chinese input for the original USACIV world renderer."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean, pstdev
from urllib.request import Request, urlopen

from pipeline.build.world import (
    COAST, COVER, FOREIGN, LAND, LAKE, OCEAN, PCT, WATER,
    classify_relief, clip_polyline, hex_lattice, is_valley_floor, majority, simplify,
)
from pipeline.core.geo import Albers, geojson_lines, geojson_rings
from pipeline.core.hexgrid import HexGrid


ETOPO = 'https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude%5B(1):5:(61)%5D%5B(60):5:(150)%5D'
WORLDCOVER = (
    'https://mapproxy.terrascope.be/mapproxy/service?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap'
    '&LAYERS=esa-worldcover-map-10m-2021-v2_map&STYLES=&SRS=EPSG%3A4326&BBOX=60,1,150,61'
    '&WIDTH=1800&HEIGHT=1200&FORMAT=image%2Fpng&TRANSPARENT=TRUE'
)
MARGIN = 175.0
RADIUS = 25.0
RELIEF_LABELS = ['平原', '丘陵', '山地', '高山', '高原']
# Rules as applied (pipeline.build.world.classify_relief, then the plateau split below); spread = population std of
# the hex's elevation samples.
RELIEF_RULES = ['起伏小：六边形内高程标准差小于 85 米。', '标准差 85–260 米。',
                '标准差不小于 260 米，或平均海拔 2,300–2,700 米。', '平均海拔不小于 2,700 米且标准差不小于 260 米：高大山地。',
                '平均海拔不小于 2,700 米但标准差小于 260 米：起伏和缓的高原面（与山地、丘陵的起伏门槛一致）。']
PLATEAU = 4
PLATEAU_STD = 260  # the same spread that separates mountains from hills (calibrated in scripts/verify/plateau.py)
WATER_LABELS = ['陆地', '海洋', '沿海', '湖泊']
COVER_LABELS = ['无可用分类', '落叶林', '针叶林', '树木覆盖', '灌木', '草地', '牧场', '耕地', '湿地', '建成区', '裸地', '冰雪']
# ESA WorldCover v200 published colour palette, grouped into USACIV classes for display.
PALETTE = {
    (0, 100, 0): 3, (255, 187, 34): 4, (255, 255, 76): 5,
    (240, 150, 255): 7, (250, 0, 0): 9, (180, 180, 180): 10,
    (240, 240, 240): 11, (0, 100, 200): 0, (0, 150, 160): 8,
    (0, 207, 117): 8, (250, 230, 160): 5,
}
COVER_SHARE_GROUPS = {3: 'forest', 4: 'shrub', 5: 'grass', 7: 'crop', 8: 'wetland', 9: 'developed'}
WORLDCOVER_CODES = {10: 3, 20: 4, 30: 5, 40: 7, 50: 9, 60: 10, 70: 11, 80: 0, 90: 8, 95: 8, 100: 5}


@dataclass
class ChinaProjection:
    """The original spherical Albers projection, parameterised for East Asia."""

    min_x: float
    max_y: float
    margin: float = MARGIN
    lat1: float = 25.0
    lat2: float = 47.0
    lat0: float = 35.0
    lon0: float = 105.0

    def __post_init__(self):
        self.albers = Albers(self.lat1, self.lat2, self.lat0, self.lon0)

    def forward(self, lon, lat):
        x, y = self.albers(lon, lat)
        return x - self.min_x + self.margin, self.max_y - y + self.margin

    def inverse(self, x, y):
        return self.albers.inverse(x + self.min_x - self.margin, self.max_y + self.margin - y)


def load_projection(index_path):
    return ChinaProjection(**read_json(Path(index_path))['projection'])


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.part')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def get_cached(path, url):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(Request(url, headers={'User-Agent': 'ChinaCiv-DataPipeline/1.0'}), timeout=120) as response:
            tmp = path.with_suffix(path.suffix + '.part')
            tmp.write_bytes(response.read())
            tmp.replace(path)
    return {'filename': path.name, 'url': url, 'bytes': path.stat().st_size, 'sha256': digest(path)}


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def open_relief(path):
    import numpy as np

    data = np.loadtxt(path, delimiter=',', skiprows=2)
    lats = np.unique(data[:, 0])
    lons = np.unique(data[:, 1])
    if len(data) != len(lats) * len(lons) or min(len(lats), len(lons)) < 2:
        raise ValueError('ETOPO1 subset is not a regular latitude/longitude grid')
    heights = data[:, 2].reshape(len(lats), len(lons))
    d_lat, d_lon = lats[1] - lats[0], lons[1] - lons[0]

    def elevations(coords):
        for lon, lat in coords:
            row, col = round((lat - lats[0]) / d_lat), round((lon - lons[0]) / d_lon)
            if 0 <= row < len(lats) and 0 <= col < len(lons):
                level = float(heights[row, col])
                if math.isfinite(level) and level != 32767:
                    yield level

    return elevations


def open_cover(path):
    import numpy as np
    from PIL import Image

    with Image.open(path) as source:
        image = np.asarray(source.convert('RGBA'), dtype=np.int32)
    if image.shape != (1200, 1800, 4) or not np.any(image[:, :, 3] > 0):
        raise ValueError('Unexpected or empty ESA WorldCover WMS response')
    rgb_palette = np.asarray(list(PALETTE), dtype=np.int32)
    category = np.asarray(list(PALETTE.values()), dtype=np.int32)

    def covers(coords):
        cols = np.floor((np.asarray([p[0] for p in coords]) - 60) * 20).astype(int)
        rows = np.floor((61 - np.asarray([p[1] for p in coords])) * 20).astype(int)
        valid = (cols >= 0) & (cols < 1800) & (rows >= 0) & (rows < 1200)
        samples = image[rows[valid], cols[valid]]
        opaque = samples[samples[:, 3] >= 240, :3]
        if not len(opaque):
            return []
        distance = ((opaque[:, None, :] - rgb_palette[None, :, :]) ** 2).sum(axis=2)
        near = distance.argmin(axis=1)
        # WMS blends some colours at reduced zoom. Ambiguous pixels stay unclassified.
        return category[near[distance.min(axis=1) <= 42 ** 2]].tolist()

    return covers


def open_classified_cover(path):
    from PIL import Image

    meta = read_json(path.with_suffix('.json'))
    if digest(path) != meta['sha256']:
        raise ValueError('SHA-256 of the WorldCover samples does not match their manifest')
    with Image.open(path) as source:
        image = source.copy()
    west, south, east, north = meta['bounds']
    spacing = meta['resolution_degrees']

    def covers(coords):
        for lon, lat in coords:
            if west <= lon < east and south < lat <= north:
                col, row = int((lon - west) / spacing), int((north - lat) / spacing)
                yield WORLDCOVER_CODES.get(image.getpixel((col, row)), 0)

    return covers, meta


def spatial_index(features, projection):
    import numpy as np
    from shapely import transform
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    def project(coords):
        return np.asarray([projection.forward(lon, lat) for lon, lat in coords])

    geoms = [transform(shape(f['geometry']), project) for f in features]
    return STRtree([g if g.is_valid else g.buffer(0) for g in geoms])


def locate(tree, samples):
    import numpy as np

    result = np.full(len(samples), -1, dtype=np.int32)
    for ix, polygon in tree.query(samples, predicate='covered_by').T:
        if result[ix] < 0 or polygon < result[ix]:
            result[ix] = polygon
    return result.reshape(-1, 7).tolist()


def flat_projected(line, projection):
    return [round(v, 2) for lon, lat in line for v in projection.forward(lon, lat)]


def build(data, cache, output, index, classified_cover=None):
    from shapely import points

    geo = data / 'geo'
    geometry_inputs = []

    def features(name):
        path = geo / f'{name}.geojson'
        geometry_inputs.append({'filename': path.name, 'bytes': path.stat().st_size, 'sha256': digest(path)})
        return read_json(path)['features']

    provinces = sorted(features('provinces'), key=lambda f: f['properties']['adcode'])
    counties = sorted(features('cities'), key=lambda f: f['properties']['adcode'])
    marks = [ring for f in features('nanhai') if f['properties'].get('exact')
             for ring in geojson_rings(f['geometry'])]
    albers = ChinaProjection(0, 0).albers
    province_rings = [ring for f in provinces for ring in geojson_rings(f['geometry'])]
    bounds_x, bounds_y = zip(*(albers(lon, lat) for ring in province_rings + marks for lon, lat in ring))
    projection = ChinaProjection(min(bounds_x), max(bounds_y))
    width = math.ceil(max(bounds_x) - min(bounds_x) + 2 * MARGIN)
    height = math.ceil(max(bounds_y) - min(bounds_y) + 2 * MARGIN)
    grid = HexGrid.covering(width, height, RADIUS)
    centers = [grid.center(*grid.col_row(i)) for i in range(grid.size)]
    offsets = [(0, 0)] + [(RADIUS * 0.6 * math.cos(t), RADIUS * 0.6 * math.sin(t))
                         for t in (math.radians(60 * n - 30) for n in range(6))]
    sample_points = points([(x + dx, y + dy) for x, y in centers for dx, dy in offsets])
    state_at = locate(spatial_index(provinces, projection), sample_points)
    county_samples = locate(spatial_index(counties, projection), sample_points)
    foreign_at = locate(spatial_index(features('neighbors'), projection), sample_points)
    lake_at = locate(spatial_index(features('lakes'), projection), sample_points)

    state_ids = [str(f['properties']['adcode']) for f in provinces]
    county_ids = [str(f['properties']['adcode']) for f in counties]
    county_province = [str(f['properties']['province_adcode']) for f in counties]
    owner, water, county = [], [], []
    for i, probes in enumerate(state_at):
        kinds = [('lake' if lake_at[i][j] >= 0 else state if state >= 0 else
                  FOREIGN if foreign_at[i][j] >= 0 else 'sea') for j, state in enumerate(probes)]
        land = [k for k in kinds if isinstance(k, int)]
        domestic = [k for k in land if k >= 0]
        if len(land) >= 4:
            water.append(LAND)
            owner.append(majority(domestic, kinds[0]) if len(domestic) > len(land) / 2 or
                         (domestic and len(domestic) == len(land) / 2 and kinds[0] != FOREIGN) else FOREIGN)
        else:
            water.append(LAKE if kinds.count('lake') >= 4 else OCEAN)
            owner.append(WATER)
        own = owner[-1]
        candidates = [c for c in county_samples[i] if c >= 0 and own >= 0 and county_province[c] == state_ids[own]]
        county.append(majority(candidates, county_samples[i][0]) if candidates else -1)
        if own < 0:
            county_samples[i] = []
        else:
            county_samples[i] = [c if c >= 0 and lake_at[i][j] < 0 else -1 for j, c in enumerate(county_samples[i])]

    elevation_path = cache / 'etopo1-east-asia.csv'
    cover_path = cache / 'esa-worldcover-2021-east-asia.png'
    sources = [get_cached(elevation_path, ETOPO)]
    if classified_cover:
        cover_data, cover_meta = open_classified_cover(classified_cover)
        sources.append(dict(filename=classified_cover.name, url=cover_meta['homepage'], sha256=cover_meta['sha256'],
                            bytes=classified_cover.stat().st_size, retrieved=cover_meta['retrieved']))
        cover_note = 'ESA WorldCover 2021 分类栅格，以 0.05° 最近邻取样。地类比例为六边形取样估计。'
    else:
        sources.append(get_cached(cover_path, WORLDCOVER))
        cover_data = open_cover(cover_path)
        cover_note = 'ESA WorldCover 2021 WMS 色样仅用于地貌着色，比例为渲染混色权重。'
    elevation_data = open_relief(elevation_path)
    relief_offsets = [(0.0, 0.0), *hex_lattice(RADIUS, 9.0)]
    cover_offsets = hex_lattice(RADIUS, 5.0)
    elev, elev_max, relief, cover = [], [], [], []
    pct = {key: [0] * grid.size for key in PCT}
    for i, (x, y) in enumerate(centers):
        # Raster WGS84 and vector GCJ-02 are sampled at the same approximate coordinate.
        # The sub-kilometre shift is well below the 25 km grid radius and sampling spacing.
        samples = list(elevation_data([projection.inverse(x + dx, y + dy) for dx, dy in relief_offsets]))
        if not water[i]:
            heights = [h for h in samples if h >= -100] or samples or [0.0]
            average = round(fmean(heights))
            spread = pstdev(heights)
            kind = classify_relief(max(average, 0), spread)
            if kind in (1, 2) and is_valley_floor(heights):
                kind -= 1
            if kind == 3 and spread < PLATEAU_STD:
                kind = PLATEAU  # high but gently rolling: the Tibetan and Qinghai plateau surfaces, not peaks
            elev.append(average)
            elev_max.append(max(0, round(max(heights))))
            relief.append(kind)
        else:
            depth = [h for h in samples if h < 0]
            elev.append(round(fmean(depth)) if depth else 0 if water[i] == LAKE else -4000)
            elev_max.append(0)
            relief.append(0)
            if water[i] == OCEAN and (elev[-1] > -200 or any(water[j] == LAND for j in grid.neighbours(i))):
                water[i] = COAST

        kinds = Counter(cover_data([projection.inverse(x + dx, y + dy) for dx, dy in cover_offsets])) if owner[i] >= 0 else Counter()
        kinds.pop(0, None)
        count = kinds.total()
        cover.append(9 if count and kinds[9] / count >= 0.30 else kinds.most_common(1)[0][0] if count else 0)
        for cls, group in COVER_SHARE_GROUPS.items():
            if count:
                pct[group][i] = round(kinds[cls] / count * 100)

    rivers = []
    for feature in features('rivers'):
        properties = feature['properties']
        for path in geojson_lines(feature['geometry']):
            line = [projection.forward(*pt) for pt in path]
            for piece in clip_polyline(line, width, height):
                pts = [round(v, 1) for p in simplify(piece, 3) for v in p]
                if len(pts) >= 4 and pts[:2] != pts[-2:]:
                    rivers.append({'name': properties.get('name') or '', 'rank': properties.get('rank', 5), 'pts': pts})

    tables = {
        'water': [{'id': i, 'name': name} for i, name in enumerate(WATER_LABELS)],
        'relief': [{'id': i, 'name': name, 'rule': RELIEF_RULES[i]} for i, name in enumerate(RELIEF_LABELS)],
        'cover': [{'id': 0, 'key': 'none', 'name': COVER_LABELS[0]}] +
                 [{'id': cid, 'key': key, 'name': COVER_LABELS[cid], 'color': color} for cid, key, _, color, _, _ in COVER],
        'notes': {'water': '按行政区、陆地及湖泊几何的七点多数采样，仅供可视化。',
                  'relief': 'NOAA ETOPO1 高程，5 弧分采样投影至 25 公里六边形；平均海拔 2,700 米以上按起伏分为高山和高原。',
                  'cover': cover_note},
    }
    world = dict(version=2, grid=grid.to_dict(), width=width, height=height, margin=MARGIN, owner=owner,
                 county=county, elev=elev, elev_max=elev_max, water=water, relief=relief, cover=cover, pct=pct,
                 tables=tables, rivers=rivers, seaMarks=[flat_projected(line, projection) for line in marks],
                 states=[{'fips': key, 'abbr': f['properties']['short'], 'name': f['properties']['name']}
                         for key, f in zip(state_ids, provinces)],
                 counties=[{'geoid': key, 'name': f['properties']['name']} for key, f in zip(county_ids, counties)])
    for i, o in enumerate(owner):
        if o >= 0 and (water[i] or (county[i] >= 0 and county_province[county[i]] != state_ids[o])):
            raise ValueError(f'Invalid ownership at cell {i}')
    write_json(index, dict(projection=asdict(projection), grid=grid.to_dict(), states=state_ids, counties=county_ids,
                           county_samples=county_samples, county_state=dict(zip(county_ids, county_province)),
                           sources=sources, geometry_inputs=geometry_inputs))
    write_json(output, world)
    land_province_count = len({o for o in owner if o >= 0})
    print(f'{grid.size:,} hexes; {sum(o >= 0 for o in owner):,} China hexes; '
          f'{land_province_count}/{len(provinces)} provinces with owned hexes; {len(rivers)} river segments')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True, help='iamchina web/data directory')
    parser.add_argument('--cache', type=Path, default=Path('data/raw/china_world'))
    parser.add_argument('--output', type=Path, default=Path('web/data/world.json'))
    parser.add_argument('--index', type=Path, default=Path('data/china_world_index.json'))
    parser.add_argument('--classified-cover', type=Path, help='Optional WorldCover class mosaic PNG with sibling JSON manifest')
    args = parser.parse_args()
    build(args.data, args.cache, args.output, args.index, args.classified_cover)
