---
name: aliexpress-variant-prices
description: Work out the REAL landed cost of a part - the true per-variant AliExpress price (search pages only ever publish the cheapest variant, which is routinely sold out or the wrong option) AND the EU-distributor price it must be compared against, because since 2026-07-01 every non-EU consignment pays EUR 3 per customs tariff line. Drives the user's own logged-in Chromium over the DevTools protocol. Use when asked to source a part, compare listings, find the cheapest module/cable/connector/battery, check whether buying from China still pays, or when a quoted price turns out not to match what the user sees. Companion to `find-cheapest-part` (LCSC/JLCPCB) and `jlcpcb-parts-cart` (same Chromium pattern). Scripts in ~/k230d-hw/LEAKCAM/tools/ali-research. Reference run 2026-09-20/21: LEAKCAM camera + RF sourcing; OV5647 222 deg found at EUR 8.93 against EUR 18.09 for the identical variant. Also searches DEPO (online.depo.lv, the Latvian DIY chain; invisible to web search) through the same browser: use it before saying a hardware-shop item (drill bit, rod, screws, tools) cannot be bought locally in Latvia. And salidzini.lv, the Latvian price comparison across .lv shops: search it first for anything to be bought in Latvia.
---

# Real landed cost: AliExpress variant price vs EU distributor

Scripts: `~/k230d-hw/LEAKCAM/tools/ali-research/` (`node_modules` symlinks to
`../jlcpcb-cart/node_modules`; only dependency is `puppeteer-core`).

## 0. Two failures this skill exists to prevent

**(a) Quoting a listing's minimum price.** Search pages, Google and `WebFetch` expose only
the listing MINIMUM ("from EUR 9.99"). The wanted variant is often 2-4x more and the
minimum is frequently **sold out**. Real case, item 1005006947778647: search said EUR 9.99;
truth was 77deg EUR 10.49 **sold out**, 130deg EUR 11.69, 200deg **EUR 16.99**.
**Never quote an AliExpress price that did not come out of `ali_item.js`.**

**(b) Ignoring EU customs.** Since **2026-07-01** the EUR 150 duty exemption is gone and
every non-EU consignment pays **EUR 3 per customs tariff LINE** (per tariff sub-heading, NOT
per item and NOT per parcel), temporary until 2028-07-01. A EUR 0.59 pigtail really costs
EUR 3.59. **Always price the EU alternative before recommending AliExpress.**

## 1. Run

```
./ali-chromium.sh                      # Chromium on the desktop, DevTools :9223,
                                       # profile ~/.config/aliexpress-chromium (user logs in once)
node ali_search.js "ov5647 camera module degree" --pages 2 --max 12 --match "ov5647"
node ali_search.js "ntc thermistor" --match "ntc" --ship-from ES    # EU warehouse only
node ali_item.js 1005003352074982                                   # EVERY variant, price, stock
node eu_search.js "NTC 10K 3435" --vendor farnell --max 5           # EU distributor comparison
node eu_search.js "urbis metālam 5mm" --vendor depo --max 10         # DEPO (Latvian DIY chain), same-day pickup
node eu_search.js "DIN 6325" --vendor salidzini --max 200 --match "Ø: ?5mm"   # salidzini.lv: every .lv shop at once
node ali_consolidate.js bom.txt --pages 1 --cands 5                 # group a BOM by SELLER
```

`ALI_PORT` overrides the port. `ali_item.js` takes bare item ids or full URLs.

## 2. Landed cost = item + shipping + duty. Never compare item prices alone.

```
landed = item_price
       + shipping            (AliExpress: PER SELLER. Farnell: per order, free above threshold)
       + EUR 3               per customs tariff LINE, non-EU consignments only
```

**Shipping is the term that most often decides it, and it is the one people omit.**

- **AliExpress shipping is per SELLER.** `ali_item.js` now prints the cheapest option and the
  alternatives (`SHIPPING.deliveryLayoutInfo[].bizData.formattedAmount`; options are NOT
  sorted, scan for the minimum; `shippingFee === "free"` means free). Typical EUR 1.69-1.94.
  A 6-line BOM spread over 5 sellers pays **5 shipping charges**, so seller count matters as
  much as tariff-line count. Some Choice items are free over EUR 10.
- **Farnell: free delivery over GBP 40 (~EUR 46), otherwise GBP 8.99 (~EUR 10.40)**; express
  GBP 11.99 (lv.farnell.com help-delivery-information, read 2026-09-21 - it serves GBP
  figures, so confirm the EUR equivalents at checkout). **A single cheap part from Farnell is
  never worth it** unless the order already clears the free-shipping threshold.
- Consequence: an EU distributor wins on *one small part* almost never, and on a
  *consolidated EUR 45+ order* almost always (free shipping + zero duty + real MPNs).
- Always state which assumption you used: "assuming this rides along on an existing order"
  vs "as a standalone order".

Decision rule, from the 2026-09-21 run:

| Part | AliExpress landed (item + ship + duty) | Farnell standalone | Farnell riding an existing EUR 46+ order |
|---|---|---|---|
| NTC 10k B3435 | 0.42 + 1.69 + 3 = **EUR 5.11** (MF52, B unverified) | 0.86 + 10.40 = **EUR 11.26** | **EUR 0.86** Vishay NTCLE213E3103GLB0 |
| U.FL-R-SMT x10 | 0.48 + 1.69 + 3 = **EUR 5.17** | 15.30 + 10.40 = EUR 25.70 | EUR 15.30 genuine Hirose |
| MHF4->SMA pigtail 20cm | 0.59 + 1.69 + 3 = **EUR 5.28** | 10.62 + 10.40 = EUR 21.02 | EUR 10.62 Pulse W9017BD0250 |

(AliExpress shipping shown once per seller - items bought from the SAME seller share it,
so the marginal cost of adding a line to an existing cart is item price alone.)

- **Standalone, AliExpress wins almost every time**, even with duty - shipping is EUR 1.69 vs
  Farnell's EUR 10.40. The EU distributor only wins when its order clears free shipping.
- **Below ~EUR 5 per tariff line, EU wins on a consolidated order** - and you get a real
  MPN with a datasheet, which matters whenever a footprint or a curve spec must be verified
  (the BQ24072 needs a *Vishay Type 2* 10k NTC; AliExpress sells B3435 and B3950 at the same
  price in the same dropdown).
- **Buy quantity, not variety.** Ten of one item is one tariff line, same EUR 3. One each of
  ten items is EUR 30.
- **Consolidating parcels does NOT help** (fee is per line, not per parcel). A separate
  EUR 2/consignment handling fee was under discussion for 2026-11 - recheck before advising.
- **Above EUR 150 the flat fee does not apply** and normal tariffs do, which for many ITA
  electronic components are 0-2.7%. One larger consignment can beat several small ones.
  Verify the actual HS codes; broker fees can eat the saving.
- Courier handling charges on duty collected at delivery (EUR 5-15) often exceed the duty.
- Farnell LV now requires a **valid EU VAT number** on the account for some EU delivery
  options (their own 2026-07-01 notice). For a business, VAT is reclaimable so only the duty
  is a real cost - say so rather than optimising a recoverable charge.

## 3. Consolidate sellers - but check first, it usually fails

Shipping is per seller, so the instinct is to buy the whole BOM from one store. **Verify it,
do not assume it**: AliExpress sellers are category specialists, and a mixed electronics BOM
usually cannot be consolidated at all.

```
node ali_consolidate.js bom.txt --pages 1 --cands 5     # bom.txt: `query | match-regex` per line
```

It searches each BOM line, opens each candidate's product page to learn the seller, then
ranks stores by how many lines each can cover, and prints how much shipping that saves.

**Measured on the LEAKCAM BOM (2026-09-21), 20/20 candidates resolved, zero overlap:**

| BOM line | sellers found |
|---|---|
| FFC 15->22 cable | IceCrab, DIYzone, Osptek, Zecica |
| U.FL connector | Often Come, TaiSen, FSXSEMI, Stand Seen |
| MHF4/SMA pigtail | RF-Kingdom, Goxiis Cable, Top Radio, GuerGuo Pigtails |
| NTC thermistor | Tech Club, YT Electronics, ICs Store |
| 503450 LiPo | battery specialists |

Five categories, five disjoint seller sets. **When consolidation fails, that is the trigger to
price one consolidated EU-distributor order instead** - Farnell/TME free shipping above
~EUR 46 plus zero duty beats 5x shipping + 5x EUR 3 duty on a small BOM.

Traps:
- **Search results carry NO seller data.** Verified 2026-09-21: 0/60 items had
  `store.storeName`. The seller only exists on the product page (`SHOP_CARD_PC.storeName`),
  so consolidation analysis MUST open every candidate - slow. Keep `--cands` at 4-6.
  (`ali_search.js` used to print a `store` column that was always null; removed.)
- **Sort choice matters.** `price_asc` surfaces one-off cheap listings from many tiny sellers,
  which is the opposite of what consolidation needs. `ali_consolidate.js` therefore defaults
  to relevance sort; `--price-sort` forces price_asc.
- Coverage is judged on listing titles. A store appearing for two lines still has to stock the
  right VARIANT - confirm with `ali_item.js` before ordering.
- Buying more of ONE item is free on both axes: same seller (one shipping) and same tariff
  heading (one EUR 3). Stock up rather than reordering later.

## 4. Gotchas (each already cost a wrong answer once)

- **`--match` is effectively mandatory.** `SortType=price_asc` on a loose query floats
  unrelated cheap junk to the top (LEDs at EUR 0.26, webcam privacy stickers). Keyword
  matching is fuzzy; the sort is not. `--match` is a case-insensitive regex on the title.
- **`--ship-from` is validated but fails open.** `shipFromCountry=XX` is a real server-side
  filter, BUT an invalid code (tested `ZZ`) is **ignored and returns the unfiltered set**.
  Always compare the filtered count against the unfiltered one before believing it.
  ES/PL/CZ/NL share one EU warehouse pool (near-identical result sets); DE is separate and
  much thinner. The filter matches listings that *offer* an EU variant - confirm the actual
  "Ships From" SKU property with `ali_item.js` before ordering.
- **Index price/quantity maps by `skuIdStr`, never `skuId`.** They disagree on some listings
  (`skuId` ...784 vs `skuIdStr` "...783"); using `skuId` silently yields `undefined`.
- **Bundle-named variants hide the spec** ("Bundle 1..5" instead of "222 Degree"). Cross-check
  against a seller who names variants properly.
- **Connector family traps**, all at identical prices in the same dropdown: MHF1/IPX1 (=U.FL)
  vs MHF4/IPX4 do not mate; SMA vs RP-SMA do not mate. Check gender too - VNA ports are SMA
  female, so a "SMAK" pigtail needs a male-male barrel.
- AliExpress product pages are a JS SPA; `WebFetch`/`curl` return only the footer.
- Page data: `window._d_c_.lifeCycleEventList[0].data` -> `SKU.skuPaths`,
  `PRICE.skuIdStrPriceInfoMap`, `QUANTITY_PC.allSkuQuantityView`, `PRODUCT_PROP_PC`.
  Search pages: `window._dida_config_._init_data_.data.data.root.fields.mods.itemList.content`.
- Prices are in the logged-in account's currency and ship-to country, VAT included for EU,
  import charges excluded. Confirm ship-to before quoting.
- Chrome >= 136 refuses remote debugging on the default profile; hence the dedicated one.
- Desktop from ssh: the launcher exports DISPLAY, WAYLAND_DISPLAY, XDG_RUNTIME_DIR, the DBus
  bus and the mutter Xwayland auth file.
- Seller spread for the *identical* variant is enormous (EUR 8.93 vs EUR 18.09 same day).
  Examine 4+ listings.

## 5. eu_search.js vendor status

- **farnell** - working. `lv.farnell.com`, EUR, real MPNs + stock + datasheet links.
  Exact-MPN queries work far better than descriptive ones (search relevance is poor:
  "U.FL-R-SMT coaxial receptacle" returned BNC parts; "U.FL-R-SMT-1" returned Hirose).
- **tme** - PARTIALLY WORKING. Renders and consent dismisses, but rows lazy-load and the
  account defaults to "USD net" even on `/lv/`. Fix: set EUR once in the TME UI (profile
  persists), raise the wait, re-probe selectors (not `tr[data-productid]`).
- **depo** - working (2026-12-15). `online.depo.lv` is a JS app (GraphQL behind `/search/<query>`): web search
  and curl see nothing of its catalogue, so "not found by web search" says nothing about Depo - **always search it
  through the browser** before telling the user a hardware-shop item cannot be had locally (user, 2026-12-15, after
  two web searches came back empty). `./ali-chromium.sh 9223 https://online.depo.lv/` opens it; the script accepts
  the cookie banner itself ("Akceptēt visu"). Rules learned:
  - Query in Latvian, few plain words, the size as `5mm`: "urbis metālam 5mm" works, "urbis metālam 5.0",
    "cilindriskā tapa", "štifts 5", "tērauda stienis 5mm" return nothing; a standard number ("DIN 7") matches
    unrelated goods. Results are not filtered by size: grep the lines for it.
  - Prices EUR with VAT per `gab` (piece) / `iepak` (pack) / `kompl` (set), a quantity price after "un vairāk".
    "Ir pieejams" = in stock at the store in the page header (default Rīga, Krasta iela 36), "Citā veikalā" = only
    in another store.
  - Depo has no precision parts (no dowel pins, no ground rod). Stand-ins it does sell: an HSS drill bit as a
    ground h8 shaft (5 mm Jasper EUR 0.61, https://online.depo.lv/product/78462; measure the shank first).
  - Not part of `--vendor all` (it is a DIY shop, not a component distributor): name it.
- **salidzini** - working (2026-12-15, user: "add to skill to use salidzini.lv"). salidzini.lv is the Latvian price
  comparison over hundreds of .lv shops, the fastener and industrial ones included (skruves24.lv, semikom.lv and
  electrobase.lv with Bossard parts, prof.lv). **Search it first for anything to be bought in Latvia**, before
  single shops and before saying "not sold in Latvia". Rules learned:
  - `node eu_search.js "DIN 6325" --vendor salidzini --max 200 --match "Ø: ?5mm"`: query by the standard number or
    the shops' own wording (user: "DIN 6325 finds alot"); `--match REGEX` keeps the rows wanted (all vendors).
  - Every query word must be in the title: "Cylindrical stud 5mm 30mm" finds the 5 x 30 pin, the same with
    "Ø: 5mm L: 32mm", a Latvian description ("cilindriskā tapa 5mm") or an order code ("B5X32/BN858") finds nothing.
    Try each length as its own query; one page holds ~40 offers, sorted by price.
  - The first rows are paid placements matching loosely (network switches for "DIN 6325"): the script skips them.
    A price of 0,01 EUR with "Noliktavā: 0" is a shop's placeholder, not an offer.
  - Each row: shop | title | delivery days and cost, pickup, stock. Add the delivery to the price.
  - **The price shown is per piece; the minimum order is not shown.** semikom.lv and electrobase.lv (Bossard
    fasteners) sell in lots of 100: the "0,45 EUR" 5 x 30 pin is a 45 EUR order (user 2026-12-15: "thy sell at 100
    items, too expensive", after I quoted it as ~4 EUR for a couple). Open the shop's page and read the minimum
    quantity / pack multiple before quoting; quote the smallest order's total, never the piece price alone.
  - Not part of `--vendor all`: name it.
- **Single Latvian shops checked 2026-12-15 (5 mm axle pin):** gultni.lv (SIA Gultņi, Rīga: bearings, h6 pins and
  INA shafts cut to length; site search `index.php?lang=lv&search_text=`; shafts are named "Vadotne W<d>h6"),
  inoxbolt.lv (DIN 7 / DIN 6325 pins m6, most sizes order-only; 5 mm only up to 16 mm long).
- `node` is not on PATH in tool shells: `~/.nvm/versions/node/v22.14.0/bin/node`.
- Not yet implemented: Mouser, Digi-Key, Reichelt, Distrelec. All have the same shape -
  add a `{url, scrape}` entry to `VENDORS`.
- `dismissConsent` must click **inside `page.evaluate`**. `elementHandle.click()` HANGS
  indefinitely when the button is covered by the overlay - that cost two 2-minute timeouts.

## 6. Reporting

Give the variant name, its own price, and its stock; say which variant a price belongs to.
If a listing's cheapest variant is sold out, say so rather than quoting it.

**Always quote landed cost - item + shipping + EUR 3 line duty - never the item price alone**,
name the EU alternative you compared against, and state whether shipping was counted as
standalone or amortised over an existing order. Group the recommendation by SELLER, since
each extra seller adds a shipping charge. Listing ids churn; include them but expect them
to expire.
