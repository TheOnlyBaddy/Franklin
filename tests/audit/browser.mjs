// Run by hand: node tests/audit/browser.mjs <folder with playwright-core> <port> "<cookie name> <cookie value>" <folder for pictures>
// Opens every page of the website (tests/audit/site.py) in a headless Chrome, on four screen sizes and with many kinds of data.
import { createRequire } from 'node:module';
import { readFileSync, readdirSync } from 'node:fs';

const [, , tools, port, cookie, pictures, only = ''] = process.argv; // only: a pattern such as "^/about phone"
const { chromium } = createRequire(`${tools}/package.json`)('playwright-core');
const base = `http://localhost:${port}`;
const samples = Object.fromEntries(readdirSync('tests/sample_data').map((f) => [f.replace('.json', ''), JSON.parse(readFileSync(`tests/sample_data/${f}`, 'utf8'))]));
const sampleFor = (path) => {
  const name = path.replace('/api/', '');
  if (name === 'members/search') return samples.members_search;
  if (/members\/.+\/case/.test(name)) return samples.case;
  return samples[name];
};
const EVIL = '<img src=x onerror=alert(1)><script>alert(2)</script>"\'><b>x</b>';
const LONG = 'W'.repeat(180);
const change = (value, text, key = '') => {
  if (Array.isArray(value)) return value.map((v) => change(v, text, key));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, change(v, text, k)]));
  if (typeof value !== 'string' || /_at$|^at$|heartbeat|since|until|date|season|state|^role$|^id$/.test(key)) return value;
  if (/url/.test(key)) return text === EVIL ? 'javascript:alert(3)' : value;
  return text;
};
const empty = (value) => {
  if (Array.isArray(value)) return [];
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, empty(v)]));
  return typeof value === 'number' ? 0 : typeof value === 'boolean' || value === null ? value : value;
};
const huge = (value) => {
  if (Array.isArray(value)) return value.map(huge);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, huge(v)]));
  return typeof value === 'number' ? 123456789012 : value;
};
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const modes = {
  real: null,
  samples: (r, p) => json(r, sampleFor(p)),
  empty: (r, p) => json(r, p === '/api/me' ? samples.me : empty(sampleFor(p))),
  unsafe: (r, p) => json(r, change(sampleFor(p), EVIL)),
  long: (r, p) => json(r, change(sampleFor(p), LONG)),
  huge: (r, p) => json(r, huge(sampleFor(p))),
  'error 500': (r) => json(r, { error: 'data-unavailable' }, 500),
  'error 503': (r) => json(r, { error: 'standby' }, 503),
  'error 401': (r) => json(r, { error: 'signed-out' }, 401),
  'not json': (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<h1>tunnel</h1>' }),
  'no connection': (r) => r.abort(),
  slow: (r, p) => new Promise((done) => setTimeout(() => done(json(r, sampleFor(p)).catch(() => {})), 4000)),
};
const sizes = { desktop: [1280, 800], tablet: [768, 1024], phone: [375, 812], small: [320, 568] };
const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
const found = new Map();
const note = (what, where) => found.set(what, [...(found.get(what) ?? []), where]);
let visits = 0;
const [name, value] = cookie.split(' ');

async function visit(size, mode, path, steps) {
  if (!new RegExp(only).test(`${path} ${size} ${mode}`)) return;
  const context = await browser.newContext({ viewport: { width: sizes[size][0], height: sizes[size][1] }, hasTouch: size !== 'desktop', isMobile: size !== 'desktop' });
  await context.addCookies([{ name, value, url: base }]);
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const where = `${path} ${size} ${mode}`;
  const failing = /error|json|connection/.test(mode);
  page.on('dialog', (d) => { note('UNSAFE TEXT RAN AS CODE', where); d.dismiss(); });
  page.on('pageerror', (e) => note(`script error: ${e.message.slice(0, 160)}`, where));
  page.on('console', (m) => { if (m.type() === 'error' && !failing) note(`console: ${m.text().slice(0, 160)}`, where); });
  page.on('requestfailed', (r) => { if (!failing) note(`request failed: ${new URL(r.url()).pathname} ${r.failure()?.errorText}`, where); });
  page.on('request', (r) => { if (!r.url().startsWith(base) && !r.url().startsWith('data:')) note(`request to another site: ${r.url().slice(0, 80)}`, where); });
  if (modes[mode]) await page.route(/\/api\//, (route) => modes[mode](route, new URL(route.request().url()).pathname));
  await page.goto(base + path, { waitUntil: 'load' });
  await settled(page, mode);
  await look(page, where);
  await steps?.(page, where, size, mode);
  visits += 1;
  await context.close();
}

// Waits until the page says it has finished loading, at most 3 seconds.
async function settled(page, mode) {
  await page.waitForTimeout(150);
  if (mode !== 'slow') await page.waitForFunction(() => ![...document.querySelectorAll('[aria-busy="true"]')].some((e) => e.offsetParent), null, { timeout: 3000 }).catch(() => {});
}

async function look(page, where) {
  const seen = await page.evaluate(() => {
    const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    const out = wide > 0 ? [...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1).slice(-1).map((e) => `${e.tagName}.${e.className}`)[0] : '';
    return {
      wide, out,
      bad: [...document.querySelectorAll('main, [data-panel], header')].map((e) => e.innerText).join(' ').match(/undefined|\bNaN\b|\[object|Invalid Date|\bnull\b/)?.[0],
      busy: [...document.querySelectorAll('[aria-busy="true"]')].filter((e) => e.offsetParent).length,
      noName: [...document.querySelectorAll('button, a')].filter((e) => e.offsetParent && !(e.innerText.trim() || e.getAttribute('aria-label') || e.querySelector('img[alt]:not([alt=""])'))).length,
      made: document.querySelectorAll('main img[src="x"], main script').length,
      jsLinks: [...document.querySelectorAll('a')].filter((a) => a.href.startsWith('javascript')).length,
      noAlt: [...document.querySelectorAll('img:not([alt])')].length,
      small: innerWidth < 500 ? [...document.querySelectorAll('button, main a, select, input')].filter((e) => e.offsetParent && !e.closest('.rows') && e.getBoundingClientRect().height < 24).length : 0, // in .rows the whole line is the target
      ids: [...document.querySelectorAll('[id]')].map((e) => e.id).filter((id, i, all) => all.indexOf(id) !== i).join(),
    };
  });
  if (seen.wide > 0) note(`page is wider than the screen (${seen.out})`, `${where} +${seen.wide}px`);
  if (seen.bad) note(`shows "${seen.bad}"`, where);
  if (seen.noName) note('button or link without a name', where);
  if (seen.made || seen.jsLinks) note('UNSAFE TEXT BECAME PART OF THE PAGE', where);
  if (seen.noAlt) note('picture without alt text', where);
  if (seen.small) note(`control lower than 24px on a phone (${seen.small})`, where);
  if (seen.ids) note(`id used twice: ${seen.ids}`, where);
  if (seen.busy && !/slow/.test(where)) note('still loading after 3 seconds', where);
}

async function staff(page, where, size, mode) {
  if (/error (401|403|503)/.test(mode)) {
    if (!page.url().includes('/signin')) note(`${mode} does not go to /signin`, where);
    return;
  }
  for (const part of ['moderation', 'members', 'community', 'franklin', 'overview']) {
    if (size === 'desktop') await page.click(`.sidebar a[href="#${part}"]`);
    else if (await page.locator('#section-menu').isVisible()) await page.selectOption('#section-menu', part);
    else await page.evaluate((p) => { location.hash = p; }, part);
    await settled(page, mode);
    await look(page, `${where} #${part}`);
    if (/error 500|not json|no connection/.test(mode)) {
      const shown = await page.locator(`[data-view="${part}"]`).innerText();
      if (!/try again/i.test(shown)) note('a failed panel has no "Try again"', `${where} #${part}`);
    }
    if (part === 'moderation' && !/error|json|connection|slow/.test(mode)) {
      await page.fill('#case-search', 'a');
      await page.waitForTimeout(400);
      const button = page.locator('#case-finder button').first();
      if (await button.count()) {
        await button.click();
        await page.waitForTimeout(300);
        await look(page, `${where} case file`);
      }
      await page.fill('#case-search', '');
    }
    if (['samples', 'long', 'unsafe'].includes(mode) && ['desktop', 'phone'].includes(size)) await page.screenshot({ path: `${pictures}/${part}-${size}-${mode}.png` });
  }
}

// The card of every rank: by keyboard, mouse or tap, inside the screen, and closed again.
const EXPECTED = { samples: /Unlocks|No new powers/, empty: /can't be loaded/, real: /can't be loaded/ }; // the fake server has no rank roles
async function ranks(page, where, size, mode) {
  await page.evaluate(() => { location.hash = 'ranks'; });
  await page.waitForTimeout(80);
  const card = page.locator('#rank-card');
  const page_size = () => page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight].join());
  const before = await page_size();
  const buttons = await page.locator('#ladder button').all();
  if (buttons.length !== 10) note('not 10 ranks', where);
  for (const [i, button] of buttons.entries()) {
    const at = `${where} rank ${i + 1}`;
    if (size === 'desktop') await button.hover();
    else {
      await page.touchscreen.tap(2, 2); // closes the card, which can cover the next rank
      if (await card.isVisible()) note('a tap outside does not close the rank card', at);
      await button.tap();
    }
    if (!(await card.isVisible())) { note('rank card does not open', at); continue; }
    const text = await card.innerText();
    if (!text.startsWith(await button.locator('strong').innerText())) note('rank card of another rank', at);
    const wanted = EXPECTED[mode] ?? (/error|json|connection/.test(mode) ? EXPECTED.empty : null);
    if (wanted && !wanted.test(text)) note(`rank card says "${text.replace(/\s+/g, ' ')}"`, at);
    if (await card.locator('li').count() > 6) note('rank card has more than 6 lines', at);
    const { x, y, width, height } = await card.boundingBox();
    const [w, h] = await page.evaluate(() => [document.documentElement.clientWidth, innerHeight]);
    if (x < 0 || y < 0 || x + width > w || y + height > h) note('rank card is outside the screen', `${at} ${[x, y, width, height].map(Math.round)}`);
    if (await page_size() !== before) note('rank card changes the size of the page', at);
    if (['samples', 'long', 'unsafe'].includes(mode) && [0, 4, 9].includes(i)) await page.screenshot({ path: `${pictures}/rank${i + 1}-${size}-${mode}.png` });
  }
  await look(page, `${where} #ranks`);
  if (size !== 'desktop') {
    await card.tap();
    if (!(await card.isVisible())) note('a tap on the rank card closes it', where);
    await page.touchscreen.tap(2, 2);
  } else await page.mouse.move(2, 2);
  if (await card.isVisible()) note('rank card stays open', where);
  await buttons[8].focus();
  await page.keyboard.press('Tab');
  if (!(await card.isVisible()) || !(await card.innerText()).startsWith('The King')) note('no rank card with the keyboard', where);
  if (await buttons[9].getAttribute('aria-describedby') !== 'rank-card') note('rank card is not announced', where);
  await page.keyboard.press('Escape');
  if (await card.isVisible()) note('Escape does not close the rank card', where);
}

const jobs = [];
for (const size of Object.keys(sizes)) {
  for (const mode of Object.keys(modes)) {
    jobs.push(() => visit(size, mode, '/about', async (page, where) => {
      if (['samples', 'long'].includes(mode)) await page.screenshot({ path: `${pictures}/about-${size}-${mode}.png`, fullPage: true });
      if (!['huge', 'error 503', 'error 401', 'not json'].includes(mode)) await ranks(page, where, size, mode);
    }));
    jobs.push(() => visit(size, mode, '/staff', staff).catch((e) => note(`the test itself broke: ${e.message.slice(0, 120)}`, `${size} ${mode}`)));
  }
  for (const error of ['', '?error=no-role', '?error=standby', '?error=failed', '?error=cancelled', '?error=%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E']) jobs.push(() => visit(size, 'real', `/signin${error}`));
}
await Promise.all([0, 1].map(async () => { for (let job; (job = jobs.shift());) await job().catch((e) => note(`the test itself broke: ${e.message.slice(0, 200)}`, '')); }));

// Every link
const page = await browser.newPage();
await page.context().addCookies([{ name, value, url: base }]);
for (const path of ['/about', '/signin', '/staff']) {
  await page.goto(base + path);
  await page.waitForTimeout(400);
  for (const href of new Set(await page.$$eval('a[href], link[href], script[src], img[src]', (all) => all.map((e) => e.href || e.src)))) {
    const url = new URL(href);
    if (url.origin !== base) { console.log(`link to another site on ${path}: ${href.slice(0, 100)}`); continue; }
    const answer = await page.request.get(url.href, { maxRedirects: 0 });
    if (answer.status() >= 400) note(`broken link ${href}`, path);
    if (url.hash && url.pathname === path && !(await page.$(`${CSSescape(url.hash)}`)) && !(await page.$(`[data-view="${url.hash.slice(1)}"]`))) note(`link to a missing part ${url.hash}`, path);
  }
}
function CSSescape(hash) { return `[id="${hash.slice(1)}"]`; }
console.log(`${visits} visits`);
for (const [what, places] of found) console.log(`- ${what}: ${places.length}x, e.g. ${[...new Set(places)].slice(0, 6).join(' ; ')}`);
if (!found.size) console.log('no problems found');
await browser.close();
