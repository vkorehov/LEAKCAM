#!/usr/bin/env node
// Price-ascending AliExpress search through the logged-in Chromium.
//   node ali_search.js "fisheye csi camera module" [--pages 3] [--max 20] [--json]
// Prints the listing MINIMUM price (that is all a search page carries) plus itemId.
// Always follow up with ali_item.js on anything interesting: the minimum is often a
// sold-out or base variant and is NOT the price of the variant you actually want.
const p = require("puppeteer-core");
const PORT = process.env.ALI_PORT || 9223;

const args = process.argv.slice(2);
const asJson = args.includes("--json");
const num = (f, d) => { const i = args.indexOf(f); return i < 0 ? d : parseInt(args[i + 1], 10); };
const pages = num("--pages", 2), max = num("--max", 40);
const str = (f, d) => { const i = args.indexOf(f); return i < 0 ? d : args[i + 1]; };
// AliExpress matches keywords loosely, so SortType=price_asc floats cheap UNRELATED
// parts to the top (LEDs, sensors...). --match is effectively mandatory on any broad
// query: it is a case-insensitive regex applied to the listing title.
const match = str("--match", null);
// AliExpress ship-from filter. Goods already in EU free circulation are NOT an import:
// no EUR 3 per-tariff-line customs duty (in force since 2026-07-01), no courier handling fee.
// Verified: shipFromCountry=XX is a real server-side filter; an invalid code (ZZ) is
// IGNORED and returns the unfiltered set, so always sanity-check counts against no-filter.
// ES/PL/CZ/NL share one EU warehouse pool (near-identical results); DE is separate/thinner.
const shipFrom = str("--ship-from", null);
const matchRe = match ? new RegExp(match, "i") : null;
const query = args.filter((a, i) => !a.startsWith("--") && !(i > 0 && args[i - 1].startsWith("--"))).join(" ");
if (!query) { console.error('usage: ali_search.js "query" [--pages N] [--max N] [--json]'); process.exit(2); }

// The query goes in SearchText; the path slug is only cosmetic. A slug with "." ("m.2")
// made AliExpress answer "did not match any products" (2026-11-13), so it is letters/digits only.
const slug = query.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "search";
const log = m => process.stderr.write(m + "\n");
// Whole run and per page bounded: a captcha, an empty result or a stuck page used to hang
// for minutes (60 s goto + 20 s polling per page, no output).
const PAGE_MS = 20000;
setTimeout(() => { log("ERR timeout: no answer in " + (pages * PAGE_MS / 1000 + 15) + " s"); process.exit(3); },
  pages * PAGE_MS + 15000).unref();

(async () => {
  const b = await p.connect({ browserURL: `http://127.0.0.1:${PORT}`, defaultViewport: null });
  const pgs = await b.pages();
  const pg = pgs.find(x => x.url().includes("aliexpress")) || pgs[0];
  const seen = new Map();

  for (let page = 1; page <= pages; page++) {
    const url = `https://www.aliexpress.com/w/wholesale-${slug}.html?SearchText=${encodeURIComponent(query)}`
      + `&SortType=price_asc&page=${page}` + (shipFrom ? `&shipFromCountry=${shipFrom}` : "");
    log(`page ${page}: ${url}`);
    await pg.goto(url, { waitUntil: "domcontentloaded", timeout: PAGE_MS }).catch(e => log(`page ${page}: load ${e.message}, reading what is there`));
    // ready = result list, or the search answered with no results, or a captcha
    let state = "wait";
    for (let i = 0; i < 30 && state === "wait"; i++) {
      state = await pg.evaluate(() => {
        if (/punish|captcha/i.test(location.href) || document.querySelector("#nc_1_n1z, .baxia-dialog, iframe[src*=punish]")) return "captcha";
        try {
          const mods = window._dida_config_._init_data_.data.data.root.fields.mods;
          if (mods.itemList?.content?.length) return "items";
          if (mods) return "empty";
        } catch (e) {}
        if (/did not match any products/i.test(document.body?.innerText || "")) return "empty";
        return "wait";
      }).catch(() => "wait");
      if (state === "wait") await new Promise(r => setTimeout(r, 500));
    }
    if (state === "captcha") { log("ERR AliExpress shows a captcha: solve it in the browser window, then run again"); break; }
    if (state !== "items") { log(`page ${page}: ${state === "empty" ? "no results" : "no result list after 15 s"}`); break; }
    const items = await pg.evaluate(() => {
      const mods = window._dida_config_._init_data_.data.data.root.fields.mods;
      const list = mods?.itemList?.content || [];
      return list.map(it => ({
        itemId: it.productId || it.productIdStr,
        title: it.title?.displayTitle || it.title?.seoTitle || "",
        minPrice: it.prices?.salePrice?.formattedPrice || null,
        minPriceNum: it.prices?.salePrice?.minPrice ?? null,
        sold: it.trade?.realTradeCount || it.trade?.tradeDesc || null,
        rating: it.evaluation?.starRating ?? null,
        // NOTE: search results carry NO seller information (verified 2026-09-21:
        // 0/60 items had store.storeName). The seller is only on the product page
        // (SHOP_CARD_PC.storeName) - use ali_item.js / ali_consolidate.js for it.
        choice: !!it.productTags?.some?.(t => /choice/i.test(JSON.stringify(t)))
      }));
    }).catch(() => []);
    for (const it of items) if (it.itemId && !seen.has(it.itemId)) seen.set(it.itemId, it);
    if (!items.length) break;
  }
  b.disconnect();

  const out0 = matchRe ? [...seen.values()].filter(r => matchRe.test(r.title)) : [...seen.values()];
  const out = out0.sort((a, c) => (a.minPriceNum ?? 1e9) - (c.minPriceNum ?? 1e9)).slice(0, max);
  if (asJson) { console.log(JSON.stringify(out, null, 1)); return; }
  console.log(`query="${query}"  ${out.length} listings (price asc; MIN-variant price only)\n`);
  for (const r of out) {
    console.log(`${String(r.minPrice).padEnd(10)} ${String(r.sold ?? "").padEnd(12)} ${r.itemId}`);
    console.log(`           ${r.title.slice(0, 110)}`);
    console.log(`           https://www.aliexpress.com/item/${r.itemId}.html`);
  }
})().catch(e => { console.error("ERR", e.message); process.exit(1); });
