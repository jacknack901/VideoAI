"""本機 AI 工具：安裝、啟動、呼叫。全部在自己的電腦跑，不用 Claude 用量，也不用付費 API。

HyperFrames   動畫（hyper.py 的範本）
ComfyUI       一個引擎跑三個模型：Z-Image（圖片）、ACE-Step 1.5（配樂）、MiniMax H3（圖片變影片）
VoiceStudio   配音、修口誤（使用者自己安裝的桌面程式，透過本機 API 呼叫）

python ai_tools.py install hyper|image|music|video     （剪輯器會在背景執行）
"""
import atexit
import base64
import ctypes
import hashlib
import io
import json
import os
import random
import re
import shutil
import string
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

import quick

BASE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(BASE, "config", "ai_tools.json")
WIN = os.name == "nt"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FF = shutil.which("ffmpeg") or "ffmpeg"
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # 本機連線不走代理

COMFY_VER = "0.49.0"
COMFY_ZIP = f"https://github.com/Comfy-Org/ComfyUI/archive/refs/tags/v{COMFY_VER}.zip"
COMFY_PORT = int(os.environ.get("VIDEOAI_COMFY_PORT", "8199"))
COMFY = f"http://127.0.0.1:{COMFY_PORT}"
HF_VER = "0.10.60"
NPM = "https://registry.npmjs.org"
NODE_VER, NPM_VER = "22.24.0", "10.9.4"
VOICE = os.environ.get("VIDEOAI_VOICE_URL", "http://127.0.0.1:3900")
VOICE_PAGE = "https://github.com/debpalash/VoiceStudio/releases"
HUG = "https://huggingface.co/"
_Z, _A, _H = (HUG + x for x in ("Comfy-Org/z_image_turbo/resolve/main/split_files/", "Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/", "Comfy-Org/MiniMax-H3/resolve/main/"))
# 檔案：(放在 models 的哪裡, 網址, 大約 GB)
MODELS = {
    "image": [("diffusion_models/z_image_turbo_bf16.safetensors", _Z + "diffusion_models/z_image_turbo_bf16.safetensors", 11.5),
              ("text_encoders/qwen_3_4b.safetensors", _Z + "text_encoders/qwen_3_4b.safetensors", 7.5),
              ("vae/ae.safetensors", _Z + "vae/ae.safetensors", .33)],
    "music": [("diffusion_models/acestep_v1.5_turbo.safetensors", _A + "diffusion_models/acestep_v1.5_turbo.safetensors", 4.5),
              ("text_encoders/qwen_0.6b_ace15.safetensors", _A + "text_encoders/qwen_0.6b_ace15.safetensors", 1.1),
              ("text_encoders/qwen_1.7b_ace15.safetensors", _A + "text_encoders/qwen_1.7b_ace15.safetensors", 3.5),
              ("vae/ace_1.5_vae.safetensors", _A + "vae/ace_1.5_vae.safetensors", .33)],
    "video": [("diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors", _H + "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors", 19.6),
              ("text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", _H + "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", 14.7),
              ("vae/minimax_h3_video_vae_int8_convrot.safetensors", _H + "vae/minimax_h3_video_vae_int8_convrot.safetensors", 2.7),
              ("vae/minimax_h3_audio_vae_fp32.safetensors", _H + "vae/minimax_h3_audio_vae_fp32.safetensors", .6),
              ("loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", HUG + "lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", 1.9)],
}
COMFY_GB = 9.0          # ComfyUI + PyTorch（CUDA）
INFO = {"hyper": ("HyperFrames 動畫", 1.0), "image": ("Z-Image 圖片", 19.3), "music": ("ACE-Step 配樂", 9.4), "video": ("MiniMax H3 圖片變影片", 39.5)}


# ------------------------------------------------------------------ 設定與狀態
def _read(p, d):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def _write(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    for _ in range(40):
        try:
            return os.replace(tmp, p)
        except PermissionError:
            time.sleep(.05)
    os.replace(tmp, p)


def root():
    return _read(CONF, {}).get("dir") or os.path.join(BASE, "tools")


def set_root(d):
    if running():
        raise ValueError("正在安裝中，裝好或取消後才能換位置")
    d = os.path.abspath(d)
    os.makedirs(d, exist_ok=True)
    _write(CONF, {**_read(CONF, {}), "dir": d})


def drives():
    """能裝工具的磁碟和剩餘空間"""
    out = []
    if WIN:
        for x in string.ascii_uppercase:
            p = x + ":\\"
            if ctypes.windll.kernel32.GetDriveTypeW(p) == 3:          # 固定磁碟
                try:
                    out.append({"dir": os.path.join(BASE, "tools") if BASE.upper().startswith(p) else p + "VideoAI_tools", "name": x + " 槽", "free": shutil.disk_usage(p).free / 1e9})
                except OSError:
                    pass
    else:
        out.append({"dir": os.path.join(BASE, "tools"), "name": "本機", "free": shutil.disk_usage(BASE).free / 1e9})
    return out


def ram_gb():
    if not WIN:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9

    class M(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "avail", "a", "b", "c", "d", "e")]
    m = M()
    m.n = ctypes.sizeof(M)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.total / 1e9


def gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=8, creationflags=NOWIN)
        n, d, m = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        return {"name": n, "driver": d, "vram": round(int(m.split()[0]) / 1024)}
    except Exception:  # noqa: BLE001
        return None


def P(*a):
    return os.path.join(root(), *a)


def status_file():
    return P("status.json")


def running():
    s = _read(status_file(), {})
    return s if s.get("running") and time.time() - s.get("beat", 0) < 25 else None


def comfy_dir():
    return P("ComfyUI")


def comfy_py():
    return P("comfy_venv", "Scripts", "python.exe") if WIN else P("comfy_venv", "bin", "python")


def has_comfy():
    return os.path.exists(P("comfy_ok.txt")) and os.path.exists(comfy_py()) and os.path.exists(os.path.join(comfy_dir(), "main.py"))


def has_model(k):
    return all(os.path.exists(os.path.join(comfy_dir(), "models", *f.split("/"))) for f, _, _ in MODELS[k])


def hyper_cmd():
    """怎麼執行 HyperFrames；沒裝就回傳 None"""
    js = P("hyperframes", "node_modules", "hyperframes", "bin", "hyperframes.mjs")
    node = _read(P("hyperframes", "ok.json"), {}).get("node")
    if not node or not os.path.exists(js) or not (os.path.exists(node) or shutil.which(node)):
        return None
    ffd = os.path.dirname(FF)
    return {"argv": [node, js], "env": {"PATH": os.pathsep.join(x for x in (os.path.dirname(node), ffd, os.environ.get("PATH", "")) if x)}}


def ready(k):
    return bool(hyper_cmd()) if k == "hyper" else has_comfy() and has_model(k)


def status():
    s = _read(status_file(), {})
    r = running()
    return {"tools": {k: {"name": n, "gb": g + (COMFY_GB if k in MODELS and not has_comfy() else 0), "ok": ready(k)} for k, (n, g) in INFO.items()},
            "dir": root(), "drives": quick.cached("drives", drives, 120, 1.5, []), "ram": round(ram_gb()), "gpu": quick.cached("gpu", gpu, 600, 3),
            "job": {"what": s.get("what"), "pct": s.get("pct", 0), "msg": s.get("msg", ""), "running": bool(r)}, "err": "" if r else s.get("err", "")}


# ------------------------------------------------------------------ 安裝（獨立程序，關掉剪輯器也會繼續）
class Stop(Exception):
    pass


class Inst:
    def __init__(self, what):
        self.what, self.s = what, {"what": what, "running": True, "pct": 0, "msg": "準備中…", "err": "", "pid": os.getpid()}
        self.cancel = P("cancel.flag")
        os.makedirs(root(), exist_ok=True)
        if os.path.exists(self.cancel):
            os.remove(self.cancel)
        self.log = open(P("install.log"), "a", encoding="utf-8", errors="replace")
        self.say(0, "準備中…")
        threading.Thread(target=self._beat, daemon=True).start()

    def _beat(self):
        while self.s["running"]:
            time.sleep(5)
            if self.s["running"]:
                self.push()

    def push(self):
        self.s["beat"] = time.time()
        _write(status_file(), self.s)

    def say(self, pct=None, msg=None):
        if os.path.exists(self.cancel):
            raise Stop()
        if pct is not None:
            self.s["pct"] = round(pct, 1)
        if msg and msg != self.s["msg"]:
            self.s["msg"] = msg
            self.log.write(time.strftime("[%m-%d %H:%M:%S] ") + msg + "\n")
            self.log.flush()
        self.push()

    def end(self, err=""):
        self.s.update(running=False, err=err, pct=100 if not err else self.s["pct"], msg="安裝完成" if not err else "")
        self.push()
        self.log.write((err or "完成") + "\n")
        self.log.close()

    def sh(self, cmd, msg, p0, p1, cwd=None, env=None, est=240):
        """執行外部程式；依經過時間估計進度"""
        self.say(p0, msg)
        self.log.write("$ " + " ".join(map(str, cmd)) + "\n")
        self.log.flush()
        t0, p = time.time(), subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT, creationflags=NOWIN)
        while p.poll() is None:
            time.sleep(1)
            try:
                self.say(p0 + (p1 - p0) * (1 - 2.718 ** (-(time.time() - t0) / est)))
            except Stop:
                kill(p)
                raise
        if p.returncode:
            raise RuntimeError(f"{msg.rstrip('…')}失敗（詳細原因在 {P('install.log')}）")

    def get(self, url, out, p0, p1, msg, sha512=None):
        """下載，可續傳；大小不對就不算完成"""
        if os.path.exists(out):
            return self.say(p1)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        part, tries = out + ".part", 0
        self.say(p0, msg)
        while True:
            have = os.path.getsize(part) if os.path.exists(part) else 0
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "VideoAI", **({"Range": f"bytes={have}-"} if have else {})})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if have and r.status != 206:
                        have = 0
                    n = r.headers.get("Content-Length")
                    total = have + int(n) if n else None
                    if total and shutil.disk_usage(os.path.dirname(out)).free < total - have + 1e9:
                        raise OSError(28, "磁碟空間不夠")
                    t0, t1, h0 = time.time(), 0, have
                    with open(part, "ab" if have else "wb") as f:
                        while True:
                            b = r.read(1 << 20)
                            if not b:
                                break
                            f.write(b)
                            have += len(b)
                            if time.time() - t1 > 1:
                                t1 = time.time()
                                sp = (have - h0) / max(.1, t1 - t0) / 1e6
                                self.say(p0 + (p1 - p0) * (have / total if total else .5), f"{msg} {have / 1e9:.1f}{f' / {total / 1e9:.1f}' if total else ''} GB（每秒 {sp:.0f} MB）")
                if total and have != total:
                    raise ConnectionError("下載中斷")
                break
            except urllib.error.HTTPError as e:
                if e.code == 416 and have:                 # 其實已經下載完
                    break
                if e.code in (401, 403, 404) or tries >= 8:
                    raise RuntimeError(f"下載不到檔案（{e.code}）：{url}") from e
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                if getattr(e, "errno", None) == 28 or tries >= 8:
                    raise RuntimeError("磁碟空間不夠，請換一個磁碟安裝" if getattr(e, "errno", None) == 28 else f"網路一直中斷：{e}。再按一次安裝會從斷掉的地方繼續。") from e
            tries += 1
            self.say(None, f"{msg}：連線中斷，重新連線（{tries}）…")
            time.sleep(min(20, 2 ** tries))
        if sha512:
            h = hashlib.sha512()
            with open(part, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            if base64.b64encode(h.digest()).decode() != sha512:
                os.remove(part)
                raise RuntimeError("下載的檔案驗證不符，請再試一次")
        os.replace(part, out)
        self.say(p1)


def kill(p):
    try:
        if WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NOWIN)
        else:
            p.kill()
    except OSError:
        pass


def npm_pkg(I, name, ver, dst, p0, p1, msg):
    meta = json.load(urllib.request.urlopen(f"{NPM}/{name}/{ver}", timeout=60))["dist"]
    tgz = dst + ".tgz"
    I.get(meta["tarball"], tgz, p0, p1, msg, meta["integrity"].split("-", 1)[1])
    shutil.rmtree(dst, ignore_errors=True)
    with tarfile.open(tgz) as t:
        t.extractall(dst, filter="data")
    os.remove(tgz)
    return os.path.join(dst, "package")


def good_node():
    n = shutil.which("node")
    try:
        v = [int(x) for x in subprocess.run([n, "-v"], capture_output=True, text=True, timeout=10, creationflags=NOWIN).stdout.strip().lstrip("v").split(".")]
        return n if v >= [22, 19, 0] else None
    except Exception:  # noqa: BLE001
        return None


def install_hyper(I):
    d = P("hyperframes")
    os.makedirs(d, exist_ok=True)
    if "libvpx-vp9" not in subprocess.run([FF, "-hide_banner", "-decoders"], capture_output=True, text=True, creationflags=NOWIN).stdout:
        raise RuntimeError("這台電腦的 FFmpeg 不能讀透明影片，請換成 full 版的 FFmpeg")
    node = good_node()
    if not node:
        if not WIN:
            raise RuntimeError("需要 Node.js 22.19 以上")
        pk = npm_pkg(I, "node-win-x64", NODE_VER, P("node"), 2, 25, "下載 Node.js…")
        node = os.path.join(pk, "bin", "node.exe")
    npm = npm_pkg(I, "npm", NPM_VER, P("npm"), 25, 30, "下載 npm…")
    env = {**os.environ, "PATH": os.path.dirname(node) + os.pathsep + os.environ.get("PATH", ""), "HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_SKIP_SKILLS": "1"}
    _write(os.path.join(d, "package.json"), {"name": "videoai-hyperframes", "private": True, "dependencies": {"hyperframes": HF_VER}})
    I.sh([node, os.path.join(npm, "bin", "npm-cli.js"), "install", "--no-fund", "--no-audit", "--loglevel=error"], "安裝 HyperFrames…", 30, 70, cwd=d, env=env, est=60)
    I.sh([node, os.path.join(d, "node_modules", "hyperframes", "bin", "hyperframes.mjs"), "browser", "ensure"], "準備算圖用的瀏覽器…", 70, 88, cwd=d, env=env, est=60)
    _write(os.path.join(d, "ok.json"), {"node": node, "ver": HF_VER})
    I.say(90, "試做一個動畫…")
    import hyper
    try:
        hyper.render(hyper_cmd(), "badge", {"text": "OK"}, 1.0, P("hyperframes", "test.webm"), log=I.log.write)
    except Exception:
        os.remove(os.path.join(d, "ok.json"))
        raise


def install_comfy(I, p1):
    if has_comfy():
        return
    g = gpu()
    if WIN and not g:
        raise RuntimeError("找不到 NVIDIA 顯示卡驅動程式，請先更新顯示卡驅動")
    if g and int(g["driver"].split(".")[0]) < 580:
        raise RuntimeError(f"顯示卡驅動版本太舊（{g['driver']}），請先到 NVIDIA App 更新到 580 以上再安裝")
    z = P(f"comfyui-{COMFY_VER}.zip")
    I.get(COMFY_ZIP, z, 1, 3, "下載 ComfyUI…")
    tmp = P("_unz")
    shutil.rmtree(tmp, ignore_errors=True)
    zipfile.ZipFile(z).extractall(tmp)
    src = os.path.join(tmp, os.listdir(tmp)[0])
    os.makedirs(comfy_dir(), exist_ok=True)
    shutil.copytree(src, comfy_dir(), dirs_exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    if not os.path.exists(comfy_py()):
        I.sh([sys.executable, "-m", "venv", P("comfy_venv")], "建立執行環境…", 3, 5, est=20)
    py, a, b = comfy_py(), 5, p1 * .75
    I.sh([py, "-m", "pip", "install", "--upgrade", "pip", "-q"], "更新安裝工具…", 5, 6, est=20)
    for k, cu in enumerate(("cu132", "cu130")):
        try:
            I.sh([py, "-m", "pip", "install", "torch", "torchvision", "torchaudio", "--index-url", f"https://download.pytorch.org/whl/{cu}", "--no-input"], "安裝 PyTorch（約 3 GB，會花幾分鐘）…", a, b, est=300)
            break
        except RuntimeError:
            if k:
                raise
    I.sh([py, "-m", "pip", "install", "-r", os.path.join(comfy_dir(), "requirements.txt"), "--no-input"], "安裝 ComfyUI 需要的套件…", b, p1 - 1, est=150)
    if WIN:
        r = subprocess.run([py, "-c", "import torch;print(torch.cuda.is_available(), torch.__version__)"], capture_output=True, text=True, creationflags=NOWIN)
        I.log.write(r.stdout + r.stderr)
        if not r.stdout.startswith("True"):
            raise RuntimeError("PyTorch 抓不到顯示卡，請更新 NVIDIA 驅動程式後再按一次安裝")
    os.remove(z)
    with open(P("comfy_ok.txt"), "w") as f:
        f.write(COMFY_VER)


def install(what):
    I = Inst(what)
    try:
        need = INFO[what][1] + (COMFY_GB if what in MODELS and not has_comfy() else 0)
        if what in MODELS:
            need -= sum(g for f, _, g in MODELS[what] if os.path.exists(os.path.join(comfy_dir(), "models", *f.split("/"))))
        free = shutil.disk_usage(root()).free / 1e9
        if free < need + 5:
            raise RuntimeError(f"這個磁碟剩 {free:.0f} GB，需要約 {need + 5:.0f} GB。請換一個磁碟安裝。")
        if what == "hyper":
            install_hyper(I)
        else:
            p1 = 2 if has_comfy() else 35
            install_comfy(I, p1)
            tot, acc = sum(g for _, _, g in MODELS[what]), 0
            for i, (f, u, g) in enumerate(MODELS[what]):
                a, b = p1 + (99 - p1) * acc / tot, p1 + (99 - p1) * (acc + g) / tot
                I.get(u, os.path.join(comfy_dir(), "models", *f.split("/")), a, b, f"下載模型 {i + 1}/{len(MODELS[what])}：")
                acc += g
        I.end()
    except Stop:
        I.end("已取消。再按一次安裝會從斷掉的地方繼續。")
    except Exception as e:  # noqa: BLE001
        import traceback
        I.log.write(traceback.format_exc())
        I.end(str(e)[:400] or type(e).__name__)


def start_install(what):
    if what not in INFO:
        raise ValueError("沒有這個工具")
    if running():
        raise ValueError("已經有東西正在安裝，等它裝好再裝下一個")
    os.makedirs(root(), exist_ok=True)
    _write(status_file(), {"what": what, "running": True, "pct": 0, "msg": "準備中…", "err": "", "beat": time.time()})
    kw = {"creationflags": NOWIN | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if WIN else {"start_new_session": True}
    subprocess.Popen([sys.executable, os.path.join(BASE, "ai_tools.py"), "install", what], cwd=BASE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def cancel_install():
    with open(P("cancel.flag"), "w") as f:
        f.write("1")


# ------------------------------------------------------------------ ComfyUI
_C = {"p": None, "last": 0.0, "lock": threading.Lock()}
IDLE = 300


def http(url, data=None, timeout=30, headers=None, method=None):
    if isinstance(data, (dict, list)):
        data, headers = json.dumps(data).encode(), {"Content-Type": "application/json", **(headers or {})}
    return LOCAL.open(urllib.request.Request(url, data=data, headers=headers or {}, method=method), timeout=timeout)


def comfy_up():
    try:
        return json.load(http(COMFY + "/system_stats", timeout=3)).get("system", {}).get("comfyui_version")
    except Exception:  # noqa: BLE001
        return None


def comfy_stop():
    p, _C["p"] = _C["p"], None
    if p and p.poll() is None:
        kill(p)


atexit.register(comfy_stop)


def comfy_start(progress=lambda m: None):
    with _C["lock"]:
        _C["last"] = time.time()
        if comfy_up():
            return
        if not has_comfy():
            raise RuntimeError("還沒有安裝，請先按安裝")
        progress("啟動 AI 引擎…")
        log = open(P("comfy.log"), "w", encoding="utf-8", errors="replace")
        args = [comfy_py(), "main.py", "--listen", "127.0.0.1", "--port", str(COMFY_PORT), "--disable-auto-launch", "--disable-all-custom-nodes"]
        env = {**os.environ, "PYTHONUTF8": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1"}
        _C["p"] = subprocess.Popen(args, cwd=comfy_dir(), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=NOWIN)
        t0 = time.time()
        while not comfy_up():
            if _C["p"].poll() is not None:
                raise RuntimeError("AI 引擎啟動失敗：" + tail(P("comfy.log")))
            if time.time() - t0 > 240:
                comfy_stop()
                raise RuntimeError("AI 引擎啟動太久，請重試一次")
            time.sleep(1)
        threading.Thread(target=_idle, args=(_C["p"],), daemon=True).start()


def _idle(p):
    while p.poll() is None and _C["p"] is p:
        time.sleep(15)
        if time.time() - _C["last"] > IDLE:            # 五分鐘沒用就關掉，把記憶體還給剪輯
            comfy_stop()


def tail(p, n=300):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return re.sub(r"\x1b\[[0-9;]*m", "", f.read())[-n:].strip()
    except OSError:
        return ""


def free_ollama():
    """顯示卡只有 12GB：先請本機文字 AI 讓出顯示記憶體"""
    try:
        for m in json.load(http("http://127.0.0.1:11434/api/ps", timeout=3)).get("models", []):
            http("http://127.0.0.1:11434/api/generate", {"model": m["name"], "keep_alive": 0}, timeout=20).read()
    except Exception:  # noqa: BLE001
        pass


def comfy_run(graph, progress=lambda m: None, label="產生中", timeout=3600, cancelled=lambda: False):
    """送出流程圖，等它跑完，回傳輸出檔清單 [(檔名, 內容)]"""
    free_ollama()
    comfy_start(progress)
    try:
        r = json.load(http(COMFY + "/prompt", {"prompt": graph, "client_id": uuid.uuid4().hex}))
    except urllib.error.HTTPError as e:
        try:
            j = json.load(e)
            det = "；".join(x.get("details") or x.get("message", "") for n in (j.get("node_errors") or {}).values() for x in n["errors"])
            raise RuntimeError("AI 引擎不接受這個設定：" + (det or j.get("error", {}).get("message", ""))[:250]) from e
        except ValueError:
            raise RuntimeError(f"AI 引擎錯誤 {e.code}") from e
    pid, t0, miss = r["prompt_id"], time.time(), 0
    try:
        while True:
            _C["last"] = time.time()
            if cancelled():
                http(COMFY + "/queue", {"delete": [pid]}).read()
                http(COMFY + "/interrupt", {"prompt_id": pid}).read()
                raise RuntimeError("已取消")
            if time.time() - t0 > timeout:
                http(COMFY + "/interrupt", {"prompt_id": pid}).read()
                raise RuntimeError("跑太久，已經停止")
            try:
                h = json.load(http(f"{COMFY}/history/{pid}")).get(pid)
                miss = 0
            except (urllib.error.URLError, OSError) as e:
                miss += 1
                if miss > 10:
                    raise RuntimeError("AI 引擎中途關閉，可能是記憶體不夠。先關掉其他程式再試一次。") from e
                h = None
            if h:
                break
            progress(f"{label}（{int(time.time() - t0)} 秒）")
            time.sleep(1)
        st = h.get("status", {})
        if st.get("status_str") == "error":
            m = next((x[1] for x in st.get("messages", []) if x[0] == "execution_error"), {})
            t = f"{m.get('exception_type', '')} {m.get('exception_message', '')}"
            raise RuntimeError("顯示卡或電腦的記憶體不夠，請關掉其他程式，或改用較小的設定" if re.search(r"OutOfMemory|out of memory|Allocation on device|MemoryError", t, re.I) else "產生失敗：" + t.strip()[:250])
        out = []
        for o in h.get("outputs", {}).values():
            for v in o.values():
                for f in v if isinstance(v, list) else []:
                    if isinstance(f, dict) and f.get("filename") and f.get("type") == "output":
                        q = urllib.parse.urlencode({k: f.get(k, "") for k in ("filename", "subfolder", "type")})
                        out.append((f["filename"], http(f"{COMFY}/view?{q}", timeout=300).read()))
        if not out:
            raise RuntimeError("沒有產生檔案")
        return out
    finally:
        try:                                             # 做完就把顯示記憶體還回去，剪輯和輸出才不會變慢
            http(COMFY + "/free", {"unload_models": True, "free_memory": True}).read()
        except Exception:  # noqa: BLE001
            pass


def upload(path):
    bd = uuid.uuid4().hex
    with open(path, "rb") as f:
        data = f.read()
    name = f"vai_{uuid.uuid4().hex[:10]}{os.path.splitext(path)[1].lower()}"
    body = (f'--{bd}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + data + f"\r\n--{bd}--\r\n".encode()
    j = json.load(http(COMFY + "/upload/image", body, headers={"Content-Type": f"multipart/form-data; boundary={bd}"}))
    return (j["subfolder"] + "/" if j.get("subfolder") else "") + j["name"]


def N(cls, **inp):
    return {"class_type": cls, "inputs": inp}


def g_image(prompt, w, h, seed):
    return {
        "1": N("UNETLoader", unet_name="z_image_turbo_bf16.safetensors", weight_dtype="default"),
        "2": N("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2", device="default"),
        "3": N("VAELoader", vae_name="ae.safetensors"),
        "4": N("ModelSamplingAuraFlow", model=["1", 0], shift=3.0),
        "5": N("CLIPTextEncode", clip=["2", 0], text=prompt),
        "6": N("ConditioningZeroOut", conditioning=["5", 0]),
        "7": N("EmptySD3LatentImage", width=w, height=h, batch_size=1),
        "8": N("KSampler", model=["4", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=seed, steps=8, cfg=1.0, sampler_name="res_multistep", scheduler="simple", denoise=1.0),
        "9": N("VAEDecode", samples=["8", 0], vae=["3", 0]),
        "10": N("SaveImage", images=["9", 0], filename_prefix="videoai/img")}


def g_music(tags, lyrics, sec, seed, bpm, lang="zh", key="C major"):
    sec = float(sec)
    return {
        "1": N("UNETLoader", unet_name="acestep_v1.5_turbo.safetensors", weight_dtype="default"),
        "2": N("DualCLIPLoader", clip_name1="qwen_0.6b_ace15.safetensors", clip_name2="qwen_1.7b_ace15.safetensors", type="ace", device="default"),
        "3": N("VAELoader", vae_name="ace_1.5_vae.safetensors"),
        "4": N("ModelSamplingAuraFlow", model=["1", 0], shift=3.0),
        "5": N("TextEncodeAceStepAudio1.5", clip=["2", 0], tags=tags, lyrics=lyrics, seed=seed, bpm=int(bpm), duration=sec, timesignature="4", language=lang, keyscale=key,
               generate_audio_codes=True, cfg_scale=2.0, temperature=.85, top_p=.9, top_k=0, min_p=0.0),
        "6": N("ConditioningZeroOut", conditioning=["5", 0]),
        "7": N("EmptyAceStep1.5LatentAudio", seconds=sec, batch_size=1),
        "8": N("KSampler", model=["4", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=seed, steps=8, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0),
        "9": N("VAEDecodeAudio", samples=["8", 0], vae=["3", 0]),
        "10": N("SaveAudioMP3", audio=["9", 0], filename_prefix="videoai/music", quality="V0")}


def g_video(prompt, w, h, sec, seed, first=None, last=None):
    n = max(5, round(sec * 24))
    n += (5 - n % 17) % 17                                # 模型只吃 17k+5 格
    g = {
        "1": N("UNETLoader", unet_name="minimax_h3_fl2va_pruned_int8_convrot.safetensors", weight_dtype="default"),
        "2": N("LoraLoaderModelOnly", model=["1", 0], lora_name="minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", strength_model=1.0),
        "3": N("CLIPLoader", clip_name="qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", type="minimax", device="default"),
        "4": N("VAELoader", vae_name="minimax_h3_video_vae_int8_convrot.safetensors"),
        "5": N("VAELoader", vae_name="minimax_h3_audio_vae_fp32.safetensors"),
        "6": N("MiniMaxH3ImageToVideo", clip=["3", 0], vae=["4", 0], prompt=prompt, width=w, height=h, length=n),
        "7": N("BasicGuider", model=["2", 0], conditioning=["6", 0]),
        "8": N("KSamplerSelect", sampler_name="res_multistep"),
        "9": N("BasicScheduler", model=["2", 0], scheduler="simple", steps=6, denoise=1.0),
        "10": N("RandomNoise", noise_seed=seed),
        "11": N("SamplerCustomAdvanced", noise=["10", 0], guider=["7", 0], sampler=["8", 0], sigmas=["9", 0], latent_image=["6", 1]),
        "12": N("VAEDecode", samples=["11", 0], vae=["4", 0]),
        "13": N("VAEDecodeAudio", samples=["11", 0], vae=["5", 0]),
        "14": N("CreateVideo", images=["12", 0], fps=24.0, audio=["13", 0]),
        "15": N("SaveVideo", video=["14", 0], filename_prefix="videoai/h3", format="auto", **{"format.codec": "auto"})}
    if first:
        g["20"] = N("LoadImage", image=first)
        g["6"]["inputs"]["first_frame"] = ["20", 0]
    if last:
        g["21"] = N("LoadImage", image=last)
        g["6"]["inputs"]["last_frame"] = ["21", 0]
    return g


SIZES = {"wide": ("橫式滿版", 1536, 864), "tall": ("直式滿版", 864, 1536), "object": ("去背小圖", 1152, 1152)}
IMG_STYLE = {"photo": ("寫實照片", "真實攝影，自然光線，細節清晰，高畫質"), "anime": ("動漫插畫", "日式動漫插畫，乾淨線條，鮮豔色彩"), "3d": ("3D 立體", "3D 立體渲染，柔和打光，精緻材質"),
             "comic": ("美漫誇張", "漫畫風格，粗黑線條，誇張張力，網點效果"), "none": ("不指定", "")}
MOODS = {"輕快": ("upbeat, happy, bright, light percussion, ukulele, claps, vlog background music", 112), "搞笑": ("funny, quirky, playful, pizzicato strings, tuba, cartoon, comedy background", 105),
         "熱血": ("energetic, epic, driving drums, electric guitar, powerful, hype, trailer", 140), "緊張": ("suspense, tense, dark pulse, ticking, cinematic strings", 100),
         "溫馨": ("warm, soft piano, acoustic guitar, gentle, emotional, heartfelt", 78), "電子": ("electronic, future bass, synth, modern, catchy, gaming background", 125),
         "日系": ("japanese pop instrumental, city pop, bright synth, funky bass, anime", 118), "Lo-fi": ("lofi hip hop, chill, relaxed, mellow keys, vinyl crackle", 82)}


def make_image(prompt, size, style, seed=None, progress=lambda m: None, cancelled=lambda: False):
    if not prompt.strip():
        raise ValueError("先寫想要什麼畫面")
    _, w, h = SIZES[size]
    t = prompt.strip()[:800] + ("。" + IMG_STYLE.get(style, ("", ""))[1] if IMG_STYLE.get(style, ("", ""))[1] else "")
    if size == "object":
        t += "。單一主體完整置中，純白色乾淨背景，沒有文字，沒有陰影。"
    return comfy_run(g_image(t, w, h, seed if seed is not None else random.getrandbits(48)), progress, "畫圖中", cancelled=cancelled)[0][1]


def make_music(mood, extra, sec, lyrics="", progress=lambda m: None, cancelled=lambda: False):
    tags, bpm = MOODS.get(mood) or ("background music", 110)
    if extra.strip():
        tags = extra.strip()[:300] + ", " + tags
    ly = lyrics.strip()[:2500]
    if not ly:
        tags += ", instrumental, no vocals"
    return comfy_run(g_music(tags, ly or "[Instrumental]", max(10, min(240, sec)), random.getrandbits(48), bpm), progress, "作曲中", cancelled=cancelled)[0][1]


def make_video(prompt, image, vert, sec, quality="low", progress=lambda m: None, cancelled=lambda: False):
    w, h = {"low": (736, 416), "mid": (960, 544), "high": (1344, 768)}[quality]
    if vert:
        w, h = h, w
    comfy_start(progress)
    first = None
    if image:
        from PIL import Image, ImageOps                     # H3 會把首張圖直接拉到畫布大小，先裁好比例才不會變形
        tmp = os.path.join(root(), f"_first_{uuid.uuid4().hex[:8]}.png")
        im = Image.open(image)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg
        ImageOps.fit(im.convert("RGB"), (w, h), Image.LANCZOS).save(tmp)
        try:
            first = upload(tmp)
        finally:
            os.remove(tmp)
    return comfy_run(g_video(prompt.strip()[:1500] or "鏡頭緩慢推近，自然的動態", w, h, max(2, min(8, sec)), random.getrandbits(48), first), progress, "生成影片中，會花很久", timeout=5400, cancelled=cancelled)


# ------------------------------------------------------------------ VoiceStudio
def voice_exe():
    if not WIN:
        return None
    import glob
    for b in (os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"), os.environ.get("ProgramFiles", ""), *(d["dir"][:3] for d in drives()), *(d["dir"][:3] + "Program Files" for d in drives())):
        if b:
            for p in glob.glob(os.path.join(b, "*oice*tudio*", "*oice*tudio*.exe")):
                if "uninstall" not in os.path.basename(p).lower():
                    return p
    return None


def voice_up():
    try:
        with http(VOICE + "/health", timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


VOICE_NOTE = {"omnivoice": "OmniVoice 的模型授權不允許商業使用。頻道有營利的話，請在 VoiceStudio 換成 VoxCPM2 或 Qwen3-TTS。",
              "omnivoice-gguf": "OmniVoice 的模型授權不允許商業使用。頻道有營利的話，請在 VoiceStudio 換成 VoxCPM2 或 Qwen3-TTS。"}
VOICE_OK = {"voxcpm2": "VoxCPM2（Apache 2.0，可商用）", "qwen3-tts": "Qwen3-TTS（Apache 2.0，可商用）"}


def voice_state():
    up = voice_up()
    out = {"up": up, "installed": up or bool(voice_exe()), "page": VOICE_PAGE, "engines": [], "engine": None, "note": ""}
    if up:
        try:
            j = json.load(http(VOICE + "/engines/tts", timeout=20))
            out["engines"] = [{"id": b["id"], "name": VOICE_OK.get(b["id"]) or b.get("display_name") or b.get("name") or b["id"], "free": b["id"] in VOICE_OK} for b in j.get("backends", []) if b.get("available")]
            ids = [e["id"] for e in out["engines"]]
            pick = _read(CONF, {}).get("voice_engine")
            out["engine"] = pick if pick in ids else next((x for x in VOICE_OK if x in ids), None) or (j.get("active") if j.get("active") in ids else (ids or [None])[0])
            out["note"] = VOICE_NOTE.get(out["engine"] or "", "") or ("" if out["engine"] in VOICE_OK else "這個引擎的商用授權還沒確認，營利影片請先查清楚。")
        except Exception as e:  # noqa: BLE001
            out["note"] = f"讀不到聲音引擎清單：{e}"
    return out


def voice_start():
    p = voice_exe()
    if not p:
        raise RuntimeError("找不到 VoiceStudio，請先安裝")
    subprocess.Popen([p], cwd=os.path.dirname(p))


def verr(e):
    try:
        d = json.load(e)
        d = d.get("detail") or d.get("error") or d
        return (d if isinstance(d, str) else d.get("message") or json.dumps(d, ensure_ascii=False))[:300]
    except Exception:  # noqa: BLE001
        return str(e)


def voice_clone(name, wav, text):
    bd, parts = uuid.uuid4().hex, []
    for k, v in {"name": name, "ref_text": text, "language": "zh", "kind": "clone"}.items():
        parts.append(f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    with open(wav, "rb") as f:
        parts.append(f'--{bd}\r\nContent-Disposition: form-data; name="ref_audio"; filename="ref.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + f.read() + b"\r\n")
    parts.append(f"--{bd}--\r\n".encode())
    try:
        j = json.load(http(VOICE + "/profiles", b"".join(parts), timeout=180, headers={"Content-Type": f"multipart/form-data; boundary={bd}"}))
    except urllib.error.HTTPError as e:
        raise RuntimeError("建立聲音失敗：" + verr(e)) from e
    pid = j.get("id") or j.get("profile_id") or (j.get("profile") or {}).get("id")
    if not pid:
        raise RuntimeError("VoiceStudio 沒有回傳聲音編號")
    return pid


def voice_profiles():
    j = json.load(http(VOICE + "/profiles", timeout=15))
    return {str(x["id"]): x.get("name", "") for x in (j if isinstance(j, list) else j.get("profiles") or j.get("items") or [])}


def voice_say(text, voice, engine, out, sec=None, seed=None):
    body = {"model": engine, "input": text, "voice": voice, "response_format": "wav", "language": "zh"}
    if sec:
        body["duration"] = round(sec, 2)
    if seed is not None:
        body["seed"] = seed
    try:
        data = http(VOICE + "/v1/audio/speech", body, timeout=900).read()
    except urllib.error.HTTPError as e:
        raise RuntimeError("產生聲音失敗：" + verr(e)) from e
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError("連不到 VoiceStudio，請確認它開著") from e
    if len(data) < 1000:
        raise RuntimeError("VoiceStudio 回傳空的聲音")
    with open(out, "wb") as f:
        f.write(data)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "install":
        install(sys.argv[2])
    else:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
