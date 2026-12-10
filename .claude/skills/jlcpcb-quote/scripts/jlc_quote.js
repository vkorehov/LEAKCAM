// jlc_quote.js: real JLCPCB Standard PCBA quotes through the user's logged-in Chromium profile (DevTools on :9222,
// best headless: start_headless.sh). Never presses SAVE TO CART, never orders.
//
//   node jlc_quote.js new GERBER.zip BOM.csv CPL.csv QTY OUTDIR [--panel]   full flow from a fresh Gerber upload
//   node jlc_quote.js project PCBFILENO OUTDIR                             re-quote a saved project (its stored qty)
//
// Files must sit under $HOME (the snap Chromium cannot read /tmp). Writes OUTDIR/quote.txt, quote.json (the page's
// own calculation response, newShoppingCart/calculation), net.jsonl (every jlcpcb XHR) and a screenshot per step.
// Lessons (2026-11-16): set PCB qty AFTER switching PCB Assembly on (switching it on caps qty: 1000 -> 125);
// the qty picker is a grid popup; buttons say "Next" (CSS uppercase); the sidebar is fixed (offsetParent null);
// controls need real mouse events; a visible Chromium on Wayland draws no frames while covered -> run headless.
const WebSocket = require(process.env.HOME + '/k230d-hw/LEAKCAM/tools/jlcpcb-cart/node_modules/ws');
const fs = require('fs');
const PORT = process.env.CDP_PORT || 9222;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const [mode, ...args] = process.argv.slice(2);
const panel = args.includes('--panel');
const out = mode === 'new' ? args[4] : args[1];
if (!['new', 'project'].includes(mode) || !out) { console.log('usage: see the header of this file'); process.exit(2); }
fs.mkdirSync(out, {recursive: true});
const net = fs.createWriteStream(out + '/net.jsonl');
const t0 = Date.now(); const log = (...a) => console.log(((Date.now() - t0) / 1000).toFixed(1).padStart(6), ...a);

function attach(target) {
  const ws = new WebSocket(target.webSocketDebuggerUrl, {perMessageDeflate: false, maxPayload: 256 * 1024 * 1024});
  let id = 0; const wait = {}; const hs = [];
  ws.on('message', m => { const d = JSON.parse(m);
    if (d.id && wait[d.id]) { const w = wait[d.id]; delete wait[d.id]; d.error ? w.rej(new Error(JSON.stringify(d.error))) : w.res(d.result); }
    else if (d.method) hs.forEach(h => h(d.method, d.params)); });
  return {ready: new Promise(r => ws.on('open', r)), on: h => hs.push(h), close: () => ws.close(),
    send: (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait[i] = {res, rej}; ws.send(JSON.stringify({id: i, method, params})); })};
}

(async () => {
  const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  let tab = list.find(t => t.type === 'page' && t.url.includes('jlcpcb.com')) || list.find(t => t.type === 'page');
  if (!tab) tab = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, {method: 'PUT'})).json();
  const s = attach(tab); await s.ready;
  for (const d of ['Network', 'Page', 'DOM']) await s.send(d + '.enable', d === 'Network' ? {maxPostDataSize: 1e6} : {});   // no Debugger.enable: the quote page's debugger statements then stop it for good (2026-11-18)
  const reqs = {}; let chooser = null, calc = null;
  s.on(async (m, p) => {
    if (m === 'Network.requestWillBeSent' && ['XHR', 'Fetch'].includes(p.type) && p.request.url.includes('jlcpcb.com'))
      reqs[p.requestId] = {t: Date.now() - t0, method: p.request.method, url: p.request.url, post: p.request.postData};
    if (m === 'Network.loadingFinished' && reqs[p.requestId]) {
      const r = reqs[p.requestId]; delete reqs[p.requestId];
      try { r.body = (await s.send('Network.getResponseBody', {requestId: p.requestId})).body.slice(0, 300000); } catch (e) { r.body = 'ERR'; }
      if (r.url.includes('newShoppingCart/calculation')) calc = r.body;
      net.write(JSON.stringify(r) + '\n');
    }
    if (m === 'Page.fileChooserOpened') chooser = p;
    if (m === 'Page.javascriptDialogOpening') { log('JS dialog:', p.message); s.send('Page.handleJavaScriptDialog', {accept: true}); }
  });

  let step = 0;
  const shot = async name => { try { const r = await Promise.race([s.send('Page.captureScreenshot', {format: 'png'}), sleep(10000).then(() => null)]);
    if (r) fs.writeFileSync(`${out}/${String(++step).padStart(2, '0')}-${name}.png`, Buffer.from(r.data, 'base64')); else log('screenshot timed out: no frames (covered visible window? use start_headless.sh)'); } catch (e) {} };
  const ask = async (expr, ms = 20000) => {
    const r = await Promise.race([s.send('Runtime.evaluate', {expression: expr, returnByValue: true, awaitPromise: true}), sleep(ms).then(() => 'TIMEOUT')]);
    if (r !== 'TIMEOUT') { if (r.exceptionDetails) throw new Error('page exception ' + JSON.stringify(r.exceptionDetails).slice(0, 200)); return r.result.value; }
    log('page not answering: pausing JavaScript for a stack');
    const paused = new Promise(res => s.on((m, p) => { if (m === 'Debugger.paused') res(p); }));
    await s.send('Debugger.enable').catch(() => {}); s.send('Debugger.pause').catch(() => {});   // not awaited: a renderer busy outside JavaScript never answers (2026-11-18)
    const p = await Promise.race([paused, sleep(10000).then(() => null)]);
    if (!p) log('no pause in 10 s: stuck outside JavaScript');
    else p.callFrames.slice(0, 12).forEach(f => log('  at', f.functionName || '(anon)', f.url.slice(-80), f.location.lineNumber + ':' + f.location.columnNumber));
    process.exit(3);
  };
  const text = async (ms) => (await ask('document.body ? document.body.innerText : ""', ms)) || '';
  // the Gerber viewer blocks the page for minutes on a big panel (2026-11-18): wait for answers as long as the step allows
  const until = async (re, ms, what) => { for (const end = Date.now() + ms; Date.now() < end; await sleep(1000)) { const t = await text(Math.max(20000, end - Date.now())); if (re.test(t)) return t; }
    await shot('timeout'); throw new Error('timeout waiting for ' + what); };
  // element whose own text equals LABEL (case-insensitive), visible by layout, last one; real mouse click at its centre
  const findJs = label => `[...document.querySelectorAll('*')].filter(e=>e.getClientRects().length&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().toLowerCase()===${JSON.stringify(label.toLowerCase())})).at(-1)`;
  const clickJs = async js => {
    const r = await ask(`(()=>{const e=(${js}); if(!e) return null; e.scrollIntoView({block:'center'}); const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2]})()`);
    if (!r) return false;
    for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await s.send('Input.dispatchMouseEvent', {type, x: r[0], y: r[1], button: 'left', clickCount: 1});
    await sleep(1000); return true;
  };
  const click = label => clickJs(findJs(label));
  const must = async label => { if (!await click(label)) { await shot('missing'); throw new Error('nothing to click: ' + label); } };
  const panelDialog = async (usePanel = false) => { if (/Unlock Panelization Savings/.test(await text())) { log(usePanel ? 'panel offer -> switch to panel' : 'panel offer -> single boards'); await must(usePanel ? 'Switch to panel & save cost' : 'Continue without Panelization'); await sleep(2500); } };
  const upload = async (label, file) => {
    await s.send('Page.setInterceptFileChooserDialog', {enabled: true}); chooser = null;
    await must(label);
    for (let i = 0; i < 20 && !chooser; i++) await sleep(500);
    if (!chooser) throw new Error('no file chooser after ' + label);
    await s.send('DOM.setFileInputFiles', {backendNodeId: chooser.backendNodeId, files: [file]});
    await s.send('Page.setInterceptFileChooserDialog', {enabled: false});
    log('uploaded', file.split('/').pop());
  };

  if (mode === 'new') {
    const [gerber, bom, cpl, qty] = args;
    await s.send('Page.navigate', {url: 'https://cart.jlcpcb.com/quote'});
    await until(/Add gerber file/i, 60000, 'quote page'); await sleep(2000);
    const doc = await s.send('DOM.getDocument', {depth: -1});
    const {nodeId} = await s.send('DOM.querySelector', {nodeId: doc.root.nodeId, selector: 'input[type=file]'});
    await s.send('DOM.setFileInputFiles', {nodeId, files: [gerber]});
    log('gerber uploading');
    const t = await until(/Detected \d+ layer board of [\d.]+[x×][\d.]+mm/, 300000, 'gerber parsed');
    log(t.match(/Detected \d+ layer board of [\d.]+[x×][\d.]+mm/)[0]);
    await shot('gerber');
    await clickJs(`document.querySelector('#smtQuoteRef .switch-btn')`); await sleep(2500);   // PCB Assembly on first
    await panelDialog();
    for (let tries = 1; ; tries++) {
      await clickJs(`(()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT); let n; while(n=w.nextNode()){ if(n.textContent.trim()==='PCB Qty'){ let r=n.parentElement; for(let k=0;k<6&&r;k++){ const b=[...r.querySelectorAll('*')].find(e=>e.getClientRects().length&&e.children.length<=2&&/^\\d+$/.test(e.textContent.trim())); if(b) return b; r=r.parentElement } } } return null})()`);
      await sleep(1500); await shot('qty-grid');
      await clickJs(`[...document.querySelectorAll('*')].filter(e=>{ if(!e.getClientRects().length||e.children.length||e.textContent.trim()!==${JSON.stringify(String(qty))}) return false; const r=e.getBoundingClientRect(); const h=document.elementFromPoint(r.x+r.width/2, r.y+r.height/2); return h&&(h===e||e.contains(h)||h.contains(e)); }).at(-1)`);   // the cell really on top (hidden copies exist)
      await sleep(2500); await panelDialog();
      if (new RegExp('PCBA Qty\\s*' + qty + '\\b').test(await text())) break;
      if (tries === 3) { await shot('qty-failed'); throw new Error('PCB qty did not take ' + qty); }
      log('qty not taken, retry');
    }

    await must('OSP'); await sleep(1500);
    const a = await text(); const k = a.indexOf('PCBA Qty');
    log('PCB qty', qty, '|', a.slice(k, k + 40).replace(/\s+/g, ' '));
    if (!new RegExp('PCBA Qty\\s*' + qty + '\\b').test(a)) throw new Error('PCBA qty is not ' + qty + ': ' + a.slice(k, k + 60));
    await shot('pcb');
    await must('Next'); await sleep(3000); await panelDialog(panel);   // panel only here: earlier offers default to 180 boards
    await until(/PCBA Qty:/, 60000, 'board preview');
    await must('Next');
    await until(/Add BOM File/, 60000, 'BOM step');
    await upload('Add BOM File', bom); await sleep(3000);
    await upload('Add CPL File', cpl); await sleep(3000);
    await must('Process BOM & CPL');
  } else {
    await s.send('Page.navigate', {url: `https://cart.jlcpcb.com/smt-order/?pcbFileNo=${args[0]}`});
  }

  const b = await until(/Parts confirmed/, 240000, 'BOM matched'); await sleep(3000);
  const m = b.match(/Total\s*(\d+)\s*parts detected[\s\S]{0,40}?(\d+)\s*Parts confirmed([\s\S]{0,40}?(\d+)\s*parts Inventory shortage)?/);
  if (m) log(`BOM: ${m[1]} detected, ${m[2]} confirmed${m[4] ? ', ' + m[4] + ' short of stock (not placed)' : ''}`);
  await shot('bom');
  // tick every unticked part (user 2026-11-18): JLCPCB unticks parts over warnings that are not real issues (footprint
  // or rotation guesses); a part left unticked is silently not placed and missing from the price
  let ticked = 0;
  for (let i = 0; i < 80; i++) {
    const ok = await clickJs(`[...document.querySelectorAll('tbody input[type=checkbox], tbody .ant-checkbox, tbody [role=checkbox]')].filter(e=>e.getClientRects().length&&!(e.checked||e.classList.contains('ant-checkbox-checked')||e.getAttribute('aria-checked')==='true'||(e.querySelector&&e.querySelector('input:checked')))).at(0)`);
    if (!ok) break; ticked++; await sleep(500);
  }
  log('ticked', ticked, 'unticked parts');
  const b2 = await text(); const m2 = b2.match(/Total\s*(\d+)\s*parts detected[\s\S]{0,40}?(\d+)\s*Parts confirmed/);
  if (m2) log(`BOM after ticking: ${m2[1]} detected, ${m2[2]} confirmed`);
  await shot('bom-ticked');
  await must('Next');
  for (let i = 0; i < 60; i++) {
    await sleep(1500); const t = await text();
    if (/Project has unselected parts/.test(t)) { log('WARNING unselected parts left after ticking -> Do not place (price is missing them)'); await click('Do not place'); }
    if (/cannot render the 3D/.test(t)) await clickJs(`[...document.querySelectorAll('button')].filter(e=>e.getClientRects().length&&e.textContent.trim()==='OK').at(-1)`);
    if (/Mode\s*Top/.test(t) && !/Generating PCB/.test(t)) break;
  }
  await shot('placement');
  await must('Next');
  const q = await until(/Total Price:?\s*\$(?!0\.00)[\d,]+\.\d\d/, 120000, 'quote with prices'); await sleep(2000);
  const sum = (await text()).replace(/[\s\S]*?Charge Details/, 'Charge Details').replace(/SAVE TO CART[\s\S]*/, '').replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n');
  fs.writeFileSync(out + '/quote.txt', sum); if (calc) fs.writeFileSync(out + '/quote.json', calc);
  await shot('quote');
  log('pcbFileNo', (await ask('location.href')).split('pcbFileNo=')[1]);
  log('quote:\n' + sum);
  net.end(); s.close(); process.exit(0);
})().catch(e => { log('ERROR', e.message); process.exit(1); });
