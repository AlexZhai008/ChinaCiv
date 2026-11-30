// Run against the existing local static server. Install Playwright or provide PLAYWRIGHT_PACKAGE.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";
import { extname } from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE || "playwright");
const media = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json" };
const root = new URL("../web/", import.meta.url);
const server = process.env.CHINACIV_URL ? null : createServer(async (req, res) => {
  try {
    const path = new URL(req.url, "http://localhost").pathname.slice(1) || "index.html";
    const file = new URL(path, root);
    if (!file.href.startsWith(root.href)) throw new Error("Outside web directory");
    const bytes = await readFile(file);
    res.writeHead(200, { "content-type": media[extname(path)] || "application/octet-stream" }).end(bytes);
  } catch {
    res.writeHead(404).end();
  }
});
if (server) await new Promise((resolve, reject) => server.once("error", reject).listen(0, "127.0.0.1", resolve));
const base = process.env.CHINACIV_URL || `http://127.0.0.1:${server.address().port}/`;
let browser;
const errors = [];

const englishUrl = new URL("?lang=en", base).href;

async function ready(page, url = englishUrl) {
  await page.goto(url);
  await page.waitForFunction(() => window.__app?.extensions?.length === 3);
}

try {
  browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, args: ["--no-sandbox"] });
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 960 }, acceptDownloads: true });
  const page = await desktop.newPage();
  page.on("pageerror", (err) => errors.push(err.message));
  page.on("console", (msg) => { if (msg.type() === "error") errors.push(msg.text()); });
  await ready(page);
  assert.match(await page.title(), /China/i);
  assert.equal(await page.evaluate(() => window.__app.data.cities.length), 370);
  assert.equal(await page.evaluate(() => window.__app.data.states.length), 34);
  assert.equal(await page.evaluate(() => window.__app.data.nation.currency), "CNY");
  assert.equal(await page.evaluate(() => window.__app.data.resources), null);
  assert.equal(await page.locator("#btn-res").isHidden(), true);
  const [transport, landmarks] = await page.evaluate(() =>
    Promise.all([window.__app.loadData("infrastructure"), window.__app.loadData("wonders")]));
  assert.ok(transport.roads.length > 4000 && transport.rail.length && transport.ports.length && transport.airports.length);
  assert.ok(transport.ports.some((port) => port.coordinate_source === "poi_datav_lookup" && port.cell === null));
  assert.ok(landmarks.wonders.every((wonder) => wonder.kind === "landmark"));
  if (process.env.CHINACIV_SCREENSHOT) {
    await page.evaluate(() => {
      const app = window.__app;
      const cities = ["610100", "130100"].map((id) => app.cityById.get(id));
      const x = (cities[0].x + cities[1].x) / 2;
      const y = (cities[0].y + cities[1].y) / 2;
      app.cam.flyTo(x, y, app.cam.fitScale * 4, 0);
      app.requestDraw();
    });
    await page.waitForFunction(() => window.__app.cam.scale > window.__app.cam.fitScale * 3);
    await page.screenshot({ path: process.env.CHINACIV_SCREENSHOT, animations: "disabled" });
  }

  const search = page.locator("#search-input");
  await search.fill("三沙");
  await page.getByRole("option").filter({ hasText: "三沙市" }).first().click();
  await page.waitForFunction(() => window.__app.state.selectedCity?.id === "460300");
  assert.equal(await page.evaluate(() => window.__app.state.selectedCity.cell), null);
  await page.locator("#city-panel").getByText("This reference point has no nearby land hex at the map resolution.").waitFor();
  assert.equal(await page.locator("#city-panel .cv-open").count(), 0);
  await search.fill("北京");
  await page.getByRole("option").filter({ hasText: "北京", hasNotText: "Province-level region" }).first().click();
  await page.waitForFunction(() => window.__app.state.selectedCity?.id === "110000");
  assert.equal(await page.evaluate(() => window.__app.state.selectedCity?.id), "110000");
  await page.locator("#city-panel").getByRole("button", { name: /city view/i }).click();
  const city = page.locator(".app-dock", { hasText: "北京市" });
  await city.getByRole("heading", { name: /Citizens/i }).waitFor();
  await city.getByText(/Generations/i).first().waitFor();
  await city.getByText(/Ages 0/).first().waitFor();

  await page.evaluate(() => window.__app.setMode(null));
  await page.locator('#yields [data-report="gold"]').click();
  await page.locator("#yield-report").getByText(/2024/).first().waitFor();
  await page.keyboard.press("Escape");
  await page.evaluate(() => window.__app.setLens("gdp"));
  await page.locator("#legend").getByText(/GDP/i).first().waitFor();
  assert.equal(await page.evaluate(() => window.__app.state.lens.id), "gdp");
  const scale = page.locator("#legend .lg-scale");
  await scale.focus();
  await scale.press("ArrowRight");
  await page.waitForFunction(() => Array.isArray(window.__app.state.band));
  await scale.press("Escape");

  await page.locator("#btn-share").click();
  const downloadReady = page.waitForEvent("download");
  await page.locator('#share-pop [data-act="image"]').click();
  const png = await downloadReady;
  assert.match(png.suggestedFilename(), /^chinaciv-.*\.png$/);
  await page.keyboard.press("Escape");

  const advisors = ["economy", "people", "land", "commerce", "culture", "explorer"];
  for (const id of advisors) {
    await page.evaluate((id) => window.__app.setMode("advisor", { id }), id);
    await page.locator(".adv-sec").first().waitFor();
    const empty = await page.locator(".app-dock").getByText(/could not (load|open)|failed to (load|open)/i).count();
    assert.equal(empty, 0, `${id} mounted`);
  }
  await page.locator(".app-dock .adv-table").first().waitFor({ state: "attached" });
  await page.locator(".app-dock .adv-scatter canvas").first().waitFor({ state: "attached" });

  assert.deepEqual(errors, []);

  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const mobileHome = await phone.newPage();
  await ready(mobileHome);
  const homeView = await mobileHome.evaluate(() => {
    const { x, y, scale } = window.__app.cam;
    return [x, y, scale];
  });
  const mobile = await phone.newPage();
  await ready(mobile, englishUrl + "#city=310000&lens=gdp&at=2800,1500,2");
  assert.equal(await mobile.evaluate(() => window.__app.state.selectedCity?.id), "310000");
  assert.equal(await mobile.evaluate(() => window.__app.state.lens?.id), "gdp");
  await mobile.locator("#city-panel").getByText("上海市", { exact: false }).first().waitFor();
  assert.ok(await mobile.evaluate(() => window.__app.cam.scale) > homeView[2]);
  await mobile.reload();
  await mobile.waitForFunction(() => window.__app?.extensions?.length === 3);
  assert.equal(new URL(mobile.url()).hash, "");
  assert.equal(await mobile.locator("html").getAttribute("lang"), "en");
  assert.deepEqual(await mobile.evaluate(() => {
    const { cam, state } = window.__app;
    return [cam.x, cam.y, cam.scale, state.selectedCity, state.selectedState, state.lens];
  }), [...homeView, null, null, null]);

  const locale = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  const localized = await locale.newPage();
  localized.on("pageerror", (err) => errors.push(err.message));
  await ready(localized, base + "#city=110000&lens=gdp");
  assert.equal(await localized.locator("html").getAttribute("lang"), "zh-CN");
  await localized.getByRole("button", { name: "打开资料手册" }).click();
  await localized.locator("#pedia").getByRole("button", { name: "来源", exact: true }).waitFor();
  await localized.locator("#pedia").getByRole("button", { name: "关闭资料手册" }).click();
  await localized.evaluate(() => window.__app.setMode("advisor", { id: "explorer" }));
  await localized.getByText("探索数据", { exact: true }).waitFor();
  await localized.locator("#btn-language").click();
  await localized.waitForURL(/lang=en/);
  await localized.waitForFunction(() => window.__app?.extensions?.length === 3);
  assert.equal(await localized.locator("html").getAttribute("lang"), "en");
  assert.equal(new URL(localized.url()).hash, "");
  assert.equal(await localized.evaluate(() => window.__app.state.selectedCity), null);
  assert.equal(await localized.evaluate(() => window.__app.state.lens), null);
  assert.equal(await localized.evaluate(() => window.__app.mode), null);
  await ready(localized, base);
  assert.equal(await localized.locator("html").getAttribute("lang"), "en");
  await localized.locator("#btn-language").click();
  await localized.waitForURL(/lang=zh-CN/);
  await localized.getByRole("button", { name: "打开资料手册" }).waitFor();
  await ready(mobile, new URL("?lang=zh-CN", base).href);
  const toggle = await mobile.locator("#btn-language").boundingBox();
  assert.ok(toggle && toggle.x >= 0 && toggle.x + toggle.width <= 390, "Language control fits the phone viewport");
  assert.deepEqual(errors, []);
  console.log("Browser checks passed: map, Chinese search, city and census, report, lens and range selection, PNG share, six advisors, Explorer and mobile deep link.");
  console.log("State checks passed: refresh and language changes reset to the national view; fresh share links and language preference work.");
} finally {
  await browser?.close();
  server?.close();
}
