"""VideoAI 工作台 (workbench): one place for every video.
Start:  VideoAI.bat   (or drag video files / a folder onto it)
"""
import glob
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
PROJECTS = os.path.join(BASE, "projects")
sys.path.insert(0, BASE)
import appwin  # noqa: E402
import remote  # noqa: E402
import studio  # noqa: E402

BRANDS = os.path.join(BASE, "brands")
HTML = os.path.join(BASE, "editor", "hub.html")
PY = sys.executable
PORT = 8760
FP = shutil.which("ffprobe")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".mts"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

INCOMING = []            # paths dropped onto VideoAI.bat while the hub was already open
PROCS = {}               # project -> {"rough": Popen, "finish": Popen}
EDITORS = {}             # project -> (Popen, url)

LAUNCHER = """@echo off
title VideoAI
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PATH=%LOCALAPPDATA%\\Microsoft\\WinGet\\Links;%PATH%"
"..\\..\\venv\\Scripts\\python.exe" "..\\..\\{script}" job.json
pause
"""


def safe(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")[:60] or "影片"


def brand_names():
    return sorted(d for d in os.listdir(BRANDS) if os.path.isdir(os.path.join(BRANDS, d)) and not d.startswith("_"))


def expand(paths):
    out = []
    for p in paths:
        p = p.strip().strip('"')
        if os.path.isdir(p):
            out += sorted(f for f in glob.glob(os.path.join(p, "*")) if os.path.splitext(f)[1].lower() in VIDEO_EXT)
        elif os.path.splitext(p)[1].lower() in VIDEO_EXT and os.path.exists(p):
            out.append(p)
    return out


def probe(p):
    try:
        j = json.loads(subprocess.run([FP, "-v", "error", "-show_format", "-show_streams", "-of", "json", p],
                                      capture_output=True, text=True, encoding="utf-8", errors="replace").stdout)
        v = next((s for s in j["streams"] if s.get("codec_type") == "video"), {})
        w, h = v.get("width"), v.get("height")
        if any(round(float(x.get("rotation") or 0)) % 180 for x in v.get("side_data_list") or []):      # 手機的方向寫在旋轉裡，用轉好的寬高
            w, h = h, w
        return {"path": p, "name": os.path.basename(p), "dur": float(j["format"]["duration"]),
                "w": w, "h": h, "size": int(j["format"].get("size", 0)),
                "lrf": any(os.path.exists(os.path.splitext(p)[0] + e) for e in (".LRF", ".lrf"))}
    except Exception:  # noqa: BLE001
        return {"path": p, "name": os.path.basename(p), "dur": 0, "w": 0, "h": 0, "size": 0, "lrf": False}


THUMB_TRIED = set()
SYS = {"t": 0, "v": {}}


def make_thumb(d, clips):
    """small cover picture for the project card (one ffmpeg call, cached in work/thumb.jpg)"""
    work = os.path.join(d, "work")
    src = next((x for x in [os.path.join(work, "proxy_c0.mp4")] + [c.get("path") for c in clips] if x and os.path.exists(x)), None)
    if not src:
        return
    ff = shutil.which("ffmpeg") or "ffmpeg"
    at = min(8.0, (clips[0].get("duration") or 10) * 0.3) if clips else 3
    subprocess.run([ff, "-v", "error", "-y", "-ss", f"{at:.1f}", "-i", src, "-frames:v", "1", "-vf", "scale=-2:240",
                    os.path.join(work, "thumb.jpg")], capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def sys_info():
    if time.time() - SYS["t"] < 20:
        return SYS["v"]
    v = {"ai": False, "vlm": False, "gpu": bool(shutil.which("nvidia-smi"))}
    try:
        sys.path.insert(0, BASE)
        import proofread
        import assets
        v["opus"], v["ai"], v["vlm"] = proofread.big(), proofread.ollama_ok(), assets.vlm_ok()
    except Exception:  # noqa: BLE001
        pass
    SYS.update(t=time.time(), v=v)
    return v


def project_info(name):
    d = os.path.join(PROJECTS, name)
    jp = os.path.join(d, "job.json")
    if not os.path.exists(jp):
        return None
    try:
        job = json.load(open(jp, encoding="utf-8"))
    except (OSError, ValueError):                                # 一支壞掉，不要讓整個清單打不開
        job = {"title": name + "（設定檔壞了）"}
    work, outs = os.path.join(d, "work"), studio.outdirs(d)
    st = {}
    if os.path.exists(os.path.join(work, "status.json")):
        try:
            st = json.load(open(os.path.join(work, "status.json"), encoding="utf-8"))
        except ValueError:
            pass
    p = PROCS.get(name, {})
    rough_running = bool(p.get("rough") and p["rough"].poll() is None)
    finish_running = bool(p.get("finish") and p["finish"].poll() is None)
    has_words = os.path.exists(os.path.join(work, "phrases.json"))
    if rough_running:
        state = "running"
    elif st.get("stage") == "error":
        state = "error"
    elif has_words:
        state = "ready"
    else:
        state = "new"
    clips = []
    if os.path.exists(os.path.join(work, "clips.json")):
        clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    made = [f for o in outs for f in glob.glob(os.path.join(glob.escape(o), "*.mp4")) if not os.path.basename(f).startswith("_")]
    outputs = sorted({os.path.basename(f) for f in made})
    thumb = os.path.join(work, "thumb.jpg")
    if not os.path.exists(thumb) and name not in THUMB_TRIED and (clips or state == "ready"):
        THUMB_TRIED.add(name)
        threading.Thread(target=make_thumb, args=(d, clips), daemon=True).start()
    adir = os.path.join(d, "素材")
    n_assets = sum(len(fs) for _, _, fs in os.walk(adir)) if os.path.isdir(adir) else 0
    miss = None
    rp = os.path.join(work, "asset_report.json")
    if os.path.exists(rp):
        try:
            miss = len(json.load(open(rp, encoding="utf-8")).get("missing") or [])
        except ValueError:
            pass
    finals = [f for f in outputs if f.startswith("成品") and "預覽" not in f]
    import onejob
    final_old = bool(finals) and onejob.edited(work) > max(
        os.path.getmtime(f) for f in made if os.path.basename(f) in finals)
    flog = os.path.join(work, "finish_log.txt")
    return {"name": name, "title": job.get("title") or name, "brand": job.get("brand"),
            "guess": job.get("brand_guess"), "type": job.get("type"), "created": job.get("created", ""),
            "raw_min": round(sum(c["duration"] for c in clips) / 60, 1) if clips else None,
            "state": state, "status": st, "outputs": outputs, "finishing": finish_running,
            "finish_log": open(flog, encoding="utf-8", errors="replace").read()[-400:] if os.path.exists(flog) else "",
            "editor": EDITORS[name][1] if name in EDITORS and EDITORS[name][0].poll() is None else None,
            "mtime": os.path.getmtime(jp), "thumb": os.path.exists(thumb), "assets": n_assets, "missing": miss,
            "final": bool(finals), "final_old": final_old}


def start_rough(name):
    d = os.path.join(PROJECTS, name)
    log = open(os.path.join(d, "work", "roughcut_log.txt"), "w", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    PROCS.setdefault(name, {})["rough"] = subprocess.Popen(
        [PY, os.path.join(BASE, "roughcut.py"), os.path.join(d, "job.json"), "--auto"],
        stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)


def create_project(title, brand, kind, sources, start, mode=None, claude=False, style=None):
    date = time.strftime("%Y%m%d")
    name = "_".join(x for x in (date, safe(brand) if brand else "", safe(title)) if x)
    base, k = name, 2
    while os.path.exists(os.path.join(PROJECTS, name)):
        name, k = f"{base}_{k}", k + 1
    d = os.path.join(PROJECTS, name)
    os.makedirs(os.path.join(d, "work"))
    os.makedirs(os.path.join(d, "output"))
    os.makedirs(os.path.join(d, "素材"))
    job = {"title": title, "brand": brand or None, "type": kind or None, "mode": mode or None, "claude": bool(claude), "style": style or None, "sources": sources,
           "created": time.strftime("%Y-%m-%d %H:%M")}
    json.dump(job, open(os.path.join(d, "job.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for fn, what, script in (("open_editor.bat", "editor", "editor_server.py"),
                             ("export_final.bat", "final export", "finish.py")):
        with open(os.path.join(d, fn), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(LAUNCHER.format(script=script))
    if start:
        start_rough(name)
    return name


def code_files():
    """剪輯器會用到、改了要重開的程式"""
    try:
        s = open(os.path.join(BASE, "editor_server.py"), encoding="utf-8").read()
        return ("roughcut.py", "proofread.py", *re.findall(r'"(\w+\.py)"', re.search(r"CODE_FILES = \((.*?)\)", s).group(1)))
    except (OSError, AttributeError):
        return ("editor_server.py", "roughcut.py", "proofread.py")


# ------------------------------------------------------------------ 管理影片：改名、清空間、刪除
CACHE = ("segs*", "_body*", "_ins*.mp4", "_cardcache", "_card*.png", "_subs.ass", "_new.mp4")      # 刪了會自動重做的


def size(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    n = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                n += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return n


def caches(name):
    return [f for g in CACHE for f in glob.glob(os.path.join(glob.escape(os.path.join(PROJECTS, name, "work")), g))]


def in_use(name):
    import onejob
    return any(q.poll() is None for q in PROCS.get(name, {}).values()) or onejob.busy(os.path.join(PROJECTS, name, "work"))


def manage(b, name):
    op, d = b.get("op"), os.path.join(PROJECTS, name)
    if op == "info":
        return {"size": size(d), "cache": sum(size(f) for f in caches(name))}
    if in_use(name):
        raise ValueError("這支影片正在處理或輸出，等它完成再試")
    if op == "rename":
        t = re.sub(r"\s+", " ", str(b.get("title") or "")).strip()[:80]
        if not t:
            raise ValueError("請輸入名稱")
        jp = os.path.join(d, "job.json")
        job = json.load(open(jp, encoding="utf-8"))
        job["title"] = t
        with open(jp + ".tmp", "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False, indent=1)
        os.replace(jp + ".tmp", jp)
        return {"ok": True}
    if op == "clean":
        n = 0
        for f in caches(name):
            k = size(f)
            shutil.rmtree(f, ignore_errors=True) if os.path.isdir(f) else os.remove(f)
            n += k
        return {"ok": True, "freed": n}
    if op == "trash":                                            # 不真的刪，搬到另一個資料夾，後悔了搬回來就好
        if name in EDITORS and EDITORS[name][0].poll() is None:
            EDITORS[name][0].terminate()
            EDITORS[name][0].wait(10)
            time.sleep(.5)
        EDITORS.pop(name, None)
        t = os.path.join(PROJECTS, "_已刪除")
        os.makedirs(t, exist_ok=True)
        to = os.path.join(t, name)
        if os.path.exists(to):
            to += time.strftime("_%H%M%S")
        try:
            os.rename(d, to)
        except OSError as e:
            raise ValueError("有檔案正在使用中，請先關掉這支影片的剪輯器和播放中的影片，再試一次") from e
        return {"ok": True, "to": to}
    raise ValueError("不認得的動作")


def open_editor(name):
    if name in EDITORS and EDITORS[name][0].poll() is None:
        started = EDITORS[name][2] if len(EDITORS[name]) > 2 else 0
        newest = max(os.path.getmtime(os.path.join(BASE, f)) for f in
                     code_files()
                     if os.path.exists(os.path.join(BASE, f)))
        if newest <= started:
            return EDITORS[name][1]
        EDITORS[name][0].terminate()         # program was updated -> restart this editor
        time.sleep(0.5)
    d = os.path.join(PROJECTS, name)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.Popen([PY, os.path.join(BASE, "editor_server.py"), os.path.join(d, "job.json"), "--no-browser"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN,
                         text=True, encoding="utf-8", errors="replace")
    url = None
    t0 = time.time()
    while time.time() - t0 < 30:
        line = p.stdout.readline()
        if not line:
            break
        m = re.search(r"(http://localhost:\d+/)", line)
        if m:
            url = m.group(1)
            break
    if url:
        threading.Thread(target=lambda: [None for _ in p.stdout], daemon=True).start()  # keep the pipe drained
        EDITORS[name] = (p, url, time.time())
        try:
            remote.listen(int(re.search(r":(\d+)/", url).group(1)))
        except OSError as e:
            print("遠端入口沒有開成功：", e, flush=True)
    return url


def start_finish(name):
    d = os.path.join(PROJECTS, name)
    log = open(os.path.join(d, "work", "render_log.txt"), "w", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    PROCS.setdefault(name, {})["finish"] = subprocess.Popen(
        [PY, os.path.join(BASE, "finish.py"), os.path.join(d, "job.json")],
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)


PICKER = r'''
import json, sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw(); r.attributes("-topmost", True)
if sys.argv[1] == "image":
    p = filedialog.askopenfilename(title="選擇 Logo 圖片", filetypes=[("圖片", "*.png *.jpg *.jpeg *.webp")]); out = [p] if p else []
elif sys.argv[1] == "library":
    p = filedialog.askdirectory(title="選擇放音效、音樂、迷因的資料夾"); out = [p] if p else []
elif sys.argv[1] == "folder":
    p = filedialog.askdirectory(title="選擇影片資料夾"); out = [p] if p else []
else:
    out = list(filedialog.askopenfilenames(title="選擇影片", filetypes=[("影片", "*.mp4 *.mov *.mkv *.m4v *.mts *.MP4 *.MOV"), ("全部", "*.*")]))
print(json.dumps(out))
'''


def pick(kind):
    r = subprocess.run([PY, "-c", PICKER, kind], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (r.stderr or "")[-300:]}


def make_shortcut():
    lnk = "桌面\\VideoAI 工作台.lnk"
    target = os.path.join(BASE, "VideoAI.bat")
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\\VideoAI 工作台.lnk');"
          f"$s.TargetPath='{target}';$s.WorkingDirectory='{BASE}';"
          f"$s.IconLocation='%SystemRoot%\\System32\\imageres.dll,18';$s.WindowStyle=7;$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       creationflags=NOWIN)
    return r.returncode == 0, lnk


def new_brand(name, logo):
    """複製範本成新品牌；選了 Logo 就轉成 logo.png"""
    name = safe(name or "").strip()
    if not name or name.startswith("_"):
        raise ValueError("先輸入品牌名稱")
    d = os.path.join(BRANDS, name)
    if os.path.exists(d):
        raise ValueError("已經有這個品牌了")
    im = None
    if logo:
        from PIL import Image
        im = Image.open(logo).convert("RGBA")
    shutil.copytree(os.path.join(BRANDS, "_範本"), d)
    p = os.path.join(d, "brand.json")
    with open(p, encoding="utf-8") as f:
        j = json.load(f)
    j.update(name=name, keywords=[name], people=[])
    with open(p, "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False, indent=2)
    if im:
        im.thumbnail((1600, 1600))
        im.save(os.path.join(d, "logo.png"))
    return name


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Access-Control-Allow-Origin", "*")   # the editor page asks the hub to restart it
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            b = open(HTML, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/projects":
            names = [os.path.basename(os.path.dirname(j)) for j in glob.glob(os.path.join(PROJECTS, "*", "job.json"))]
            items = [x for x in (project_info(n) for n in names) if x]
            items.sort(key=lambda x: -x["mtime"])
            self._json({"projects": items, "brands": brand_names()})
        elif path == "/api/claude":
            import claude_call
            self._json(claude_call.status(fresh="fresh=1" in self.path))
        elif path == "/api/styles":
            import styles
            self._json({"styles": [{k: s[k] for k in ("id", "name", "shape", "when")} for s in styles.load()]})
        elif path == "/api/update":
            import update
            self._json(update.check("force=1" in self.path))
        elif path == "/api/remote":
            self._json(remote.status())
        elif path == "/api/qr":                                  # 手機掃的方塊圖，只畫自己的網址
            u = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("u", [""])[0]
            try:
                import cv2
                if u not in [x["url"] for x in remote.status()["urls"]]:
                    raise ValueError
                b = cv2.imencode(".png", cv2.copyMakeBorder(cv2.QRCodeEncoder.create().encode(u), 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=255))[1].tobytes()
            except Exception:  # noqa: BLE001
                return self.send_error(404)                       # 畫不出來就只顯示網址
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/library":
            p = studio.library_root()
            self._json({"path": p, "ok": os.path.isdir(p)})
        elif path == "/api/sys":
            self._json(sys_info())
        elif path == "/thumb":
            n = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0]
            fp = os.path.realpath(os.path.join(PROJECTS, n, "work", "thumb.jpg"))
            if not fp.startswith(os.path.realpath(PROJECTS)) or not os.path.isfile(fp):
                return self.send_error(404)
            b = open(fp, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "max-age=60")
            self.end_headers()
            self.wfile.write(b)
        elif path == "/app.js":
            b = open(os.path.join(BASE, "editor", "app.js"), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/incoming":
            paths = INCOMING[:]
            INCOMING.clear()
            self._json({"paths": paths})
        elif path == "/report":
            rp = os.path.join(BASE, "learning", "學習報告.md")
            txt = open(rp, encoding="utf-8").read() if os.path.exists(rp) else "還沒有學習紀錄。"
            b = ("<!DOCTYPE html><meta charset='utf-8'><title>學習報告</title><body style='background:#16171b;"
                 "color:#e6e6ea;font:16px/1.8 Microsoft JhengHei,sans-serif;max-width:900px;margin:30px auto;"
                 "padding:0 20px'><pre style='white-space:pre-wrap;font:inherit'>" +
                 txt.replace("&", "&amp;").replace("<", "&lt;") + "</pre>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?")[0]
        b = self._body()
        if path == "/api/incoming":           # from a second VideoAI.bat launch
            INCOMING.extend(b.get("paths", []))
            return self._json({"ok": True})
        if path == "/api/pick":
            r = pick(b.get("kind", "files"))
            return self._json({"paths": r} if isinstance(r, list) else r)
        if path == "/api/open_url":
            if self.headers.get("X-VA") != "1":
                return self._json({"error": "請重新整理工作台"}, 403)
            return self._json(appwin.link(b.get("url"), f"http://localhost:{PORT}"))
        if path == "/api/find_files":             # 拖進工作台的影片：找出原本的位置
            import findfile
            return self._json({"paths": findfile.find((b.get("files") or [])[:200], PROJECTS)})
        if path == "/api/probe":
            files = expand(b.get("paths", []))
            info = [probe(p) for p in files]
            folder = os.path.basename(os.path.dirname(files[0])) if files else ""
            return self._json({"files": info, "suggest_title": folder if folder and not folder.startswith("新增資料夾") and not re.fullmatch(r"\d{8}", folder) else ""})
        if path == "/api/create":
            src = b.get("sources") or []
            if not expand(src):
                return self._json({"error": "沒有可用的影片檔"}, 400)
            name = create_project(b.get("title") or "未命名影片", b.get("brand"), b.get("type"), src, b.get("start"), b.get("mode"), b.get("claude"), b.get("style"))
            return self._json({"ok": True, "name": name})
        if path in ("/api/claude_install", "/api/claude_login", "/api/claude_pick"):
            try:
                import claude_call
                getattr(claude_call, path.rsplit("_", 1)[1])()
                return self._json({"ok": True})
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)})
        if path == "/api/update":                # 開更新視窗，然後把工作台關掉；更新完會自己再打開
            if self.headers.get("X-VA") != "1":
                return self._json({"error": "請重新整理工作台"}, 403)
            import update
            if any(q.poll() is None for v in PROCS.values() for q in v.values()) or update.busy():
                return self._json({"error": "有影片正在粗剪或輸出，等它完成再更新"})
            update.launch()
            self._json({"ok": True})
            threading.Timer(1.0, self.server.shutdown).start()
            return
        if path == "/api/remote":                # 只有主電腦能改（遠端入口會擋掉）
            if self.headers.get("X-VA") != "1":   # 自訂標頭：別的網站沒辦法偷偷打開
                return self._json({"error": "請重新整理工作台"}, 403)
            try:
                if b.get("password"):
                    remote.set_password(b["password"])
                if b.get("on") is True:
                    remote.start([int(re.search(r":(\d+)/", v[1]).group(1)) for v in EDITORS.values() if v[0].poll() is None])
                elif b.get("on") is False:
                    remote.stop()
                return self._json(remote.status())
            except ValueError as e:
                return self._json({"error": str(e)})
        if path == "/api/library":
            try:
                return self._json({"path": studio.set_library(b["path"])})
            except OSError as e:
                return self._json({"error": f"這個位置不能用：{e}"})
        if path == "/api/open_library":
            p = studio.set_library(studio.library_root()) if not os.path.isdir(studio.library_root()) else studio.library_root()
            if hasattr(os, "startfile"):
                os.startfile(p)  # noqa: S606
            return self._json({"ok": True})
        if path == "/api/brand_new":
            try:
                return self._json({"name": new_brand(b.get("name"), b.get("logo"))})
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)})
        if path == "/api/shortcut":
            ok, lnk = make_shortcut()
            return self._json({"ok": ok, "path": lnk})
        name = os.path.basename(str(b.get("name") or ""))
        if not name or not os.path.exists(os.path.join(PROJECTS, name, "job.json")):
            return self._json({"error": "找不到專案"}, 404)
        if path == "/api/manage":
            if self.headers.get("X-VA") != "1":
                return self._json({"error": "請重新整理工作台"}, 403)
            try:
                return self._json(manage(b, name))
            except (ValueError, OSError) as e:
                return self._json({"error": str(e)})
        if path in ("/api/start", "/api/finish") and in_use(name):
            return self._json({"error": "這支影片已經在處理了"})
        if path == "/api/start":
            start_rough(name)
            return self._json({"ok": True})
        if path == "/api/editor":
            if b.get("force") and name in EDITORS and EDITORS[name][0].poll() is None:
                EDITORS[name][0].terminate()
                time.sleep(0.5)
                EDITORS.pop(name, None)
            url = open_editor(name)
            return self._json({"url": url} if url else {"error": "剪輯器啟動失敗"})
        if path == "/api/finish":
            start_finish(name)
            return self._json({"ok": True})
        if path == "/api/open_folder":
            sub = b.get("sub") or ""
            target = os.path.join(PROJECTS, name, sub) if sub != "output" else studio.outdir(os.path.join(PROJECTS, name))
            os.makedirs(target, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(target)  # noqa: S606
            return self._json({"ok": True})
        if path == "/api/brand":
            jp = os.path.join(PROJECTS, name, "job.json")
            job = json.load(open(jp, encoding="utf-8"))
            job["brand"] = b.get("brand") or None
            json.dump(job, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return self._json({"ok": True})
        self.send_error(404)


def hub_running():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/incoming", timeout=1)
        return True
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    dropped = [a for a in sys.argv[1:] if not a.startswith("--")]
    url = f"http://localhost:{PORT}/"
    if hub_running():                 # already open: hand over the dropped files and bring the page up
        if dropped:
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/incoming",
                                         data=json.dumps({"paths": dropped}).encode("utf-8"), method="POST")
            urllib.request.urlopen(req, timeout=3)
        appwin.open_(url)
        sys.exit(0)
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("VideoAI 工作台（請勿關閉，可縮小）")
    except Exception:  # noqa: BLE001
        pass
    try:
        import setup_all
        setup_all.no_freeze()             # 不小心點到這個視窗，工作台才不會整個停住
    except Exception:  # noqa: BLE001
        pass
    if "--shortcut" in sys.argv:
        print(make_shortcut())
    INCOMING.extend(dropped)
    os.makedirs(PROJECTS, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"VideoAI 工作台：{url}\n請保持這個視窗開著（可以縮小），關掉的話工作台和剪輯器都會停止。", flush=True)
    if remote.conf().get("on"):
        try:
            remote.start()
            print("遠端連線已開啟：" + "　".join(x["url"] for x in remote.status()["urls"]), flush=True)
        except (ValueError, OSError) as e:
            print("遠端連線沒有開成功：", e, flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: appwin.open_(url)).start()
    try:
        srv.serve_forever()
    finally:
        remote.stop(keep=True)
        for v in EDITORS.values():
            v[0].terminate()
