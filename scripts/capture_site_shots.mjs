// The website's pictures of the app: stills of the real interface, taken from the UI's design build
// (ui/dist/design: the app's own pages, fed by the design simulator's demo data, never a user's),
// in each of the app's nine languages, at 2x. Writes PNGs under .build/site-shots/<site language>/;
// scripts/build_site_shots.py turns them into the WebP files the site serves.
//
//   node ui/build.mjs --target design --clean      (from ui/, when the UI has changed)
//   node scripts/capture_site_shots.mjs [zh-CN,en,…]
//
// Each picture is cut around an element of the page (not at fixed coordinates), so a longer
// translation moves the crop with it. The demo data is Chinese; outside Chinese its place names
// are given in English, as node names and city names usually are. The sidebar shows the version
// the site offers (read from site/index.html) rather than the design build's own.
import { createRequire } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(join(REPO, 'ui', 'package.json'));
const { chromium } = require('playwright-core');

const LANGS = { 'zh-CN': 'zh_CN', en: 'en_US', de: 'de_DE', es: 'es_ES', fr: 'fr_FR', ja: 'ja_JP', ko: 'ko_KR', 'pt-BR': 'pt_BR', ru: 'ru_RU' };
const pick = (process.argv[2] || Object.keys(LANGS).join(',')).split(',').filter(l => LANGS[l]);
const OUT = join(REPO, '.build', 'site-shots');
const DESIGN = pathToFileURL(join(REPO, 'ui', 'dist', 'design', 'index.html')).href;
const VERSION = (/data-rel="version">(\d+\.\d+\.\d+)</.exec(readFileSync(join(REPO, 'site', 'index.html'), 'utf8')) || [])[1];
if (!VERSION) throw new Error('no version in site/index.html');
const wait = ms => new Promise(r => setTimeout(r, ms));

// what runs in the page before the app: no demo controls, no transitions, English place names
// outside Chinese, and the offered version in the sidebar
function init({ english, version }) {
  const MAP = english ? {
    '香港': 'Hong Kong', '东京': 'Tokyo', '首尔': 'Seoul', '法兰克福': 'Frankfurt', '新加坡': 'Singapore',
    '洛杉矶': 'Los Angeles', '伦敦': 'London', '大阪': 'Osaka', '台北': 'Taipei', '圣何塞': 'San Jose',
    '硅谷': 'San Jose', '悉尼': 'Sydney', '孟买': 'Mumbai',
  } : {};
  MAP['0.1.0'] = version;
  const RE = new RegExp(Object.keys(MAP).map(k => k.replace(/\./g, '\\.')).join('|'), 'g');
  const fix = n => { if (n.nodeType === 3 && n.nodeValue && RE.test(n.nodeValue)) { RE.lastIndex = 0; n.nodeValue = n.nodeValue.replace(RE, m => MAP[m]); } RE.lastIndex = 0; };
  const walk = root => { const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) fix(n); };
  addEventListener('DOMContentLoaded', () => {
    const st = document.createElement('style');
    st.textContent = '#ov-demo,.demo-link{display:none!important}';
    document.head.append(st);
    document.documentElement.classList.add('no-anim');
    walk(document.body);
    new MutationObserver(ms => {
      for (const m of ms) {
        if (m.type === 'characterData') fix(m.target);
        else for (const a of m.addedNodes) { if (a.nodeType === 3) fix(a); else if (a.nodeType === 1) walk(a); }
      }
    }).observe(document.documentElement, { subtree: true, childList: true, characterData: true });
  });
}

const browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--force-color-profile=srgb', '--disable-lcd-text', '--font-render-hinting=none'] });

async function open(code, height, hash) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log(code, 'pageerror', e.message));
  await page.addInitScript(init, { english: code !== 'zh_CN', version: VERSION });
  await page.goto(`${DESIGN}?lang=${code}#${hash}`);
  await wait(3200);
  // the demo starts with a Gateway chosen; the pictures show the plain order
  await page.evaluate(() => T.rt.call('gateway.select', { proxy_name: '' }).catch(() => null));
  await wait(2600);
  return { ctx, page };
}

// the union of the elements' boxes, grown by pad, kept inside the viewport
async function box(page, sels, pad = { x: 16, y: 14 }) {
  const r = await page.evaluate(sels => {
    const rs = sels.map(s => document.querySelector(s)).filter(Boolean).map(e => e.getBoundingClientRect());
    if (!rs.length) return null;
    return { l: Math.min(...rs.map(r => r.left)), t: Math.min(...rs.map(r => r.top)), r: Math.max(...rs.map(r => r.right)), b: Math.max(...rs.map(r => r.bottom)) };
  }, sels);
  if (!r) throw new Error('nothing matches ' + sels.join(', '));
  const vp = page.viewportSize();
  const x = Math.max(0, Math.floor(r.l - pad.x)), y = Math.max(0, Math.floor(r.t - pad.y));
  return { x, y, width: Math.min(vp.width, Math.ceil(r.r + pad.x)) - x, height: Math.min(vp.height, Math.ceil(r.b + pad.y)) - y };
}

async function shot(page, dir, name, clip) {
  await page.screenshot({ path: join(dir, name + '.png'), clip });
  console.log('  ', name, clip ? `${clip.width}x${clip.height}` : 'full');
}

// show only the overlay: everything else unpainted, on white (its own shadow stays)
const ISOLATE = sels => `html,body{background:#fff!important}body *{visibility:hidden!important}${sels.map(s => `${s},${s} *`).join(',')}{visibility:visible!important}`;

async function scrollTo(page, sel) {
  await page.evaluate(sel => {
    const host = document.querySelector('#host');
    const el = document.querySelector(sel);
    if (host && el) host.scrollTop += el.getBoundingClientRect().top - host.getBoundingClientRect().top - 24;
  }, sel);
  await wait(700);
}

for (const lang of pick) {
  const code = LANGS[lang];
  const dir = join(OUT, lang);
  mkdirSync(dir, { recursive: true });
  console.log(lang);

  // the overview, then a way closes and comes back, then the tiers
  {
    const { ctx, page } = await open(code, 800, 'overview');
    await shot(page, dir, 'overview');
    const deck = await box(page, ['.ov-deckcol']);
    await shot(page, dir, 'exit', await box(page, ['#ov-exit']));
    await shot(page, dir, 'guard', await box(page, ['#ov-strip']));
    await page.evaluate(() => T.sim.scenario('fallback'));
    await wait(9500);
    const deckB = await box(page, ['.ov-deckcol']);
    const both = { ...deck, height: Math.max(deck.height, deckB.height) };
    await shot(page, dir, 'deck-b', both);
    await page.evaluate(() => T.sim.scenario('recover'));
    await wait(9500);
    await shot(page, dir, 'deck-a', both);
    // Bastion switched on: the fallback order while its pool refills
    await page.evaluate(() => T.sim.bastion.enable(true));
    await wait(2200);
    await shot(page, dir, 'deck-bastion', await box(page, ['.ov-deckcol']));
    await page.evaluate(() => { location.hash = '#tiers'; });
    await wait(2600);
    // the list ends at its last row: the lowest line of text that gives a latency
    const rows = await page.evaluate(() => {
      const tabs = document.querySelector('#tiers-tab-vanguard');
      const leaves = [...document.querySelectorAll('#pages *')].filter(e => e.offsetParent && e.children.length === 0 && /\d\s*ms\b/.test(e.textContent));
      return leaves.length ? Math.max(...leaves.map(e => e.getBoundingClientRect().bottom)) + 14 : (tabs ? tabs.getBoundingClientRect().bottom + 240 : 360);
    });
    const tabs = await box(page, ['#tiers-tab-vanguard', '#tiers-tab-gateway']);
    await shot(page, dir, 'tiers', { ...tabs, height: Math.min(800 - tabs.y, Math.ceil(rows + 18) - tabs.y) });
    await ctx.close();
  }

  // settings: traffic capture, routing, the latency limit, notices; then the palette and the letter
  {
    const { ctx, page } = await open(code, 1200, 'settings');
    await shot(page, dir, 'capture', await box(page, ['#set-conn .fsec-head', '#set-mode-row']));
    await shot(page, dir, 'routing', await box(page, ['#set-route .fsec-head', '#set-rules-row']));
    await scrollTo(page, '#set-nodes');
    await shot(page, dir, 'latency', await box(page, ['#set-lat-row']));
    await scrollTo(page, '#set-sources-row');
    await shot(page, dir, 'sources', await box(page, ['#set-sources-row']));
    await scrollTo(page, '#set-alerts');
    await shot(page, dir, 'alerts', await box(page, ['#set-alerts']));
    await page.evaluate(() => { location.hash = '#overview'; });
    await wait(2600);
    await page.keyboard.press('Control+k');
    await wait(1400);
    const css = await page.addStyleTag({ content: ISOLATE(['.cmdk-panel']) });
    await wait(200);
    // wide enough that the panel's own shadow fades out inside the picture
    await shot(page, dir, 'palette', await box(page, ['.cmdk-panel'], { x: 72, y: 72 }));
    await css.evaluate(e => e.remove());
    await page.keyboard.press('Escape');
    await wait(900);
    await page.click('#letter-open');
    await wait(3600);
    await page.addStyleTag({ content: ISOLATE(['.letter', '.lt-nav']) });
    await wait(200);
    await shot(page, dir, 'letter', await box(page, ['.letter', '.lt-nav'], { x: 72, y: 64 }));
    await ctx.close();
  }
}
await browser.close();
console.log('done');
