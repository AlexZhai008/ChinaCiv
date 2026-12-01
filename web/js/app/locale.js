import { chinese, phrases, patterns } from "./zh-CN.js";

const storageKey = "chinaciv.language";
const param = new URLSearchParams(location.search).get("lang");
let saved;
try {
  saved = localStorage.getItem(storageKey);
} catch {
  // The language can still travel in the URL when storage is unavailable.
}
export const english = (param || saved) === "en";

const whitespace = (text) => text.trim().replace(/\s+/g, " ");

export function t(text) {
  if (english || typeof text !== "string" || !/[A-Za-z]/.test(text)) return text;
  const key = whitespace(text);
  let translated = chinese.get(key);
  if (translated == null) {
    for (const [pattern, replacement] of patterns) {
      if (!pattern.test(key)) continue;
      translated = key.replace(pattern, replacement);
      break;
    }
  }
  if (translated == null) {
    translated = phrases(key);
    if (translated === key) return text;
  } else {
    translated = phrases(translated);
  }
  return text.match(/^\s*/)[0] + translated + text.match(/\s*$/)[0];
}

const attributes = ["aria-label", "title", "placeholder", "aria-valuetext", "alt", "label"];
const excluded = "script, style, code, pre, textarea, [contenteditable], [data-no-translate]";

function translateElement(el) {
  if (el.closest(excluded)) return;
  for (const name of attributes) {
    const original = el.getAttribute(name);
    if (!original) continue;
    const translated = t(original);
    if (translated !== original) el.setAttribute(name, translated);
  }
}

function translateText(node) {
  const parent = node.parentElement;
  if (!parent || parent.closest(excluded)) return;
  const translated = t(node.data);
  if (translated === node.data) return;
  if (parent.tagName === "OPTION" && !parent.hasAttribute("value")) parent.setAttribute("value", parent.value);
  node.data = translated;
}

function translateTree(node) {
  if (node.nodeType === Node.TEXT_NODE) return translateText(node);
  if (node.nodeType !== Node.ELEMENT_NODE || node.closest(excluded)) return;
  translateElement(node);
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode(child) {
      return child.nodeType === Node.ELEMENT_NODE && child.matches(excluded)
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let child = walker.nextNode(); child; child = walker.nextNode()) {
    if (child.nodeType === Node.TEXT_NODE) translateText(child);
    else translateElement(child);
  }
}

export function initLocale() {
  document.documentElement.lang = english ? "en" : "zh-CN";
  document.title = english ? "ChinaCiv — China as a strategy game" : "ChinaCiv · 中国文明地图";
  if (english) {
    // index.html ships Chinese so the first paint (before modules load) is already in the default language.
    const loading = document.getElementById("loading");
    if (loading) loading.textContent = "Surveying the land…";
    const brand = document.querySelector(".brand");
    if (brand) { brand.title = "China"; brand.querySelector(".brand-text").textContent = "China"; }
    document.querySelector('meta[name="description"]').content =
      "Explore China’s geography, cities and public statistics on a hex-based strategy map.";
  }
  const button = document.getElementById("btn-language");
  button.textContent = english ? "简体中文" : "English";
  button.title = button.ariaLabel = english ? "Switch to Simplified Chinese" : "切换到英文";
  button.lang = english ? "zh-CN" : "en";
  button.addEventListener("click", () => {
    const next = english ? "zh-CN" : "en";
    try { localStorage.setItem(storageKey, next); } catch { /* URL still works */ }
    const url = new URL(location.href);
    url.searchParams.set("lang", next);
    url.hash = "";
    location.replace(url);
  });
  if (english) return;

  // The upstream extensions insert DOM lazily. Translate their rendered copy
  // without replacing elements, changing data values, or touching handlers.
  translateTree(document.body);
  new MutationObserver((records) => {
    for (const mutation of records) {
      if (mutation.type === "attributes") translateElement(mutation.target);
      else if (mutation.type === "characterData") translateText(mutation.target);
      else for (const node of mutation.addedNodes) translateTree(node);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: attributes });
}
