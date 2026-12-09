#!/usr/bin/env python3
"""Simple phone chat site for the Codespaces LLM, WITH MEMORY. Stdlib only.
Run in Codespaces terminal:  python3 llm-chat.py
Then open the forwarded port 8000 link on your phone.
Talks to Ollama at http://127.0.0.1:11434, model richardyoung/llama-3.2-3b-instruct-abliterated.
Memory: keeps last 20 messages in chat_history.json, sends them with each new message.
"""
import json, os, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8000
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL = "richardyoung/llama-3.2-3b-instruct-abliterated"
HISTORY_FILE = "chat_history.json"
MAX_MESSAGES = 20  # 10 user + 10 AI, keeps it fast on CPU
_lock = threading.Lock()

def load_history():
    try:
        with open(HISTORY_FILE) as f:
            h = json.load(f)
            return h if isinstance(h, list) else []
    except Exception:
        return []

def save_history(h):
    try:
        with open(HISTORY_FILE, "w") as f:
            json.dump(h[-MAX_MESSAGES:], f)
    except Exception:
        pass

HISTORY = load_history()

HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Talk to my AI</title>
<style>
body{font-family:system-ui,sans-serif;background:#111;color:#eee;margin:0;padding:12px}
h1{font-size:20px;margin:4px 0 12px}
#chat{max-width:700px;margin:0 auto}
.msg{background:#222;border-radius:10px;padding:10px;margin:8px 0;white-space:pre-wrap;line-height:1.5}
.me{background:#1a4d2e}
#box{display:flex;gap:8px;position:sticky;bottom:0;background:#111;padding:10px 0}
#inp{flex:1;font-size:18px;padding:12px;border-radius:10px;border:1px solid #444;background:#222;color:#fff}
button{font-size:18px;padding:12px 18px;border-radius:10px;border:0;background:#2ea043;color:#fff}
button.clear{background:#444;font-size:14px;padding:8px 12px}
small{color:#999}
</style></head><body><div id="chat">
<h1>Talk to my AI - richardyoung/llama-3.2-3b-instruct-abliterated</h1>
<small>It remembers this chat. Slow - CPU only. Short answer 5-10 sec, long answer 20-30 sec. Wait, don't tap Send twice.</small>
<button class="clear" onclick="clearMemory()">Clear memory</button>
<div id="msgs"></div>
<div id="box"><input id="inp" placeholder="Type here..." autocomplete="off">
<button onclick="send()">Send</button></div>
</div><script>
function addMsg(who, text, cls){
  var m=document.getElementById('msgs');
  var d=document.createElement('div'); d.className='msg '+cls;
  d.textContent=who+': '+text; m.appendChild(d);
}
async function loadHistory(){
  try{ var r=await fetch('/api/history'); var j=await r.json();
    (j.history||[]).forEach(function(x){ addMsg(x.role==='user'?'You':'AI', x.text, x.role==='user'?'me':''); });
    window.scrollTo(0,document.body.scrollHeight);
  }catch(e){}
}
async function clearMemory(){
  await fetch('/api/clear',{method:'POST'});
  document.getElementById('msgs').innerHTML='';
}
async function send(){
  var inp=document.getElementById('inp'); var t=inp.value.trim(); if(!t) return;
  inp.value=''; addMsg('You', t, 'me');
  var m=document.getElementById('msgs');
  var d=document.createElement('div'); d.className='msg'; d.textContent='AI: Thinking... wait, it is slow.';
  m.appendChild(d); window.scrollTo(0,document.body.scrollHeight);
  try{
    var r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:t})});
    var j=await r.json();
    d.textContent='AI: '+(j.reply||j.error||'No answer');
  }catch(e){ d.textContent='AI: Error - is Ollama still running? Try again.'; }
  window.scrollTo(0,document.body.scrollHeight);
}
document.getElementById('inp').addEventListener('keydown',function(e){ if(e.key==='Enter') send(); });
loadHistory();
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _send_json(self, data):
        b = json.dumps(data).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            data = HTML.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        elif self.path == "/health":
            self._send_json({"ok": True, "model": MODEL, "memory_messages": len(HISTORY)})
        elif self.path == "/api/history":
            with _lock:
                self._send_json({"history": list(HISTORY)})
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        if self.path == "/api/clear":
            with _lock:
                HISTORY.clear(); save_history(HISTORY)
            self._send_json({"ok": True}); return
        if self.path != "/api/chat":
            self.send_response(404); self.end_headers(); return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            msg = (body.get("message") or "").strip()
            if not msg:
                raise ValueError("empty message")
            with _lock:
                hist = list(HISTORY)
            # Build prompt with memory - last 20 messages
            parts = ["You are a helpful AI assistant. Remember what the user told you earlier in this chat and use it when you answer.\n\nConversation so far:"]
            for x in hist[-MAX_MESSAGES:]:
                who = "User" if x.get("role") == "user" else "AI"
                parts.append(f"{who}: {x.get('text','')}")
            parts.append(f"User: {msg}\nAI:")
            prompt = "\n".join(parts)
            req = urllib.request.Request(OLLAMA_URL, data=json.dumps({"model": MODEL, "prompt": prompt, "stream": False}).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                out = json.loads(resp.read())
            reply = (out.get("response") or "").strip() or "No answer from AI."
            with _lock:
                HISTORY.append({"role": "user", "text": msg})
                HISTORY.append({"role": "assistant", "text": reply})
                del HISTORY[:-MAX_MESSAGES]
                save_history(HISTORY)
            self._send_json({"reply": reply})
        except Exception as e:
            self._send_json({"error": "Ollama error: " + str(e)})

if __name__ == "__main__":
    print(f"Chat site with MEMORY running on port {PORT} - model {MODEL}, loaded {len(HISTORY)} old messages", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
