"""Authenticated LAN HTTP/SSE interface. No tool, shell, VM or Docker endpoints."""
import hmac
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

from .store import encoded


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Lumine2 决策助手</title>
<style>body{font:16px system-ui;max-width:800px;margin:32px auto;padding:0 16px;background:#f6f7f9;color:#202631}input,button,select{font:inherit;padding:9px;margin:4px 0}input{max-width:100%;box-sizing:border-box}#message{width:100%}#plan,#speech{white-space:pre-wrap;background:white;padding:16px;border-radius:8px}#speech p{border-bottom:1px solid #eee;padding-bottom:12px}small{color:#647080}</style>
<h1>Lumine2 决策助手</h1><form id="login"><input id="token" type="password" autocomplete="off" placeholder="访问令牌" required><button>连接</button></form>
<section id="app" hidden><p id="status">正在连接</p><p id="goal"></p><div id="plan"></div><pre id="cognition" style="white-space:pre-wrap"></pre><pre id="workpad" style="white-space:pre-wrap"></pre>
<button id="pause">暂停操作</button> <button id="resume">恢复观察与规划</button> <button id="clear">清除长期约束</button><p id="constraints"></p>
<form id="send"><select id="kind"><option value="instruction">指导</option><option value="chat">交流</option><option value="goal">更换目标</option><option value="constraint">长期约束</option></select><input id="message" maxlength="1000" placeholder="输入指导或消息" required><button>发送</button></form><small id="receipt"></small><div id="speech"></div></section><p id="error"></p>
<script>
let stream; const $=id=>document.getElementById(id); const shown=new Set();
async function api(path,body){let r=await fetch(path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});let d=await r.json();if(!r.ok)throw Error(d.error||'请求失败');return d;}
function speech(text,id){if(!text||shown.has(id))return;shown.add(id);let p=document.createElement('p');p.textContent=text;$('speech').appendChild(p);}
async function state(){let d=await api('/v1/state');$('goal').textContent='目标：'+d.goal;$('constraints').textContent=d.constraints.length?'约束：'+d.constraints.join('；'):'';$('plan').textContent=d.plan?d.plan.text:'自主运行，尚无新指示';$('status').textContent=d.fault?'故障已停机':d.manual_pause?'操作已暂停':'已连接';let c=d.cognition,s=c?.state;$('cognition').textContent=c?['当前认识：'+(s?.situation||'尚未更新'),'当前关注：'+(s?.focus||'尚未更新'),'计划：'+(s?.plan||[]).join('；'),'待确认：'+(s?.unknowns||[]).join('；'),'判断与笔记均为模型记录，尚非独立验证事实。',...c.beliefs.map(n=>'['+n.status+'] '+n.text),'本轮小模型自主思考：'+d.actor_thought_count+' 条'].join('\n'):'';let w=d.workspace?.note;$('workpad').textContent=w?['当前待解问题：'+w.question,'证据摘要：'+w.evidence.join('；'),'待证假设：'+w.hypotheses.join('；'),'发现的矛盾：'+w.contradictions.join('；'),'下一步核实：'+w.next_check].join('\n'):'';}
async function connect(){await state();$('app').hidden=false;$('login').hidden=true;let h=await api('/v1/history?limit=20');h.reverse().forEach(r=>{if(r.status==='accepted')speech(r.result?.decision?.say,r.id)});if(stream)stream.close();stream=new EventSource('/v1/events');stream.addEventListener('speech',e=>{let d=JSON.parse(e.data);speech(d.text,d.round_id)});['snapshot','round_completed','paused','resumed','fault','history_gap'].forEach(k=>stream.addEventListener(k,()=>state().catch(error)));stream.addEventListener('round_started',e=>{let d=JSON.parse(e.data);if(d.message_seqs?.length)$('receipt').textContent='消息已送入第 '+d.round_id+' 轮'});stream.addEventListener('round_completed',e=>{$('receipt').textContent='第 '+JSON.parse(e.data).round_id+' 轮已完成'});stream.onerror=()=>{$('status').textContent='连接中断，正在重连'};}
function error(e){$('error').textContent=e.message;}
$('login').onsubmit=async e=>{e.preventDefault();try{await api('/v1/login',{token:$('token').value});$('token').value='';await connect()}catch(e){error(e)}};
$('send').onsubmit=async e=>{e.preventDefault();try{let id=Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join('-');let d=await api('/v1/messages',{message_id:id,kind:$('kind').value,text:$('message').value});$('message').value='';$('receipt').textContent='已接收，消息 '+d.seq;await state()}catch(e){error(e)}};
$('pause').onclick=()=>api('/v1/pause',{}).then(state).catch(error);$('resume').onclick=()=>api('/v1/resume',{}).then(state).catch(error);
$('clear').onclick=()=>api('/v1/constraints',{values:[]}).then(state).catch(error);
connect().catch(()=>{});
</script></html>"""


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close(); return
        try: super().process_request(request, client_address)
        except BaseException:
            self.slots.release(); raise

    def process_request_thread(self, request, client_address):
        try: super().process_request_thread(request, client_address)
        finally: self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Transport disconnects must not dump request details to stderr.


class PlannerHTTP:
    def __init__(self, harness):
        self.harness = harness
        self.cookie = secrets.token_urlsafe(32)
        self.subscribers = threading.BoundedSemaphore(harness.config.max_subscribers)
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(5)

            def log_message(self, *_):
                pass  # No request lines, query strings or credential bodies.

            def send(self, status, body, content_type="application/json; charset=utf-8", cookie=None):
                data = encoded(body).encode() if content_type.startswith("application/json") else body
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'")
                if cookie: self.send_header("Set-Cookie", cookie)
                self.end_headers(); self.wfile.write(data)

            def authorized(self):
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Bearer ") and hmac.compare_digest(auth[7:], harness.api_token): return True
                try:
                    c = SimpleCookie(self.headers.get("Cookie", ""))
                    return "lumine_session" in c and hmac.compare_digest(c["lumine_session"].value, owner.cookie)
                except Exception:
                    return False

            def origin_ok(self):
                origin = self.headers.get("Origin")
                if not origin: return True
                return urlsplit(origin).netloc == self.headers.get("Host")

            def body(self):
                if self.headers.get("Transfer-Encoding"):
                    raise ValueError("Chunked request bodies are not accepted")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384: raise ValueError("Request body must contain 1..16384 bytes")
                result = json.loads(self.rfile.read(length))
                if not isinstance(result, dict): raise ValueError("JSON object required")
                return result

            def do_POST(self):
                try:
                    if not self.origin_ok(): return self.send(403, {"error": "Cross-origin request rejected"})
                    path = urlsplit(self.path).path
                    if path == "/v1/login":
                        value = self.body().get("token")
                        if not isinstance(value, str) or not hmac.compare_digest(value, harness.api_token):
                            return self.send(401, {"error": "Invalid access token"})
                        return self.send(200, {"ok": True}, cookie=f"lumine_session={owner.cookie}; HttpOnly; SameSite=Strict; Path=/")
                    if not self.authorized(): return self.send(401, {"error": "Authentication required"})
                    value = self.body()
                    if path == "/v1/messages":
                        row = harness.message(value.get("message_id"), value.get("text"), value.get("kind", "instruction"))
                        return self.send(200, row)
                    if path in {"/v1/pause", "/v1/resume"}:
                        harness.pause(path.endswith("pause"))
                        return self.send(200, harness.state())
                    if path == '/v1/constraints':
                        harness.set_constraints(value.get('values'))
                        return self.send(200, harness.state())
                    return self.send(404, {"error": "Unknown endpoint"})
                except (ValueError, TypeError, json.JSONDecodeError):
                    self.send(400, {"error": "Invalid request or inbox/intent limit exceeded"})
                except (BrokenPipeError, ConnectionError, TimeoutError): pass
                except Exception:
                    self.send(503, {"error": "Planner storage unavailable"})

            def do_GET(self):
                try:
                    u = urlsplit(self.path)
                    if u.path == "/": return self.send(200, PAGE.encode(), "text/html; charset=utf-8")
                    if not self.authorized(): return self.send(401, {"error": "Authentication required"})
                    q = parse_qs(u.query)
                    if "token" in q: return self.send(400, {"error": "Credentials in URLs are not supported"})
                    limit = min(100, max(1, int(q.get("limit", ["100"])[0])))
                    if u.path == "/v1/state": return self.send(200, harness.state())
                    if u.path == '/v1/learning': return self.send(200, {'legacy':True,'used_for_decisions':False,'data':harness.store.state('learning_v1', {})})
                    if u.path == "/v1/messages":
                        return self.send(200, harness.store.messages(max(0, int(q.get("after", ["0"])[0])), limit))
                    if u.path == "/v1/history":
                        before = int(q["before"][0]) if "before" in q else None
                        return self.send(200, harness.store.rounds(before, limit))
                    if re.fullmatch(r"/v1/rounds/[0-9]+", u.path):
                        row = harness.store.round(int(u.path.rsplit("/", 1)[1]))
                        return self.send(200 if row else 404, row or {"error": "Round not retained"})
                    if re.fullmatch(r"/v1/artifacts/[0-9a-f]{64}", u.path):
                        with harness.store.lock:
                            path = harness.store.assets / u.path.rsplit("/", 1)[1]
                            if not path.is_file(): return self.send(404, {"error": "Image not retained"})
                            data = path.read_bytes()
                        return self.send(200, data, "image/jpeg")
                    if u.path == "/v1/events": return self.sse(q)
                    self.send(404, {"error": "Unknown endpoint"})
                except (ValueError, TypeError): self.send(400, {"error": "Invalid query"})
                except (BrokenPipeError, ConnectionError, TimeoutError): pass

            def sse(self, query):
                if not owner.subscribers.acquire(blocking=False):
                    return self.send(429, {"error": "Too many subscriptions"})
                try:
                    low, high = harness.store.event_bounds()
                    after = int(self.headers.get("Last-Event-ID", query.get("after", [str(high or 0)])[0]))
                    if after < 0: raise ValueError("Invalid event cursor")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Accel-Buffering", "no")
                    self.end_headers()

                    def frame(kind, payload, event_id=None):
                        identity = f"id: {event_id}\n" if event_id is not None else ""
                        self.wfile.write(f"{identity}event: {kind}\ndata: {encoded(payload)}\n\n".encode()); self.wfile.flush()
                    frame("snapshot", harness.state())
                    if (low and after < low-1) or (high and after > high):
                        frame("history_gap", {"oldest_available": low, "latest_available": high})
                        after = (low or 1)-1
                    heartbeat = time.monotonic()
                    while not harness.closed.is_set():
                        oldest, _ = harness.store.event_bounds()
                        if oldest and after < oldest-1:
                            frame('history_gap', {'oldest_available': oldest})
                            after = oldest-1
                        rows = harness.store.events(after)
                        for row in rows:
                            frame(row["kind"], row["payload"], row["id"]); after = row["id"]
                        if time.monotonic()-heartbeat > 10:
                            self.wfile.write(b": connected\n\n"); self.wfile.flush(); heartbeat = time.monotonic()
                        harness.closed.wait(.25)
                finally:
                    owner.subscribers.release()

        self.server = BoundedHTTPServer((harness.config.host, harness.config.port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, name="planner-http", daemon=True)

    def start(self): self.thread.start()

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)
