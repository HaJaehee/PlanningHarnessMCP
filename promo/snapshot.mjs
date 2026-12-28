// Clicks through the real approval page and keeps each card's HTML in cards.json.
// Run by capture_cards.py, which serves the page.
import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const globalRoot = execSync('npm root -g').toString().trim();
const { chromium } = createRequire(import.meta.url)(path.join(globalRoot, 'playwright'));
const here = path.dirname(fileURLToPath(import.meta.url));

const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
const page = await browser.newPage({ viewport: { width: 860, height: 1400 }, deviceScaleFactor: 1 });
await page.goto(process.argv[2]);
await page.waitForSelector('.item');
await page.waitForTimeout(400);

const card = (key) => page.evaluate((key) => {
  const node = document.querySelector(`.item[data-key="${key}"]`).cloneNode(true);
  const live = document.querySelector(`.item[data-key="${key}"]`);
  // What a person picked or typed lives in properties, which innerHTML leaves out.
  const from = live.querySelectorAll('input,textarea');
  node.querySelectorAll('input,textarea').forEach((el, i) => {
    if (from[i].checked) el.setAttribute('checked', ''); else el.removeAttribute('checked');
    if (el.tagName === 'TEXTAREA') el.textContent = from[i].value;
    else if (el.type === 'text') el.setAttribute('value', from[i].value);
    if (el.name) el.name = `film-${el.name}`;
    el.removeAttribute('id');
  });
  return node.innerHTML;
}, key);

const out = {};
const keys = await page.$$eval('.item', (els) => els.map((e) => e.dataset.key));
console.log(keys);
if (process.argv[3]) await page.screenshot({ path: process.argv[3], fullPage: true });
out.plan = await card('q-promo-plan');
await page.locator('.item[data-key="q-promo-plan"] input[type=radio]').nth(1).click();
await page.waitForTimeout(150);
out.planB = await card('q-promo-plan');
out.done = await card('q-promo-done');
out.halt = await card('q-promo-halt');
out.run = await card(keys.find((k) => !k.startsWith('q-')));
writeFileSync(path.join(here, 'cards.json'), JSON.stringify(out, null, 1) + '\n');
console.log(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, v.length])));
await browser.close();
