# -*- coding: utf-8 -*-
"""Claude 的眼睛：在背景開一個看不見的瀏覽器（電腦本來就有的 Edge 或 Chrome），把網頁畫成圖片。
封面設計（cover_ai.py）用它把 HTML 變成 PNG，照你說的改（edit_ai.py）用它看剪輯器的預覽。
不用另外裝東西：自己講 Chrome DevTools Protocol。"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def browser():
    L = [os.environ.get("VIDEOAI_BROWSER")]
    for b in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        r = os.environ.get(b)
        if r:
            L += [os.path.join(r, "Microsoft", "Edge", "Application", "msedge.exe"), os.path.join(r, "Google", "Chrome", "Application", "chrome.exe")]
    L += [shutil.which(x) for x in ("msedge", "google-chrome", "chromium", "chrome", "chromium-browser")]
    return next((x for x in L if x and os.path.isfile(x)), None)


class WS:
    """只收發文字的 WebSocket，夠用就好"""

    def __init__(self, url):
        host, path = url[5:].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=60)
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        b = b""
        while b"\r\n\r\n" not in b:
            x = self.s.recv(1)
            if not x:
                raise OSError("瀏覽器沒有回應")
            b += x
        if b" 101 " not in b.split(b"\r\n")[0]:
            raise OSError("瀏覽器拒絕連線")

    def _n(self, n):
        b = bytearray()
        while len(b) < n:
            x = self.s.recv(min(1 << 20, n - len(b)))
            if not x:
                raise OSError("瀏覽器關閉了")
            b += x
        return bytes(b)

    def send(self, t):
        d, m = t.encode(), os.urandom(4)
        n = len(d)
        h = b"\x81" + (bytes([128 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n))
        k = (m * (n // 4 + 1))[:n]
        self.s.sendall(h + m + (int.from_bytes(d, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big") if n else h + m)

    def recv(self):
        out = b""
        while True:
            a, b = self._n(2)
            n = b & 127
            if n == 126:
                n = struct.unpack(">H", self._n(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._n(8))[0]
            d = self._n(n)
            op = a & 15
            if op == 8:
                raise OSError("瀏覽器關閉了")
            if op in (9, 10):
                continue
            out += d
            if a & 128:
                return out.decode("utf-8", "replace")


class Eye:
    """with Eye(1920, 1080) as e: e.go(網址); e.js(...); e.shot(檔案)"""

    def __init__(self, w, h, scale=1.0, offline=True):
        self.w, self.h, self.k, self.off, self.i, self.dir = w, h, scale, offline, 0, None

    def __enter__(self):
        x = browser()
        if not x:
            raise RuntimeError("這台電腦找不到 Edge 或 Chrome，裝其中一個就可以用")
        self.dir = tempfile.mkdtemp(prefix="videoai_eye_")
        a = [x, "--headless=new", "--remote-debugging-port=0", "--remote-allow-origins=*", f"--user-data-dir={self.dir}", f"--window-size={self.w},{self.h}", "--hide-scrollbars", "--mute-audio",
             "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-background-networking", "--autoplay-policy=no-user-gesture-required", "--force-color-profile=srgb",
             "--allow-file-access-from-files"]
        if self.off:                                             # 封面的 HTML 是 Claude 寫的：不給它上網
            a.append("--host-resolver-rules=MAP * ~NOTFOUND")
        if os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() == 0:
            a.append("--no-sandbox")
        self.p = subprocess.Popen(a + ["about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=NOWIN)
        try:
            f, t0 = os.path.join(self.dir, "DevToolsActivePort"), time.time()
            while True:
                try:
                    port = int(open(f).read().split()[0])
                    break
                except (OSError, ValueError, IndexError):
                    if time.time() - t0 > 40 or self.p.poll() not in (None, 0):
                        raise RuntimeError("背景瀏覽器打不開，請再試一次") from None
                    time.sleep(.1)
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            while True:
                tabs = [t for t in json.load(op.open(f"http://127.0.0.1:{port}/json", timeout=10)) if t.get("type") == "page"]
                if tabs:
                    break
                time.sleep(.1)
            self.ws = WS(tabs[0]["webSocketDebuggerUrl"])
            self.cmd("Page.enable")
            self.cmd("Runtime.enable")
            self.size(self.w, self.h, self.k)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        try:
            self.cmd("Browser.close")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.p.wait(6)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
            else:
                self.p.kill()
        threading.Thread(target=lambda: (time.sleep(1), shutil.rmtree(self.dir, ignore_errors=True)), daemon=True).start()

    def cmd(self, m, **p):
        self.i += 1
        me = self.i
        self.ws.send(json.dumps({"id": me, "method": m, "params": p}))
        while True:
            r = json.loads(self.ws.recv())
            if r.get("id") == me:
                if "error" in r:
                    raise RuntimeError(f"{m}：{r['error'].get('message')}")
                return r.get("result", {})

    def size(self, w, h, k=1.0):
        self.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=k, mobile=False)

    def js(self, code, wait=True):
        r = self.cmd("Runtime.evaluate", expression=code, awaitPromise=wait, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError((d.get("exception") or {}).get("description") or d.get("text") or "網頁程式出錯")
        return r["result"].get("value")

    def go(self, url, until="document.readyState==='complete'", sec=40):
        self.cmd("Page.navigate", url=url)
        t0 = time.time()
        while time.time() - t0 < sec:
            time.sleep(.12)
            try:
                if self.js(f"location.href!=='about:blank'&&!!({until})"):
                    return True
            except RuntimeError:
                pass
        return False

    def shot(self, out, clip=None, q=None):
        p = {"format": "jpeg", "quality": q} if q else {"format": "png"}
        if clip:
            p["clip"] = {**dict(zip(("x", "y", "width", "height"), clip)), "scale": 1}
        d = base64.b64decode(self.cmd("Page.captureScreenshot", captureBeyondViewport=False, **p)["data"])
        with open(out, "wb") as f:
            f.write(d)
        return out


def file_url(p):
    import pathlib
    return pathlib.Path(os.path.abspath(p)).as_uri()


# ------------------------------------------------------------------ Claude 寫的 HTML → 圖片、透明動畫
FONT_CSS = [("超粗黑", "NotoSansTC-Black.otf"), ("粗明", "NotoSerifTC-Black.ttf"), ("饅頭黑", "MantouSans-Regular.ttf"), ("手寫", "Iansui-Regular.ttf"), ("Anton", "Anton-Regular.ttf")]


FONT_SC = {"超粗黑": "NotoSansSC-Black.ttf", "粗明": "NotoSerifSC-Black.ttf", "饅頭黑": "ZCOOLKuaiLe-Regular.ttf", "手寫": "MaShanZheng-Regular.ttf"}      # 簡體版面用，名稱不變，換成有簡體字的字型


def safe_html(body, W, H, bg="#000", sc=False):
    """只留畫面：拿掉程式碼、外部網址；圖片只能用同一個資料夾裡的"""
    import re
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    b = re.sub(r"(?is)<(script|iframe|object|embed|link|base|meta|form)\b.*?(</\1\s*>|>)", "", str(body))
    b = re.sub(r"(?i)\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", b)
    b = re.sub(r"(?i)</?(!doctype[^>]*|html[^>]*|head[^>]*|body[^>]*|title[^>]*)>", "", b)
    b = re.sub(r"(?i)@import[^;]*;", "", b)

    def url(m):
        u = m.group(2).strip()
        ok = u.startswith(("data:image/", "#")) or re.fullmatch(r"(pic/)?[\w\-]+\.(png|jpg|jpeg|webp)", u)
        return m.group(1) + (u if ok else "data:,") + m.group(3)
    b = re.sub(r"(?i)((?:src|href)\s*=\s*[\"'])([^\"']*)([\"'])", url, b)
    b = re.sub(r"(?i)(url\(\s*[\"']?)([^\"')]*)([\"']?\s*\))", url, b)
    face = "".join(f"@font-face{{font-family:'{n}';src:url('{file_url(os.path.join(d, f))}')}}" for n, f in ((n, FONT_SC.get(n, f) if sc else f) for n, f in FONT_CSS) if os.path.exists(os.path.join(d, f)))
    return (f"<!doctype html><html lang=\"{'zh-Hans' if sc else 'zh-Hant'}\"><head><meta charset=\"utf-8\"><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src file: data:; font-src file:; style-src 'unsafe-inline'\">"
            f"<style>{face}*{{box-sizing:border-box}}html,body{{margin:0;padding:0;width:{W}px;height:{H}px;overflow:hidden;background:{bg};font-family:'超粗黑','Microsoft JhengHei',sans-serif}}</style></head><body>{b}</body></html>")


READY = "document.fonts.ready.then(()=>Promise.all([...document.images].map(i=>i.complete?1:new Promise(r=>{i.onload=i.onerror=r})))).then(()=>1)"


def film(html, W, H, sec, out, ff, fps=30, k=1.0, sc=False):
    """CSS 動畫 → 透明 WebM。一格一格停在準確的時間截圖，不會掉格。"""
    d = tempfile.mkdtemp(prefix="videoai_film_")
    try:
        p = os.path.join(d, "a.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(safe_html(html, W, H, "transparent", sc))
        n = max(2, round(sec * fps))
        with Eye(W, H, k) as e:
            e.go(file_url(p))
            e.js(READY)
            e.cmd("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
            if not e.js("document.body.innerText.trim().length||document.querySelector('svg,img,div,span')?1:0"):
                raise RuntimeError("動畫裡沒有東西")
            pr = subprocess.Popen([ff, "-v", "error", "-y", "-f", "image2pipe", "-c:v", "png", "-framerate", str(fps), "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24",
                                   "-row-mt", "1", "-deadline", "realtime", "-cpu-used", "6", "-auto-alt-ref", "0", out], stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
            for i in range(n):
                e.js(f"document.getAnimations().forEach(a=>{{a.pause();a.currentTime={i * 1000 / fps:.2f}}});new Promise(r=>requestAnimationFrame(()=>r(1)))")
                pr.stdin.write(base64.b64decode(e.cmd("Page.captureScreenshot", format="png", optimizeForSpeed=True)["data"]))
            pr.stdin.close()
            err = pr.stderr.read().decode("utf-8", "replace")
            if pr.wait():
                raise RuntimeError("動畫存檔失敗：" + err[-200:])
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)
