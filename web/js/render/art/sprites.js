// Shared sprite cache for the tile-art modules (render/art/*): small offscreen canvases painted once per
// (key, size bucket) and stamped with drawImage, so rich vector art costs one blit per use.
//
// Units. A sprite is painted in "art units" chosen by the caller (terrain.js uses 1 unit = the hex radius R).
// `upx` = device pixels per art unit at the current zoom; it is rounded to a quarter-octave bucket, so every zoom
// between two buckets shares the same canvases and a sprite is never scaled by more than ~9% when drawn.
//
//   bucketPx(upx, {min, max}) → number        the bucket for a device-px-per-unit value
//   deviceScale(ctx) → number                  device px per user unit of ctx's current transform
//   getSprite(key, upx, box, paint) → sprite   cached; box = {x0, y0, x1, y1} in art units around the anchor
//                                              (0, 0); paint(g, upx) draws in art units (the transform is set,
//                                              1 device px = 1 / upx units). Returns {canvas, x0, y0, w, h} (units).
//   drawSprite(ctx, spr, x, y, k)               draw with the anchor at (x, y) in ctx user units, k user units per
//                                              art unit (terrain.js: k = R km, times any size jitter)
//   makePattern(ctx, key, sizePx, dpr, paint) → CanvasPattern   a cached repeating tile of sizePx css px
//                                              (paint(g, size) in css px; wrap shapes yourself, see wrapDraw)
//   rng(seed) → () => [0, 1)                    small deterministic PRNG (mulberry32) for painting variants
//   spriteStats()                               {count, pixels, hits, misses, painted ms} for profiling
//   clearSprites()                              drop everything (e.g. after a palette change)
//
// Memory: canvases are evicted least-recently-used once the cache holds more than BUDGET_PX device pixels.

const BUDGET_PX = 24e6; // ~96 MB of RGBA at most
const cache = new Map(); // key → sprite; Map order = recency (re-inserted on use)
const stats = { count: 0, pixels: 0, hits: 0, misses: 0, painted: 0 };

function newCanvas(w, h) {
  if (typeof document !== "undefined") {
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    return cv;
  }
  return new OffscreenCanvas(w, h);
}

/** Quarter-octave bucket of a device-px-per-unit value, clamped to [min, max]. */
export function bucketPx(upx, { min = 4, max = 256 } = {}) {
  const v = Math.min(max, Math.max(min, upx || min));
  return Math.pow(2, Math.round(Math.log2(v) * 4) / 4);
}

/** Device pixels per user unit of ctx's current transform (assumes no skew). */
export function deviceScale(ctx) {
  const t = ctx.getTransform();
  return Math.hypot(t.a, t.b) || 1;
}

export function getSprite(key, upx, box, paint) {
  const k = `${key}@${upx}`;
  let spr = cache.get(k);
  if (spr) {
    stats.hits++;
    cache.delete(k);
    cache.set(k, spr);
    return spr;
  }
  stats.misses++;
  const t0 = typeof performance !== "undefined" ? performance.now() : 0;
  const pw = Math.max(1, Math.ceil((box.x1 - box.x0) * upx));
  const ph = Math.max(1, Math.ceil((box.y1 - box.y0) * upx));
  const cv = newCanvas(pw, ph);
  const g = cv.getContext("2d");
  g.setTransform(upx, 0, 0, upx, -box.x0 * upx, -box.y0 * upx);
  g.lineCap = "round";
  g.lineJoin = "round";
  paint(g, upx);
  spr = { canvas: cv, x0: box.x0, y0: box.y0, w: pw / upx, h: ph / upx, px: pw * ph };
  cache.set(k, spr);
  stats.count++;
  stats.pixels += spr.px;
  if (t0) stats.painted += performance.now() - t0;
  evict();
  return spr;
}

function evict() {
  if (stats.pixels <= BUDGET_PX) return;
  for (const [k, spr] of cache) {
    if (stats.pixels <= BUDGET_PX * 0.8 || cache.size <= 1) break;
    cache.delete(k);
    stats.count--;
    stats.pixels -= spr.px;
  }
}

export function drawSprite(ctx, spr, x, y, k) {
  const a = atlasOff ? null : spr.atlas !== undefined ? spr.atlas : atlasPlace(spr);
  if (a && a.page.gen === a.gen) {
    ctx.drawImage(a.page.cv, a.sx, a.sy, spr.canvas.width, spr.canvas.height, x + spr.x0 * k, y + spr.y0 * k, spr.w * k, spr.h * k);
  } else {
    ctx.drawImage(spr.canvas, x + spr.x0 * k, y + spr.y0 * k, spr.w * k, spr.h * k);
  }
}

// --- atlas ---------------------------------------------------------------------------------------------------
// Drawing thousands of stamps each from its own small canvas is cheap to record but very slow to rasterize (a
// texture switch per stamp: ~60 µs each in Chrome, ~0.5 s of GPU time for one zoomed-in map). So every sprite up
// to ATLAS_MAX_PX a side is also copied, 1:1, into a shared atlas page, and stamped from there. The sprite keeps
// its own canvas (the source of truth, and the fallback); the copy carries a border of ATLAS_PAD px that repeats
// the sprite's edge pixels, so filtering at the edge of the source rectangle reads exactly what it reads at the
// edge of the sprite's own canvas (clamp to edge). Same source pixels, same destination rectangle, same output.
// Pages fill with shelves; when all ATLAS_PAGES are full the oldest page is cleared and reused (its sprites fall
// back to their own canvas until they are placed again).
const ATLAS_SIZE = 2048, ATLAS_PAD = 2, ATLAS_MAX_PX = 256, ATLAS_PAGES = 3;
const atlasPages = []; // {cv, g, x, y, shelfH, gen, sprites: []}
let atlasOff = typeof document === "undefined"; // workers: keep the plain path

function atlasPlace(spr) {
  const src = spr.canvas, w = src.width, h = src.height;
  if (w > ATLAS_MAX_PX || h > ATLAS_MAX_PX) return (spr.atlas = null);
  const W = w + 2 * ATLAS_PAD, H = h + 2 * ATLAS_PAD;
  let page = atlasPages[atlasPages.length - 1];
  if (page && page.x + W > ATLAS_SIZE) {
    page.x = 0;
    page.y += page.shelfH;
    page.shelfH = 0;
  }
  if (!page || page.y + H > ATLAS_SIZE) {
    if (atlasPages.length < ATLAS_PAGES) {
      const cv = newCanvas(ATLAS_SIZE, ATLAS_SIZE);
      page = { cv, g: cv.getContext("2d"), x: 0, y: 0, shelfH: 0, gen: 0, sprites: [] };
    } else {
      page = atlasPages.shift(); // the oldest: its sprites go back to their own canvas
      for (const s of page.sprites) s.atlas = undefined;
      page.sprites = [];
      page.g.clearRect(0, 0, ATLAS_SIZE, ATLAS_SIZE);
      page.x = page.y = page.shelfH = 0;
      page.gen++;
    }
    atlasPages.push(page);
  }
  const sx = page.x + ATLAS_PAD, sy = page.y + ATLAS_PAD, g = page.g, P = ATLAS_PAD;
  g.imageSmoothingEnabled = false;
  g.drawImage(src, sx, sy); // the sprite itself, pixel for pixel
  // The border: edge rows and columns (and corner pixels) repeated outwards.
  g.drawImage(src, 0, 0, w, 1, sx, sy - P, w, P);
  g.drawImage(src, 0, h - 1, w, 1, sx, sy + h, w, P);
  g.drawImage(src, 0, 0, 1, h, sx - P, sy, P, h);
  g.drawImage(src, w - 1, 0, 1, h, sx + w, sy, P, h);
  g.drawImage(src, 0, 0, 1, 1, sx - P, sy - P, P, P);
  g.drawImage(src, w - 1, 0, 1, 1, sx + w, sy - P, P, P);
  g.drawImage(src, 0, h - 1, 1, 1, sx - P, sy + h, P, P);
  g.drawImage(src, w - 1, h - 1, 1, 1, sx + w, sy + h, P, P);
  page.x += W;
  page.shelfH = Math.max(page.shelfH, H);
  page.sprites.push(spr);
  return (spr.atlas = { page, gen: page.gen, sx, sy });
}

/** Turn the atlas off or on (true = plain per-sprite canvases), for comparisons. */
export function setSpriteAtlas(on) {
  atlasOff = !on;
}

// Patterns: the tile canvas is cached by (key, dpr); the CanvasPattern by context (patterns are cheap to make).
const patternTiles = new Map();
const patterns = new WeakMap(); // ctx → Map<key, CanvasPattern>
export function makePattern(ctx, key, sizePx, dpr, paint) {
  const k = `${key}|${sizePx}|${dpr}`;
  let tile = patternTiles.get(k);
  if (!tile) {
    const n = Math.max(1, Math.round(sizePx * dpr));
    tile = newCanvas(n, n);
    const g = tile.getContext("2d");
    g.setTransform(n / sizePx, 0, 0, n / sizePx, 0, 0);
    g.lineCap = "round";
    g.lineJoin = "round";
    paint(g, sizePx);
    patternTiles.set(k, tile);
  }
  let m = patterns.get(ctx);
  if (!m) patterns.set(ctx, (m = new Map()));
  let p = m.get(k);
  if (!p) m.set(k, (p = ctx.createPattern(tile, "repeat")));
  return p;
}

/** Call draw(dx, dy) for the 3×3 copies of a tile of `size`, so shapes crossing an edge wrap seamlessly. */
export function wrapDraw(size, draw) {
  for (const dx of [-size, 0, size]) for (const dy of [-size, 0, size]) draw(dx, dy);
}

/** mulberry32: a small, fast, deterministic PRNG. */
export function rng(seed) {
  let a = (seed | 0) + 0x6d2b79f5;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const spriteStats = () => ({ ...stats, painted: Math.round(stats.painted * 10) / 10 });

export function clearSprites() {
  cache.clear();
  patternTiles.clear();
  stats.count = 0;
  stats.pixels = 0;
}
