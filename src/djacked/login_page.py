"""Local login page (127.0.0.1): imports the Spotify login from the user's browser, or takes a pasted sp_dc cookie."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from .spotify import login_from_browser, save_login


LOGIN_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>djacked · log in</title><style>
body{background:#0c0c0c;color:#c6c6c6;font:15px/1.6 ui-monospace,Menlo,Consolas,monospace;display:flex;justify-content:center;padding:48px 16px;margin:0}
main{max-width:640px;width:100%}h1{color:#5fd7af;font-size:20px;margin:0 0 4px}.dim{color:#808080}
.step{border:1px solid #303030;padding:16px 20px;margin:16px 0}.n{color:#5fd7af;font-weight:bold}
button,a.btn{background:#5fd7af;color:#0c0c0c;border:0;padding:10px 16px;font:inherit;font-weight:bold;cursor:pointer;text-decoration:none;display:inline-block;margin-top:8px}
.alt{background:#262626!important;color:#e4e4e4!important}summary{cursor:pointer}
input{width:100%;box-sizing:border-box;background:#141414;color:#e4e4e4;border:1px solid #303030;padding:10px;font:inherit;margin-top:8px}
input:focus{outline:none;border-color:#5fd7af}#msg{margin-top:16px;min-height:1.6em}.ok{color:#5fd7af}.err{color:#ff5f5f}
</style></head><body><main>
<h1>djacked · log in to Spotify</h1>
<div class="dim">Free accounts work. djacked never asks for your password and nothing leaves this computer.</div>
<div class="step"><span class="n">1.</span> Be logged in to Spotify in your browser.<br>
<a class="btn alt" href="https://open.spotify.com" target="_blank" rel="noopener">open spotify</a></div>
<div class="step"><span class="n">2.</span> Let djacked pick up that login from your browser profile
<span class="dim">(Chromium, Chrome, Brave, Firefox, Edge, Vivaldi, Opera)</span>.<br>
<button onclick="send('browser')">import my Spotify login</button></div>
<details class="step"><summary>or paste the cookie by hand</summary>
<div class="dim">F12 → Application (Storage in Firefox) → Cookies → https://open.spotify.com → copy the value of <b>sp_dc</b>.</div>
<input id="cookie" type="password" placeholder="sp_dc cookie" autocomplete="off">
<button class="alt" onclick="send('cookie')">log in</button></details>
<div id="msg"></div></main><script>
async function send(kind){const m=document.getElementById('msg');m.className='dim';m.textContent='checking with spotify…';
const body=kind==='cookie'?'cookie='+encodeURIComponent(document.getElementById('cookie').value):'';
try{const r=await fetch(location.pathname+'/'+kind,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body});
const j=await r.json();m.className=j.ok?'ok':'err';m.textContent=(j.ok?'✔ ':'✘ ')+j.msg;}
catch(e){m.className='err';m.textContent='✘ djacked is not running anymore.';}}
</script></body></html>"""


def start_login_server(on_login):
    """Serve the login page on 127.0.0.1 (random port + secret path, so other sites can't post to it).
    Calls on_login(login) from the server thread when the user logs in. Returns (url, server)."""
    token = secrets.token_urlsafe(16)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != f"/{token}":
                return self.reply(404, b"not found", "text/plain")
            self.reply(200, LOGIN_PAGE.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            if self.path not in (f"/{token}/browser", f"/{token}/cookie"):
                return self.reply(404, b"not found", "text/plain")
            body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)).decode()
            try:
                if self.path.endswith("/browser"):
                    login, browser = login_from_browser()
                    msg = f"Logged in with your {browser} session. You can close this tab and go back to djacked."
                else:
                    login = save_login(parse_qs(body).get("cookie", [""])[0])
                    msg = "Logged in. You can close this tab and go back to djacked."
                ok = True
            except Exception as e:
                ok, msg, login = False, str(e), None
            self.reply(200, json.dumps({"ok": ok, "msg": msg}).encode(), "application/json")
            if login:
                on_login(login)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/{token}", server
