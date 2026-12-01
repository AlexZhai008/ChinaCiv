import { english } from "./app/locale.js";

// Chinese mode writes large numbers with 万 / 亿 / 万亿 to three significant figures (754万, 14.1亿, ¥9.16万亿).
export const zh = !english;
const CN_UNITS = [[1e12, "万亿"], [1e8, "亿"], [1e4, "万"]];
export function cnCompact(n) {
  if (n == null || !Number.isFinite(n)) return "–";
  const a = Math.abs(n);
  for (let i = 0; i < CN_UNITS.length; i++) {
    const [d, u] = CN_UNITS[i];
    if (a < d) continue;
    const v = a / d;
    let s = v.toFixed(v >= 100 ? 0 : v >= 10 ? 1 : 2);
    if (parseFloat(s) >= 10000 && i > 0) return cnCompact(Math.sign(n) * CN_UNITS[i - 1][0]);
    s = s.includes(".") ? s.replace(/\.?0+$/, "") : s;
    return (n < 0 ? "-" : "") + s + u;
  }
  return Math.round(n).toLocaleString("en-US");
}

export function compact(n) {
  if (n == null || Number.isNaN(n)) return "–";
  if (zh) return cnCompact(n);
  const a = Math.abs(n);
  if (a >= 1e12) return (n / 1e12).toFixed(a >= 1e13 ? 1 : 2) + "T";
  if (a >= 1e9) return (n / 1e9).toFixed(a >= 1e11 ? 0 : 1) + "B";
  if (a >= 1e6) return (n / 1e6).toFixed(a >= 1e8 ? 0 : 1) + "M";
  if (a >= 1e3) return (n / 1e3).toFixed(a >= 1e5 ? 0 : 1).replace(/\.0$/, "") + "K";
  return String(Math.round(n));
}

export const money = (n) => (n == null ? "–" : "¥" + compact(n));
export const dollars = (n) => (n == null ? "–" : "¥" + Math.round(n).toLocaleString("en-US"));
export const int = (n) => (n == null ? "–" : Math.round(n).toLocaleString("en-US"));
export const pct = (x, d = 1) => (x == null ? "–" : (x * 100).toFixed(d) + "%");

export const isMoneyUnit = (unit) => unit === "cny" || unit === "usd";

export function yieldValue(y, v) {
  return isMoneyUnit(y.unit) ? money(v) : compact(v);
}

export function popShort(n) {
  if (!Number.isFinite(n)) return "–";
  if (zh) return cnCompact(n);
  if (n >= 1e7) return Math.round(n / 1e6) + "M";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  return Math.round(n / 1e3) + "K";
}

export const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
