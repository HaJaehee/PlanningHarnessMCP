// Everything it makes goes to out/, except cues.csv, which is source for sound.py.
// node render.mjs                      out/film.mp4, 1920x1080, 60 fps, no sound
// node render.mjs --stills 3,14.2,25   out/stills/*.png at those seconds, to look at
// node render.mjs --blur 1 --from 20 --to 34 --out part.mp4   a quick look at one part
import http from 'node:http';
import { once } from 'node:events';
import { createReadStream, existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { execSync, spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(here);
const outDir = path.join(here, 'out');
mkdirSync(outDir, { recursive: true });
const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`);
  return i < 0 ? fallback : process.argv[i + 1];
};
const { chromium } = createRequire(import.meta.url)(
  path.join(execSync('npm root -g').toString().trim(), 'playwright'));

const types = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript',
  '.json': 'application/json', '.ttf': 'font/ttf', '.woff2': 'font/woff2' };
const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(new URL(req.url, 'http://x').pathname));
  if (!file.startsWith(root) || !existsSync(file)) return res.writeHead(404).end();
  res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream' });
  createReadStream(file).pipe(res);
});
await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
const url = `http://127.0.0.1:${server.address().port}/promo/film.html`;

const exe = '/opt/pw-browsers/chromium';
async function open() {
  const browser = await chromium.launch(existsSync(exe) ? { executablePath: exe } : {});
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on('pageerror', (e) => { console.error(e); process.exitCode = 1; });
  page.on('console', (m) => { if (m.type() === 'error') console.error(m.text()); });
  await page.goto(url);
  await page.waitForFunction(() => window.film, null, { timeout: 20000 });
  return { browser, page };
}

const stills = arg('stills');
if (stills) {
  const dir = path.join(outDir, 'stills');
  mkdirSync(dir, { recursive: true });
  const { browser, page } = await open();
  for (const t of stills.split(',').map(Number)) {
    await page.evaluate((t) => window.film.seek(t), t);
    await page.screenshot({ path: path.join(dir, `${t.toFixed(2).padStart(6, '0')}.png`) });
  }
  await browser.close();
} else {
  const fps = Number(arg('fps', 60));
  // Motion blur: each frame is the average of `blur` moments across half its interval,
  // a 180-degree shutter. 1 turns it off, for a quick look.
  const blur = Number(arg('blur', 8));
  const probe = await open();
  const { duration, cues } = await probe.page.evaluate(() =>
    ({ duration: window.film.duration, cues: window.film.cues }));
  await probe.browser.close();
  const first = Math.round(Number(arg('from', 0)) * fps);
  const total = (Math.round(Number(arg('to', duration)) * fps) - first) * blur;

  const out = path.resolve(outDir, arg('out', 'film.mp4'));
  const mean = blur > 1 ? `tmix=frames=${blur},select='eq(mod(n,${blur}),${blur - 1})',setpts=N/${fps}/TB,` : '';
  const enc = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg',
    '-framerate', String(fps * blur), '-i', '-', '-vf',
    `${mean}scale=in_range=pc:in_color_matrix=bt601:out_range=tv:out_color_matrix=bt709,format=yuv420p`, '-r', String(fps),
    '-c:v', 'libx264', '-preset', arg('preset', 'medium'), '-crf', arg('crf', '16'),
    '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
    '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
  const encoded = once(enc, 'close');

  // Several browsers draw; the shots go to ffmpeg in order, and drawing waits for it.
  let next = 0, sent = 0;
  const ready = new Map(), started = Date.now();
  let feeding = Promise.resolve();
  const feed = () => (feeding = feeding.then(async () => {
    while (ready.has(sent)) {
      const shot = ready.get(sent);
      ready.delete(sent++);
      if (!enc.stdin.write(shot)) await once(enc.stdin, 'drain');
      if (sent % (fps * blur * 5) === 0) console.log(`${sent / (fps * blur)}s of film, ${((Date.now() - started) / 1000).toFixed(0)}s`);
    }
  }));
  await Promise.all(Array.from({ length: Number(arg('workers', 4)) }, async () => {
    const { browser, page } = await open();
    while (next < total) {
      const n = next++;
      const t = (first + Math.floor(n / blur)) / fps + ((n % blur) / blur) * (0.5 / fps);
      await page.evaluate((t) => window.film.seek(t), t);
      ready.set(n, await page.screenshot({ type: 'jpeg', quality: 95 }));
      feed();
      while (ready.size > 240) await new Promise((ok) => setTimeout(ok, 20));
    }
    await browser.close();
  }));
  await feed();
  enc.stdin.end();
  const [code] = await encoded;
  if (code !== 0) process.exitCode = 1;
  // Where a sound would go, for when music and effects are added.
  writeFileSync(path.join(here, 'cues.csv'),
    'seconds,sound,what\n' + cues.map((c) => `${c.t.toFixed(2)},${c.sound},${c.what}`).join('\n') + '\n');
  console.log(out);
}
server.close();
