"""從其他電腦用瀏覽器連進來。

工作台和剪輯器本來只聽 127.0.0.1。打開「遠端連線」後，這裡另外開一個有密碼的入口，把通過登入的連線轉給它們：
    本機 8760（工作台）→ 對外 9760；本機 8765（剪輯器）→ 對外 9765，以此類推（+1000）
只接受區域網路和 Tailscale 的位址，不接受外網直接連線。不要在路由器開放這些連接埠。
"""
import gzip
import hashlib
import hmac
import html
import http.client
import http.server
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import string
import threading
import time
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(BASE, "config", "remote.json")
PROJECTS = os.path.join(BASE, "projects")
UPLOADS = os.path.join(BASE, "uploads")
SHIFT, HUB = 1000, 8760
VIDEO = {".mp4", ".mov", ".mkv", ".m4v", ".mts", ".webm", ".avi"}
MEDIA = VIDEO | {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
TAIL = ipaddress.ip_network("100.64.0.0/10")
AGE = 7 * 86400
SESS, FAIL, SRV, LOCK = {}, {}, {}, threading.RLock()
BLOCK = {"/api/remote", "/api/qr", "/api/open_url", "/api/find_files", "/api/update", "/api/pick", "/api/open_folder", "/api/open_output", "/api/open_library", "/api/ai_memes_open", "/api/shortcut", "/api/library",
         "/api/claude_allow", "/api/claude_install", "/api/claude_login", "/api/claude_pick", "/api/incoming", "/api/quit"}          # 會在主電腦開視窗、或只該在主電腦設定的


def conf():
    try:
        with open(CONF, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(c):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    tmp = CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f)
    os.replace(tmp, CONF)


def hashed(pw, salt):
    return hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()


def set_password(pw):
    if len(pw or "") < 8:
        raise ValueError("密碼至少要 8 個字")
    salt = secrets.token_hex(16)
    save({**conf(), "salt": salt, "hash": hashed(pw, salt)})
    SESS.clear()                                             # 換密碼後，其他電腦要重新登入


def allowed_ip(ip):
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return a.is_loopback or a.is_private or a.is_link_local or (a.version == 4 and a in TAIL)


def addresses():
    ips = set()
    try:
        ips |= set(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    for t in ("192.168.0.1", "10.0.0.1", "100.100.100.100"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((t, 9))
            ips.add(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    out = []
    for ip in sorted(ips):
        a = ipaddress.ip_address(ip)
        if a.is_loopback or a.is_link_local or not allowed_ip(ip):
            continue
        out.append({"url": f"http://{ip}:{HUB + SHIFT}/", "kind": "tailscale" if a in TAIL else "lan"})
    return out


def status():
    c = conf()
    return {"on": HUB in SRV, "has_password": bool(c.get("hash")), "urls": addresses() if HUB in SRV else [], "devices": sum(1 for s in SESS.values() if time.time() - s["seen"] < 120)}


# ------------------------------------------------------------------ 開關
def awake(on):
    """開著的時候不讓電腦自動睡眠（螢幕還是可以關）"""
    if os.name != "nt":
        return
    if on and not SRV.get("awake"):
        ev = threading.Event()

        def hold():
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            ev.wait()
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        threading.Thread(target=hold, daemon=True).start()
        SRV["awake"] = ev
    elif not on and SRV.get("awake"):
        SRV.pop("awake").set()


class Srv(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, port):
        self.target = port
        super().__init__(("0.0.0.0", port + SHIFT), Gate)

    def verify_request(self, request, client_address):
        return allowed_ip(client_address[0])


def listen(port):
    """替一個本機連接埠開對外入口（遠端連線有打開時才會做）"""
    with LOCK:
        if port in SRV or (port != HUB and HUB not in SRV):
            return
        s = Srv(port)
        SRV[port] = s
        threading.Thread(target=s.serve_forever, daemon=True).start()


def start(ports=()):
    if not conf().get("hash"):
        raise ValueError("先設定連線密碼")
    try:
        listen(HUB)
    except OSError as e:
        raise ValueError(f"開不了入口（連接埠 {HUB + SHIFT} 被占用）：{e}") from e
    for p in ports:
        try:
            listen(p)
        except OSError:
            pass
    awake(True)
    save({**conf(), "on": True})


def stop(keep=False):
    with LOCK:
        for p in [p for p in SRV if isinstance(p, int)]:
            s = SRV.pop(p)
            s.shutdown()
            s.server_close()
    awake(False)
    SESS.clear()
    if not keep:
        save({**conf(), "on": False})


# ------------------------------------------------------------------ 登入
def try_login(ip, pw):
    """→ (代碼 或 None, 訊息)。同一個位址連錯 5 次要等，越錯等越久"""
    now = time.time()
    with LOCK:
        n, until = FAIL.get(ip, (0, 0))
        if now < until:
            return None, f"錯太多次了，請等 {int(until - now) + 1} 秒再試"
        n += 1
        FAIL[ip] = (n, now + min(3600, 30 * 2 ** (n - 5)) if n >= 5 else 0)      # 先記一次，密碼對了再清掉
        if len(FAIL) > 500:
            FAIL.pop(next(iter(FAIL)))
    c = conf()
    if not c.get("hash") or len(pw) > 200 or not hmac.compare_digest(hashed(pw, c["salt"]), c["hash"]):
        time.sleep(.4)
        return None, "密碼不對"
    with LOCK:
        FAIL.pop(ip, None)
        t = secrets.token_urlsafe(32)
        SESS[t] = {"t": now, "seen": now}
    return t, ""


def session(cookie):
    m = re.search(r"(?:^|;\s*)vai_s=([\w-]{20,})", cookie or "")
    s = SESS.get(m.group(1)) if m else None
    if not s or time.time() - s["t"] > AGE:
        return None
    s["seen"] = time.time()
    return m.group(1)


LOGIN = """<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VideoAI 登入</title>
<style>body{background:#0e1014;color:#e6e9ee;font:16px "Microsoft JhengHei",sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}form{background:#1b1e26;border:1px solid #333947;border-radius:14px;padding:28px;width:320px}h1{font-size:20px;margin:0 0 16px}input{width:100%;box-sizing:border-box;height:44px;background:#0f1013;color:#fff;border:1px solid #3a4152;border-radius:8px;padding:0 12px;font-size:16px}button{width:100%;height:44px;margin-top:12px;border:0;border-radius:8px;background:#ffd400;font-size:16px;font-weight:700;cursor:pointer}p{color:#ffb84d;margin:12px 0 0;font-size:14px}</style>
<form method="post" action="/__r/login"><h1>連線到 VideoAI</h1><input type="password" name="pw" placeholder="連線密碼" autofocus autocomplete="current-password"><button>登入</button>@MSG@</form></html>"""


# ------------------------------------------------------------------ 檔案
def inside(root, *parts):
    p = os.path.realpath(os.path.join(root, *parts))
    r = os.path.realpath(root)
    if p != r and not p.startswith(r + os.sep):
        raise ValueError("位置不對")
    return p


def browse(d):
    """看主電腦上的資料夾，只列資料夾和影片"""
    if not d:
        if os.name != "nt":
            return {"dir": "", "up": None, "dirs": [{"n": "/", "p": "/"}], "files": []}
        ds = [f"{x}:\\" for x in string.ascii_uppercase if os.path.exists(f"{x}:\\")]
        home = os.path.expanduser("~")
        return {"dir": "", "up": None, "dirs": [{"n": n, "p": p} for n, p in (("下載", os.path.join(home, "Downloads")), ("影片", os.path.join(home, "Videos")), ("桌面", os.path.join(home, "Desktop"))) if os.path.isdir(p)] + [{"n": x, "p": x} for x in ds], "files": []}
    d = os.path.abspath(d)
    dirs, files = [], []
    try:
        for e in os.scandir(d):
            try:
                if e.name.startswith((".", "$")):
                    continue
                if e.is_dir():
                    dirs.append({"n": e.name, "p": e.path})
                elif os.path.splitext(e.name)[1].lower() in VIDEO:
                    files.append({"n": e.name, "p": e.path, "mb": round(e.stat().st_size / 1e6)})
            except OSError:
                pass
    except OSError as e:
        raise ValueError("這個資料夾打不開") from e
    up = os.path.dirname(d)
    return {"dir": d, "up": up if up != d else "", "dirs": sorted(dirs, key=lambda x: x["n"].lower())[:800], "files": sorted(files, key=lambda x: x["n"].lower())[:800]}


def where(proj, f):
    """遠端看到的路徑 → 主電腦上的檔案。output 開頭的可能在使用者選的輸出位置；一樣不可以跑出那個資料夾"""
    import studio
    root, f = inside(PROJECTS, proj), str(f or "").replace("\\", "/")
    if root != PROJECTS and (f == "output" or f.startswith("output/")):
        for o in studio.outdirs(root):
            p = inside(o, f[7:])
            if os.path.exists(p):
                return p
    return inside(root, f)


def listing(proj, sub):
    import studio
    if sub == "output" or str(sub).startswith("output/"):
        out = {}
        for o in reversed(studio.outdirs(inside(PROJECTS, proj))):       # 同名的用現在位置的那一個
            for r, _, fs in os.walk(inside(o, sub[7:])):
                for f in fs:
                    p = os.path.join(r, f)
                    k = "output/" + os.path.relpath(p, o).replace("\\", "/")
                    out[k] = {"f": k, "mb": round(os.path.getsize(p) / 1e6, 1), "t": os.path.getmtime(p)}
        return sorted(out.values(), key=lambda x: -x["t"])[:200]
    root = inside(inside(PROJECTS, proj), sub or "")
    out = []
    for r, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x != "work"]
        for f in fs:
            p = os.path.join(r, f)
            out.append({"f": os.path.relpath(p, inside(PROJECTS, proj)).replace("\\", "/"), "mb": round(os.path.getsize(p) / 1e6, 1), "t": os.path.getmtime(p)})
    return sorted(out, key=lambda x: -x["t"])[:200]


def unique(d, name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", os.path.basename(name.replace("\\", "/"))).strip(" .") or "檔案"
    b, e = os.path.splitext(name)
    p, k = os.path.join(d, name), 2
    while os.path.exists(p) or os.path.exists(p + ".part"):
        p, k = os.path.join(d, f"{b}_{k}{e}"), k + 1
    return p


# ------------------------------------------------------------------ 入口
class Gate(http.server.BaseHTTPRequestHandler):
    timeout = 120

    def log_message(self, *a):
        pass

    def out(self, code, body, ct="application/json; charset=utf-8", **h):
        b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode("utf-8")
        if len(b) > 2000 and re.match(r"text/|application/(json|javascript)", ct) and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            b, h = gzip.compress(b, 5), {**h, "Content_Encoding": "gzip"}         # 從外面連進來時少傳八成
        self.send_response(code)
        for k, v in {"Content-Type": ct, "Content-Length": str(len(b)), "Cache-Control": "no-store", "X-Frame-Options": "SAMEORIGIN", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", **{k.replace("_", "-"): v for k, v in h.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.go()

    def do_POST(self):
        self.go()

    def do_HEAD(self):
        self.go()

    def drop(self, n):
        """回錯誤前把小的內容讀完，瀏覽器才收得到訊息"""
        self.close_connection = True
        if 0 < n < 5_000_000:
            self.rfile.read(n)

    def go(self):
        try:
            self.route()
        except (ConnectionError, TimeoutError, socket.timeout):
            self.close_connection = True

    def route(self):
        u = urllib.parse.urlparse(self.path)
        path, q = u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if self.headers.get("Transfer-Encoding") or not self.path.startswith("/"):
            self.close_connection = True
            return self.out(400, {"error": "要求不對"})
        try:
            n = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            return self.out(400, {"error": "要求不對"})
        host = (urllib.parse.urlparse("//" + (self.headers.get("Host") or "")).hostname or "")
        org = self.headers.get("Origin")
        if self.command == "POST" and org and urllib.parse.urlparse(org).hostname != host:      # 別的網站不能借用登入
            self.drop(n)
            return self.out(403, {"error": "來源不對"})
        if path == "/__r/login" and self.command == "POST":
            if n > 2000:
                self.close_connection = True
                return self.out(400, {"error": "要求不對"})
            pw = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace")).get("pw", [""])[0]
            t, msg = try_login(self.client_address[0], pw)
            if t:
                return self.out(303, b"", Location="/", Set_Cookie=f"vai_s={t}; Path=/; HttpOnly; SameSite=Strict; Max-Age={AGE}")
            return self.out(401, LOGIN.replace("@MSG@", f"<p>{html.escape(msg)}</p>"), "text/html; charset=utf-8")
        tok = session(self.headers.get("Cookie"))
        if not tok:
            self.drop(n)
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
                return self.out(401, LOGIN.replace("@MSG@", ""), "text/html; charset=utf-8")
            return self.out(401, {"error": "要重新登入，請重新整理這一頁"})
        if path.startswith("/__r/"):
            try:
                return self.own(path[5:], q, n, tok)
            except (ValueError, KeyError, OSError) as e:
                self.drop(n if self.command == "POST" else 0)
                return self.out(400, {"error": str(e) or "失敗"})
        port = self.server.target
        p = self.path
        if p.startswith("/__hub/"):
            port, p = HUB, "/" + p[7:].lstrip("/")
            path = urllib.parse.urlparse(p).path
        if path.rstrip("/") in BLOCK and not (path == "/api/library" and self.command == "GET") and not (path == "/api/incoming" and self.command == "GET"):
            self.drop(n)
            return self.out(200, {"error": "這個要在主電腦上操作", "ok": False})
        if path == "/api/incoming":
            return self.out(200, {"paths": []})             # 主電腦拖進來的檔案，留給主電腦自己處理
        self.proxy(port, p, path, n, host)

    def proxy(self, port, p, path, n, host):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=900)
        try:
            c.putrequest(self.command, p, skip_host=True, skip_accept_encoding=True)
            c.putheader("Host", f"127.0.0.1:{port}")
            for k in ("Content-Type", "Range", "Accept", "User-Agent", "X-VA-Client", "If-None-Match", "If-Modified-Since"):
                if self.headers.get(k):
                    c.putheader(k, self.headers[k])
            if self.command == "POST":
                c.putheader("Content-Length", str(n))
            c.endheaders()
            try:
                while n > 0:
                    b = self.rfile.read(min(1 << 18, n))
                    if not b:
                        return
                    c.send(b)
                    n -= len(b)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True                 # 後面不收了（例如檔案太大），還是把它的回答送出去
            r = c.getresponse()
        except (ConnectionRefusedError, http.client.HTTPException, OSError):
            c.close()
            return self.out(502, {"error": "剪輯器沒有在執行，請回工作台重新打開"})
        try:
            ct = r.getheader("Content-Type") or ""
            page = path == "/" and "text/html" in ct
            if self.command == "GET" and page or path in ("/api/editor", "/api/projects"):
                b = r.read()
                if page:
                    b = b.replace(b"<head>", b'<head><script src="/__r/remote.js"></script>', 1) if b"<head>" in b else b'<script src="/__r/remote.js"></script>' + b
                else:
                    b = re.sub(rb"http://localhost:(\d+)/", lambda m: f"http://{host}:{int(m.group(1)) + SHIFT}/".encode(), b)
                return self.out(r.status, b, ct)
            if self.command == "GET" and r.status == 200 and re.match(r"text/|application/(json|javascript)", ct) and 2000 < int(r.getheader("Content-Length") or 0) < 5_000_000:
                return self.out(200, r.read(), ct)
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("server", "date", "connection", "transfer-encoding", "access-control-allow-origin"):
                    self.send_header(k, v)
            if r.getheader("Content-Length") is None:
                self.close_connection = True
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(r, self.wfile, 1 << 18)
        finally:
            c.close()

    # ---- 遠端專用
    def own(self, op, q, n, tok):
        if op == "remote.js":
            with open(os.path.join(BASE, "editor", "remote.js"), "rb") as f:
                return self.out(200, f.read(), "text/javascript; charset=utf-8")
        if op == "logout" and self.command == "POST":
            SESS.pop(tok, None)
            return self.out(200, {"ok": True}, Set_Cookie="vai_s=; Path=/; Max-Age=0")
        if op == "browse":
            return self.out(200, browse(q.get("dir", "")))
        if op == "files":
            return self.out(200, {"files": listing(q["proj"], q.get("sub", ""))})
        if op == "dl":
            return self.download(where(q["proj"], q["f"]))
        if op == "up" and self.command == "POST":
            return self.upload(q, n)
        self.out(404, {"error": "沒有這個功能"})

    def upload(self, q, n):
        asset = q.get("to") == "asset"
        ext = os.path.splitext(q["name"])[1].lower()
        if ext not in (MEDIA if asset else VIDEO | {".lrf"}):
            raise ValueError("這種檔案不能用")
        d = inside(inside(PROJECTS, q["proj"]), "素材") if asset else os.path.join(UPLOADS, time.strftime("%Y%m%d"))
        if asset and not os.path.exists(os.path.join(os.path.dirname(d), "job.json")):
            raise ValueError("找不到專案")
        os.makedirs(d, exist_ok=True)
        if shutil.disk_usage(d).free < n + 5e9:
            raise ValueError("主電腦的磁碟空間不夠")
        with LOCK:
            p = unique(d, q["name"])
            open(p + ".part", "wb").close()
        try:
            left = n
            with open(p + ".part", "wb") as f:
                while left > 0:
                    b = self.rfile.read(min(1 << 20, left))
                    if not b:
                        raise ConnectionError("中斷")
                    f.write(b)
                    left -= len(b)
            os.replace(p + ".part", p)
        except BaseException:
            if os.path.exists(p + ".part"):
                os.remove(p + ".part")
            raise
        self.out(200, {"path": p})

    def download(self, p):
        if not os.path.isfile(p):
            raise ValueError("找不到檔案")
        size, a, b = os.path.getsize(p), 0, None
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if m and int(m.group(1)) < size:
            a, b = int(m.group(1)), min(size - 1, int(m.group(2) or size - 1))
        end = size - 1 if b is None else b
        self.send_response(200 if b is None else 206)
        if b is not None:
            self.send_header("Content-Range", f"bytes {a}-{end}/{size}")
        self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(p)))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(a)
            left = end - a + 1
            while left > 0:
                x = f.read(min(1 << 20, left))
                if not x:
                    break
                self.wfile.write(x)
                left -= len(x)
