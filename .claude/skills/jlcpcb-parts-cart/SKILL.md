---
name: jlcpcb-parts-cart
description: Push an LCSC order list (C-number + quantity CSV from find-cheapest-part) into the user's JLCPCB parts cart or the lcsc.com shopping cart automatically, through their own logged-in Chromium over the DevTools protocol; on lcsc.com it also rounds to MOQ and picks "Other suppliers" offers when clearly cheaper. Use when asked to add parts / a BOM to the JLCPCB or LCSC cart, fill the parts cart, or automate those cart pages. Neither site has a public API; the scripts replay the pages' own calls. Scripts live in the LEAKCAM hardware repo (~/k230d-hw/LEAKCAM/tools/jlcpcb-cart). Reference runs 2026-09-15: JLCPCB 57 lines, LCSC 56 lines.
---

# Fill the JLCPCB parts cart or the lcsc.com cart from a CSV

Scripts: `~/k230d-hw/LEAKCAM/tools/jlcpcb-cart/` (committed in the LEAKCAM repo;
`npm i` there once, the only dependency is `puppeteer-core`).

## 1. Run

```
cd ~/k230d-hw/LEAKCAM/tools/jlcpcb-cart
./chromium-debug.sh                 # Chromium on the desktop, DevTools on :9222, profile ~/.config/jlcpcb-chromium
                                    # -> user logs in to jlcpcb.com in that window (once; the profile keeps it)
node add_to_cart.js add ../../JLCPCB_parts_cart.csv --dry-run   # resolve every C-number, touch nothing
node add_to_cart.js add ../../JLCPCB_parts_cart.csv             # add them
node add_to_cart.js cart                                        # list what the cart holds now
node add_to_cart.js lookup C15849                               # raw search hit, for debugging
```

CSV: header line, then `C-number,quantity` per row. `find-cheapest-part` writes
it as `JLCPCB_parts_cart.csv`. Run the dry run first and read it: it prints the
component id and current stock per line, so an out-of-stock or EOL part shows
up before anything is added.

## 2. How it works (and what breaks)

- The parts-search page adds a part with
  `POST /api/overseas-pcb-order/v1/smtComponentShopCart/addSmtComponentGoods`
  `{"goodsType":5,"turnBuy":false,"smtComponentAddCartGoodsVOS":[{"componentCode":"C15849","lcscComponentId":16531,"presaleNumber":7,"presaleType":"stock"}]}`.
  The `lcscComponentId` comes from `POST .../shoppingCart/smtGood/selectSmtComponentList/v2`
  (field `componentId`). The cart is read with `GET .../smtComponentShopCart/querySmtCartGoods?pageSize=100&currentPage=1`
  (max pageSize 100; list under `data.goodsResultVOList`, totals `data.totalSize` / `data.totalPrice`).
- Every call needs the session's `secretkey` and `x-xsrf-token` headers. The
  script does not compute them: it reloads the cart page and copies them from
  the first API request the page fires, then runs `fetch` inside the page so
  cookies match. Nothing is stored on disk.
- The search box opens `jlcpcb.com/parts/componentSearch` in a NEW tab, and the
  post-login cart URL carries `up_spm=Jlcpcb.Login…`. Two earlier versions of
  the script failed on exactly these: listen on all tabs, and test the login
  redirect on the URL pathname only.
- If JLCPCB renames an endpoint, run `node dump_requests.js 240` (logs every
  XHR/fetch from every tab, all bodies), add one part by hand, read the log.
  That is how the calls above were found; guessing paths with curl from the
  shell is blocked by the permission classifier and pointless anyway.
- The `add` endpoint merges repeats of the same C-number into one cart line
  (quantities add up). Re-running `add` therefore doubles quantities; check
  with `cart` first and delete lines in the web UI if needed.
- Chrome >= 136 refuses remote debugging on the default profile; the launcher
  uses a dedicated one. A second `chromium --remote-debugging-port` while the
  normal profile is open only opens a tab there and no port appears.
- Desktop from ssh: the launcher exports DISPLAY=:0, WAYLAND_DISPLAY,
  XDG_RUNTIME_DIR, DBUS session bus and the mutter Xwayland auth file, which
  is what a GNOME Wayland session on this box needs.

## 3. lcsc.com (add_to_lcsc_cart.js)

```
node add_to_lcsc_cart.js add ../../LCSC_parts_cart.csv --dry-run   # ALWAYS first: shows MOQ-rounded qty, price, who sells
node add_to_lcsc_cart.js add ../../LCSC_parts_cart.csv
node add_to_lcsc_cart.js cart
node add_to_lcsc_cart.js info C3010298                              # LCSC own line + every other-supplier offer
```

- Login check: `GET wmsc.lcsc.com/wmsc/login/user/info` (result null = not logged in). No
  special headers; cookies are enough, so the script just runs `fetch` inside an lcsc.com tab.
- LCSC's own line comes from the product page's `__NEXT_DATA__` (productModel, minBuyNumber,
  productPriceList[ladder, usdPrice], isReel, stockNumber). lcsc.com has no open search API;
  the search payloads are encrypted (`{secret}...`). **`isForeignDisplay:false` means the page
  renders but the cart says "This product does not exist"** (C3012377, C7507400); the script
  treats those as not sold. 404 pages = JLCPCB-library-only parts (HKR resistors, Zhengxin
  DSK24 ...): substitute (LCSC_parts_cart.csv holds the LEAKCAM substitutes).
- "Other suppliers" = marketplace offers: `POST ftps/wm/search/third {productCode, from:"detail"}`
  gives vendorCode, productSource ("waldom"), supplyChannelType, minBuyNumber, ladder. The
  search page reaches the same offers via `search/third/catalog {keyword}` (by MPN). Adding one
  posts `cart/add/batch` with `{productMpn: offer title, productModel: MPN, vendorCode,
  productSource, productType: "lc_order", cartSource: "product_list"}` and NO productCode.
- **Reel fee failure (2026-09-15): always send `isReel:false`.** The product data's
  `isReel:true` only says the part comes on tape & reel, but in `cart/add/batch` the
  same flag orders LCSC's continuous-reel service at `reelPrice` (3 USD) PER LINE. The
  first LEAKCAM run copied the flag and produced "LCSC-Reel Fee $135.00" on 45 lines.
  The cart listing shows it per line (`isReel`, `reelPrice`); the fix was to clear the
  cart and re-add. Check `isReel=true on 0/N lines` before handing the cart over.
- Selection: everything is costed at its own MOQ-rounded quantity; an offer wins only if its
  total is <= 80 % of LCSC's own (THIRD_WIN) or LCSC has no sellable line; offers forcing
  >10x the wanted qty AND >5 USD are reels and are skipped (BLM15AG102SN1D moq 10000 = 46 USD).
- MOQ makes LCSC dearer than JLCPCB for single boards: 0402 passives are 100-piece minimum,
  W25N02 is 8 pieces from LCSC (92 USD) but 1 piece from waldom (~9 USD). Stock differs between
  the two sites (BLM15AG102SN1D, S2B-PH-K-S: 0 at LCSC, tens of thousands at JLCPCB).
- The cart listing (`cart/product/index`) shows other-supplier lines without productCode.
  Re-running `add` duplicates lines; check `cart` first.
