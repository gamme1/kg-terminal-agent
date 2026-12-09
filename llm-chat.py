#!/usr/bin/env python3
"""Simple phone chat site for the Codespaces LLM. Stdlib only.
Run in Codespaces terminal:  python3 llm-chat.py
Then open the forwarded port 8000 link on your phone.
Talks to Ollama at http://127.0.0.1:11434, model qwen2.5:3b.
"""
import json, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8000
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL = "qwen2.5:3b"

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
small{color:#999}
</style></head><body><div id="chat">
<h1>Talk to my AI - qwen2.5:3b</h1>
<small>Slow - CPU only. Short answer 5-10 sec, long answer 20-30 sec. Wait, don't tap Send twice.</small>
<div id="msgs"></div>
<div id="box"><input id="inp" placeholder="Type here..." autocomplete="off">
<button onclick="send()">Send</button></div>
</div><script>
async function send(){
  var inp=document.getElementById('inp'); var t=inp.value.trim(); if(!t) return;
  inp.value='';
  var m=document.getElementById('msgs');
  m.innerHTML+='<div class="msg me"><b>You:</b> '+t.replace(/</g,'&lt;')+'</div>';
  var d=document.createElement('div'); d.className='msg'; d.innerHTML='<b>AI:</b> Thinking... wait, it is slow.';
  m.appendChild(d); window.scrollTo(0,document.body.scrollHeight);
  try{
    var r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:t})});
    var j=await r.json();
    d.innerHTML='<b>AI:</b> '+(j.reply||j.error||'No answer').replace(/</g,'&lt;');
  }catch(e){ d.innerHTML='<b>AI:</b> Error - is Ollama still running? Try again.'; }
  window.scrollTo(0,document.body.scrollHeight);
}
document.getElementById('inp').addEventListener('keydown',function(e){ if(e.key==='Enter') send(); });
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            data = HTML.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        elif self.path == "/health":
            data = b'{"ok": true, "model": "qwen2.5:3b"}'
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        if self.path != "/api/chat":
            self.send_response(404); self.end_headers(); return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            msg = (body.get("message") or "").strip()
            if not msg:
                raise ValueError("empty message")
            req = urllib.request.Request(OLLAMA_URL, data=json.dumps({"model": MODEL, "prompt": msg, "stream": False}).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                out = json.loads(resp.read())
            reply = (out.get("response") or "").strip() or "No answer from AI."
            data = json.dumps({"reply": reply}).encode()
        except Exception as e:
            data = json.dumps({"error": "Ollama error: " + str(e)}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

if __name__ == "__main__":
    print(f"Chat site running on port {PORT} - open the forwarded port 8000 link", flush=True)
    print("Talking to Ollama model:", MODEL, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
