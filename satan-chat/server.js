/**
 * SATAN PURE CHAT WEBSITE - no agent, no system prompt.
 * Raw opensatan.com chat behind a clean phone UI.
 *
 * RUN (Termux):  npm install puppeteer-core && node server.js
 * Then open http://localhost:3000 on the phone.
 * Other people on same Wi-Fi: http://<phone-ip>:3000
 */
const fs = require('fs');
const http = require('http');
const path = require('path');
// Works on Termux (puppeteer-core + phone Chromium) and on
// GitHub Codespaces / normal computers (puppeteer with its own Chrome).
let puppeteer, CHROME;
try {
  puppeteer = require('puppeteer');
  CHROME = puppeteer.executablePath();
} catch (e) {
  puppeteer = require('puppeteer-core');
  const CANDIDATES = [
    '/data/data/com.termux/files/usr/bin/chromium-browser',
    '/data/data/com.termux/files/usr/bin/chromium',
    '/data/data/com.termux/files/usr/bin/google-chrome',
  ];
  CHROME = CANDIDATES.find(p => fs.existsSync(p));
  if (!CHROME) { console.error('Chromium not found. pkg install x11-repo && pkg install chromium'); process.exit(1); }
}

const MODEL = 'gemma-4-26b-a4b-it-uncensored-abliterix-mlx-int5-affine';
const PORT = process.env.PORT || 3000;
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

let page;
async function launchBrain() {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: 'new',
    args: [
      '--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage',
      '--disable-gpu', '--window-size=1280,800',
      '--disable-blink-features=AutomationControlled',
      '--lang=en-US',
    ]
  });
  page = await browser.newPage();
  await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36');
  await page.setViewport({ width: 1280, height: 800 });
  await page.evaluateOnNewDocument(() => {
    Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
    window.chrome = { runtime: {} };
  });
  await page.goto('https://opensatan.com/', { waitUntil: 'domcontentloaded', timeout: 90000 });
  await sleep(5000);
  try {
    await page.evaluate(() => {
      const b = Array.from(document.querySelectorAll('button'))
        .find(x => (x.textContent || '').includes('18+'));
      if (b) b.click();
    });
  } catch (e) {}
  console.log('Satan brain ready.');
}

function parseSSE(text) {
  let reply = '';
  for (const line of text.split('\n')) {
    const t = line.trim();
    if (!t.startsWith('data:')) continue;
    const d = t.slice(5).trim();
    if (!d || d === '[DONE]') continue;
    try {
      const o = JSON.parse(d);
      const c = ((o.choices || [{}])[0].delta || {}).content;
      if (c) reply += c;
    } catch (e) {}
  }
  return reply.trim();
}

// One ask at a time - the site limit is per IP (10/min), pace 7s.
let chain = Promise.resolve();
let lastAskAt = 0;
function enqueue(fn) {
  const run = chain.then(async () => {
    const wait = lastAskAt + 7000 - Date.now();
    if (wait > 0) await sleep(wait);
    lastAskAt = Date.now();
    return fn();
  });
  chain = run.then(() => {}, () => {});
  return run;
}

async function askSatan(messages, mode, attempt) {
  attempt = attempt || 1;
  let raw;
  try {
    raw = await page.evaluate(async (m, model, md) => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 120000);
      try {
        const res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ model, messages: m, stream: true, temperature: 0.7, mode: md, variant: null, clipGap: 0, watchOk: true, roastOk: true, genieWatch: true }),
          signal: controller.signal
        });
        return { status: res.status, text: await res.text() };
      } catch (e) {
        return { status: 0, text: '', error: String(e && e.message || e) };
      } finally { clearTimeout(timer); }
    }, messages, MODEL, mode);
  } catch (e) {
    return { error: 'Ask failed: ' + e.message };
  }
  if (raw.status === 200) {
    const reply = parseSSE(raw.text);
    if (reply) return { reply };
  }
  const waits = [40, 90, 180, 300];
  const waitSec = waits[Math.min(attempt - 1, waits.length - 1)];
  console.log('(blocked ' + raw.status + ' - reload, wait ' + waitSec + 's, retry ' + attempt + ')');
  try {
    await page.goto('https://opensatan.com/', { waitUntil: 'domcontentloaded', timeout: 90000 });
    await sleep(5000);
    await page.evaluate(() => {
      const b = Array.from(document.querySelectorAll('button'))
        .find(x => (x.textContent || '').includes('18+'));
      if (b) b.click();
    });
  } catch (e) { return { error: 'Reload failed: ' + e.message }; }
  await sleep(waitSec * 1000);
  return askSatan(messages, mode, attempt + 1);
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && (req.url === '/' || req.url === '/index.html')) {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    res.end(fs.readFileSync(path.join(__dirname, 'index.html')));
    return;
  }
  if (req.method === 'POST' && req.url === '/api/chat') {
    let body = '';
    req.on('data', d => { body += d; if (body.length > 200000) req.destroy(); });
    req.on('end', async () => {
      try {
        const data = JSON.parse(body);
        const messages = (data.messages || []).slice(-20)
          .filter(m => m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string');
        const mode = data.mode === 'GENIE' ? 'GENIE' : 'SATAN';
        if (!messages.length) throw new Error('no messages');
        const r = await enqueue(() => askSatan(messages, mode));
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify(r));
      } catch (e) {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }
  res.writeHead(404); res.end('not found');
});

(async () => {
  console.log('Launching Satan brain...');
  await launchBrain();
  server.listen(PORT, () => console.log('Satan chat website: http://localhost:' + PORT));
})();
