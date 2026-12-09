#!/usr/bin/env python3
"""Dolphin Chat Bot Website - with ADVANCED MEMORY.
- Backend: one Playwright Chromium, through relay.py in this VM (or direct in Codespaces).
- Asks Dolphin 24B via fetch('/api/chat') INSIDE the browser - Cloudflare passes there, 200, unlimited.
- ADVANCED MEMORY (3 layers):
  1. Short-term: last 20 messages, saved to memory.json
  2. Long-term facts: auto-extracted from your words (name, age, lives in, likes, etc.), saved to facts.json, shown in the Memory panel
  3. Summary: every 10 turns, Dolphin summarizes the conversation, saved to summary.txt, injected into every next prompt
- Display: only the latest new reply, per turn.
Run in this VM:
  ~/workspace/.venv-recorder/bin/python ~/workspace/dphn-chat-website/server.py
  Open http://127.0.0.1:8000  (or the Codespace forwarded port 8000 link)
Run in Codespaces (no relay needed):
  USE_RELAY=0 python3 server.py
"""
import os, socket, subprocess, sys, time, json, re, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
# NOTE: single-threaded HTTPServer on purpose - Playwright sync API cannot be called from a different thread (greenlet error with ThreadingHTTPServer).
from urllib.parse import urlparse

PORT = int(os.environ.get("PORT", "8000"))
USE_RELAY = os.environ.get("USE_RELAY", "1") == "1"
BASE = "/home/hatch/workspace/siralink-promo/screen-recorder"
RELAY = os.path.join(BASE, "relay.py")
VENV_PY = "/home/hatch/workspace/.venv-recorder/bin/python"
import glob
_chrome_candidates = glob.glob("/home/hatch/.cache/ms-playwright/chromium-*/chrome-linux64/chrome") + glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome")) + glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"))
CHROME = _chrome_candidates[0] if _chrome_candidates else None  # None = let Playwright find its own Chromium
DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(DIR, "memory.json")
FACTS_FILE = os.path.join(DIR, "facts.json")
SUMMARY_FILE = os.path.join(DIR, "summary.txt")

# ---------- memory ----------
def load_json(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default

messages = load_json(MEMORY_FILE, [])  # short-term, last 20
facts = load_json(FACTS_FILE, {})      # long-term facts
summary = ""
if os.path.exists(SUMMARY_FILE):
    summary = open(SUMMARY_FILE).read().strip()

def save_memory():
    json.dump(messages[-20:], open(MEMORY_FILE, "w"), indent=2)
    json.dump(facts, open(FACTS_FILE, "w"), indent=2)
    open(SUMMARY_FILE, "w").write(summary)

def extract_facts(text):
    """Simple rule-based fact extraction - no extra AI call."""
    m = re.search(r"my name is ([A-Za-z]+)", text, re.I)
    if m: facts["name"] = m.group(1)
    m = re.search(r"i am (\d{1,3}) years old", text, re.I)
    if m: facts["age"] = m.group(1)
    m = re.search(r"i live in ([A-Za-z]+)", text, re.I)
    if m: facts["lives_in"] = m.group(1).strip()
    m = re.search(r"i like ([^.,]+)", text, re.I)
    if m: facts.setdefault("likes", []).append(m.group(1).strip())
    if facts.get("likes"):
        facts["likes"] = list(dict.fromkeys(facts["likes"]))[:10]

def build_system_prompt():
    parts = ["You are Dolphin, a helpful uncensored chat assistant. Remember what the user tells you."]
    if facts:
        parts.append("Facts you remember about the user: " + ", ".join(f"{k}: {v}" for k, v in facts.items() if k != "likes") + (f". Likes: {', '.join(facts['likes'])}" if facts.get("likes") else ""))
    if summary:
        parts.append("Conversation summary so far: " + summary)
    return " ".join(parts)

def parse_sse(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"): continue
        payload = line[5:].strip()
        if payload == "[DONE]": continue
        try:
            d = json.loads(payload)
            c = (d["choices"][0].get("delta") or {}).get("content")
            if c: out.append(c)
        except Exception:
            pass
    return "".join(out).strip()

# ---------- browser (started once) ----------
relay_proc = None
page = None
browser = None
pw_ctx = None

def start_browser():
    global relay_proc, page, browser, pw_ctx
    if USE_RELAY:
        relay_proc = subprocess.Popen([VENV_PY, RELAY], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                s = socket.create_connection(("127.0.0.1", 18080), timeout=1); s.close(); break
            except OSError: time.sleep(0.5)
        print("relay up", flush=True)
    from playwright.sync_api import sync_playwright
    pw_ctx = sync_playwright().start()
    launch = dict(headless=True, args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
    if CHROME:
        launch["executable_path"] = CHROME
    if USE_RELAY:
        launch["proxy"] = {"server": "http://127.0.0.1:18080"}
    browser = pw_ctx.chromium.launch(**launch)
    page = browser.new_page()
    page.goto("https://chat.dphn.ai/", wait_until="domcontentloaded", timeout=90000)
    time.sleep(15)
    print("Dolphin page:", page.url, page.title(), flush=True)
    print("cf_clearance:", any(c["name"] == "cf_clearance" for c in page.context.cookies()), flush=True)

def ask_dolphin():
    """Send full memory to Dolphin, return ONLY the latest reply."""
    global summary
    # FIX (2026-12-09): a page left idle >~40s loses its Cloudflare clearance and /api/chat returns 403.
    # Reload the page before every ask to get a fresh clearance, then fetch immediately.
    try:
        page.goto("https://chat.dphn.ai/", wait_until="domcontentloaded", timeout=90000)
        time.sleep(12)
    except Exception as e:
        print("reload failed:", e, flush=True)
    # NOTE: /api/chat returns 403 for a "system" role message - send facts/summary as a user-role context message instead.
    ctx = build_system_prompt()
    msgs = ([{"role": "user", "content": "Remember this about me: " + ctx}] if facts or summary else []) + messages[-20:]
    raw = page.evaluate("""async (msgs) => {
        const res = await fetch('/api/chat', {
            method: 'POST',
            headers: {'content-type': 'application/json', 'accept': 'text/event-stream'},
            body: JSON.stringify({messages: msgs, model: 'dolphinserver:24B', template: 'logical'})
        });
        return {status: res.status, text: await res.text()};
    }""", msgs)
    if raw["status"] != 200:
        return f"(API error {raw['status']})"
    reply = parse_sse(raw["text"])
    return reply or "(empty reply)"

def maybe_summarize():
    """Every 10 user turns, summarize the conversation into memory."""
    global summary
    turns = len([m for m in messages if m["role"] == "user"])
    if turns > 0 and turns % 10 == 0:
        try:
            s = page.evaluate("""async (msgs) => {
                const res = await fetch('/api/chat', {
                    method: 'POST',
                    headers: {'content-type': 'application/json', 'accept': 'text/event-stream'},
                    body: JSON.stringify({messages: msgs.concat([{role:'user', content:'Summarize this conversation in 3 short sentences, focusing on facts about the user.'}]), model: 'dolphinserver:24B', template: 'logical'})
                });
                return await res.text();
            }""", messages[-20:])
            summary = parse_sse(s) or summary
            save_memory()
            print("summary updated:", summary[:120], flush=True)
        except Exception as e:
            print("summarize failed:", e, flush=True)

# ---------- HTTP ----------
INDEX = os.path.join(DIR, "index.html")

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            b = open(INDEX, "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/health":
            self._json({"ok": True, "model": "dolphinserver:24B", "memory_messages": len(messages), "facts": facts, "summary": summary})
        elif self.path == "/api/history":
            self._json({"messages": messages, "facts": facts, "summary": summary})
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        global summary
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/chat":
            q = (body.get("message") or "").strip()
            if not q:
                return self._json({"error": "empty"}, 400)
            extract_facts(q)
            messages.append({"role": "user", "content": q})
            reply = ask_dolphin()
            messages.append({"role": "assistant", "content": reply})
            del messages[:-20]
            maybe_summarize()
            save_memory()
            self._json({"reply": reply, "memory_messages": len(messages), "facts": facts, "summary": summary})
        elif self.path == "/api/clear":
            messages.clear(); facts.clear(); summary = ""
            save_memory()
            self._json({"ok": True})
        else:
            self.send_response(404); self.end_headers()

if __name__ == "__main__":
    start_browser()
    print(f"Chat website running on http://127.0.0.1:{PORT}", flush=True)
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
