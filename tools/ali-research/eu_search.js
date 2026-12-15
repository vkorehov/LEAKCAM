#!/usr/bin/env node
// Search EU distributors (no customs, no EUR 3 per-tariff-line duty) through the
// logged-in Chromium, so an AliExpress price can always be compared like-for-like.
//
//   node eu_search.js "NTC 10K 3435" [--vendor farnell|tme|depo|salidzini|all] [--match REGEX] [--max N] [--json]
//
// Since 2026-07-01 every non-EU consignment pays EUR 3 per customs tariff LINE, so a
// EUR 0.59 AliExpress pigtail really costs EUR 3.59 unless something else in the order
// shares its tariff heading. Below ~EUR 5 an EU distributor is usually cheaper outright.
const p = require("puppeteer-core");
const PORT = process.env.ALI_PORT || 9223;

const args = process.argv.slice(2);
const asJson = args.includes("--json");
const val = (f, d) => { const i = args.indexOf(f); return i < 0 ? d : args[i + 1]; };
const vendor = (val("--vendor", "all") || "all").toLowerCase();
const max = parseInt(val("--max", "8"), 10);
const match = val("--match", null) ? new RegExp(val("--match", ""), "i") : null;   // keep only rows whose text matches
const query = args.filter((a, i) => !a.startsWith("--") && !(i > 0 && args[i - 1].startsWith("--"))).join(" ");
if (!query) { console.error('usage: eu_search.js "query" [--vendor farnell|tme|depo|salidzini|all] [--match REGEX] [--max N] [--json]'); process.exit(2); }

// lv.farnell.com renders EUR for a Latvian account. NOTE: since 2026-07-01 Farnell
// requires a valid EU VAT number on the account for some EU delivery options.
const VENDORS = {
  farnell: {
    url: q => `https://lv.farnell.com/search?st=${encodeURIComponent(q)}`,
    scrape: () => {
      const out = [];
      document.querySelectorAll('span[class*="TotalPriceValue"]').forEach(sp => {
        let row = sp.closest("tr") || sp.closest('div[class*="ProductListerTable"]');
        for (let i = 0; i < 6 && row && (row.innerText || "").length < 40; i++) row = row.parentElement;
        if (!row) return;
        const a = row.querySelector('a[href*="/dp/"]');
        const txt = (row.innerText || "").replace(/\s*\n\s*/g, " | ").trim();
        out.push({ price: sp.innerText.trim(), desc: txt.slice(0, 150),
                   url: a ? a.href : null });
      });
      return out;
    }
  },
  // TME: PARTIALLY WORKING (2026-09-21). The page renders and consent dismisses, but the
  // result rows lazy-load and the account defaults to "USD net" even on the /lv/ site.
  // To finish it: set currency to EUR in the TME UI once (the profile keeps it), raise the
  // post-consent wait, and re-probe selectors - they were not `tr[data-productid]`.
  tme: {
    url: q => `https://www.tme.eu/lv/en/katalog/?queryPhrase=${encodeURIComponent(q)}`,
    scrape: () => {
      const out = [];
      document.querySelectorAll('[data-product-symbol], tr[data-productid], .product-row').forEach(row => {
        const t = (row.innerText || "").replace(/\s*\n\s*/g, " | ").trim();
        if (!/\d+[.,]\d{2}/.test(t)) return;
        const a = row.querySelector("a[href]");
        out.push({ price: (t.match(/\d+[.,]\d{2}\s?(€|EUR)?/) || [""])[0], desc: t.slice(0, 150),
                   url: a ? a.href : null });
      });
      return out;
    }
  },
  // DEPO (Latvian DIY chain), online.depo.lv: a JS app, invisible to web search and curl (2026-12-15: two web
  // searches found nothing of its catalogue). Search page /search/<query>; the page fills from POST /graphql
  // (productVariations). Prices EUR with VAT, per piece / pack as the card says; "Ir pieejams" = in stock at the
  // store chosen in the page's header. Search in Latvian ("tapa", "urbis metālam 5"); not part of --vendor all.
  depo: {
    url: q => `https://online.depo.lv/search/${encodeURIComponent(q)}`,
    scrape: () => {
      const out = [], seen = new Set();
      document.querySelectorAll('a[href*="/product/"]').forEach(a => {
        if (seen.has(a.href)) return;
        let card = a;
        for (let i = 0; i < 8 && card && !/€/.test(card.innerText || ""); i++) card = card.parentElement;
        if (!card || (card.innerText || "").length > 400) return;
        seen.add(a.href);
        const t = card.innerText.replace(/\s*\n\s*/g, " | ").trim();
        out.push({ price: (t.match(/\d+[.,]\d{2}\s*\|?\s*€\/\S+/) || [""])[0].replace(/\s*\|\s*/g, " "), desc: t.slice(0, 170), url: a.href });
      });
      return out;
    }
  },
  // salidzini.lv: the Latvian price comparison (hundreds of .lv shops, fastener and industrial ones included:
  // skruves24.lv, semikom.lv, ...). /cena?q=<query> redirects to /<slug>; sorted by price. One <article> per offer:
  // a.shop strong = the shop, a.product h2 = the title, <data> = the price (with VAT), div.delivery = delivery
  // days + cost and stock ("Noliktavā: 0" = none). Paid placements (a.product.recommended, "Reklama") come first
  // and match loosely: skipped. A 0,01 EUR price is a shop's placeholder ("ask"), not a price. The link is
  // salidzini's redirect to the shop's page. Query by the standard or the part name ("DIN 6325", user 2026-12-15:
  // "DIN 6325 finds alot"); narrow with --match. Not part of --vendor all.
  salidzini: {
    url: q => `https://www.salidzini.lv/cena?q=${encodeURIComponent(q)}`,
    scrape: () => [...document.querySelectorAll("main article")].filter(a => !a.querySelector("a.product.recommended")).map(a => {
      const t = s => { const e = a.querySelector(s); return e ? e.innerText.replace(/\s+/g, " ").trim() : ""; };
      const d = a.querySelector("div.delivery");
      const del = d ? [...d.querySelectorAll("i[title]")].map(i => i.title).join("; ") : "";
      const l = a.querySelector("a.product");
      return { price: t("data"), desc: `${t("a.shop strong")} | ${t("h2")} | ${del}`.slice(0, 220), url: l ? l.href : null };
    })
  }
};

async function dismissConsent(pg) {
  // Click consent inside the page: elementHandle.click() HANGS if the button is
  // covered or never becomes visible, which is exactly what these overlays do.
  try {
    return await pg.evaluate(() => {
      const cands = [...document.querySelectorAll('button,a,[role="button"]')];
      const hit = cands.find(e => /accept|agree|allow all|piekr|akceptēt visu/i.test(e.innerText || e.id || ""));
      if (hit) { hit.click(); return true; }
      return false;
    });
  } catch (e) { return false; }
}

(async () => {
  const b = await p.connect({ browserURL: `http://127.0.0.1:${PORT}`, defaultViewport: null });
  const pg = await b.newPage();
  const names = vendor === "all" ? Object.keys(VENDORS).filter(n => n !== "depo" && n !== "salidzini") : [vendor];
  const results = {};
  for (const n of names) {
    const v = VENDORS[n];
    if (!v) { console.error(`unknown vendor ${n}`); continue; }
    try {
      await pg.goto(v.url(query), { waitUntil: "domcontentloaded", timeout: 45000 });
      await new Promise(r => setTimeout(r, 4000));
      await dismissConsent(pg);
      await new Promise(r => setTimeout(r, n === "tme" ? 9000 : 4000));
      results[n] = (await pg.evaluate(v.scrape)).filter(r => !match || match.test(r.desc)).slice(0, max);
    } catch (e) { results[n] = [{ error: e.message }]; }
  }
  await pg.close(); await b.disconnect();

  if (asJson) { console.log(JSON.stringify(results, null, 1)); return; }
  for (const [n, rows] of Object.entries(results)) {
    console.log(`\n##### ${n.toUpperCase()}  "${query}"  (${rows.length})`);
    if (!rows.length) console.log("   no results (or scrape selector stale)");
    for (const r of rows) {
      if (r.error) { console.log(`   ERROR ${r.error}`); continue; }
      console.log(`   ${String(r.price).padEnd(10)} ${r.desc}`);
      if (r.url) console.log(`              ${r.url}`);
    }
  }
})().catch(e => { console.error("ERR", e.message); process.exit(1); });
