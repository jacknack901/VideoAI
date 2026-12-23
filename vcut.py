# -*- coding: utf-8 -*-
"""影片去背：全部在本機跑，免費。結果是透明影片（VP9 webm，保留原音），放在 work\\asset_cut，原檔不動。
四種做法：key 綠幕或純色（不用 AI，最快）、person 真人（RobustVideoMatting，前後格一起看，不會閃）、
object 商品或其他、anime 動漫人物（ISNet，一格一格算再把閃動壓掉）。auto 會自己看畫面決定。
assets.json 記 vcut={"on","mode","used","file"}。讀素材的地方一律先過 live()，才會拿到去背後的檔案。
用另一個程式跑（python vcut.py），顯示卡版的 onnxruntime 裝在 tools\\ort_gpu，不會動到其他功能用的版本。"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
FF, FP = shutil.which("ffmpeg") or "ffmpeg", shutil.which("ffprobe") or "ffprobe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GPU_DIR = os.path.join(BASE, "tools", "ort_gpu")
MODES = {"auto": "自動判斷", "person": "真人", "object": "商品或其他", "anime": "動漫人物", "key": "綠幕或純色背景"}
MAX_SEC = 180
_R = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
MODEL = {"person": ("rvm_mobilenetv3_fp32.onnx", "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx", 14_000_000),
         "object": ("isnet-general-use.onnx", _R + "isnet-general-use.onnx", 170_000_000),
         "anime": ("isnet-anime.onnx", _R + "isnet-anime.onnx", 160_000_000)}


# ------------------------------------------------------------------ 給其他程式用
def out_path(work, key, mode):
    return os.path.join(work, "asset_cut", f"{key}_{mode}.webm")


def ready(a, work):
    v = a.get("vcut") or {}
    p = os.path.join(work, "asset_cut", os.path.basename(v.get("file") or "")) if v.get("file") else ""
    return p if a.get("type") == "video" and v.get("on") and p and os.path.exists(p) else ""


def live(a, work):
    """有去背就換成去背後的檔案。cutv：透明、但還是一般影片（有原音、可以選從第幾秒開始）"""
    p = ready(a, work) if a else ""
    return {**a, "src_path": a["path"], "path": p, "cutv": True} if p else a


def live_all(cache, work):
    return {k: live(a, work) for k, a in cache.items()}


# ------------------------------------------------------------------ 看影片
def probe(p):
    s = json.loads(subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,avg_frame_rate:stream_side_data=rotation:format=duration", "-of", "json", p],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN).stdout or "{}")
    v = s["streams"][0]
    w, h = v["width"], v["height"]
    if any(abs(int(float(d.get("rotation", 0)))) % 180 == 90 for d in v.get("side_data_list", [])):
        w, h = h, w
    n, d = (v.get("avg_frame_rate") or "30/1").split("/")
    return w, h, (float(n) / float(d) if float(d) else 30.0) or 30.0, float(s.get("format", {}).get("duration") or 0)


def grab(p, t, w, h):
    import numpy as np
    r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", p, "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, creationflags=NOWIN).stdout
    return np.frombuffer(r, np.uint8).reshape(h, w, 3) if len(r) == w * h * 3 else None


def lab(im):
    import cv2
    import numpy as np
    return cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)


def key_color(p, dur, strict=True):
    """背景是不是單一顏色：看上面和左右兩邊（下面常常被人擋到）。→ RGB 或 None"""
    import numpy as np
    cols, ok = [], True
    for f in (.1, .35, .6, .85):
        im = grab(p, dur * f, 320, 320)
        if im is None:
            continue
        b = np.concatenate([im[3:14].reshape(-1, 3), im[3:210, 3:12].reshape(-1, 3), im[3:210, -12:-3].reshape(-1, 3)])
        c = np.median(b, 0)
        L = lab(np.stack([b, np.broadcast_to(c, b.shape)]).astype(np.uint8))
        d, sat = np.linalg.norm(L[0] - L[1], axis=1), float(np.linalg.norm(L[1][0][1:]))
        ok &= (d < 22).mean() > .82 if sat > 35 else (d < 6).mean() > .95
        cols.append(c)
    if not cols:
        return None
    c = np.median(np.array(cols), 0)
    ok &= max(np.linalg.norm(x - c) for x in cols) < 40
    return [int(x) for x in c] if ok or not strict else None


def pick_mode(p, dur):
    if key_color(p, dur):
        return "key"
    try:                                                         # 有拍到人臉 → 真人
        import cv2
        fd = cv2.FaceDetectorYN.create(os.path.join(BASE, "fx", "yunet.onnx"), "", (640, 640), .75)
        w, h, _, _ = probe(p)
        k = 640 / max(w, h)
        hit = 0
        for f in (.08, .25, .42, .58, .75, .92):
            im = grab(p, dur * f, int(w * k), int(h * k))
            if im is not None:
                fd.setInputSize((im.shape[1], im.shape[0]))
                r = fd.detect(cv2.cvtColor(im, cv2.COLOR_RGB2BGR))[1]
                hit += r is not None and any(x[2] * x[3] > .0012 * im.shape[0] * im.shape[1] for x in r)
        if hit >= 2:
            return "person"
    except Exception as e:  # noqa: BLE001
        print("找臉略過：", e, flush=True)
    return "object"


# ------------------------------------------------------------------ 模型
def model(kind, say):
    name, url, least = MODEL[kind]
    for d in (os.path.join(BASE, "models", "vcut"), os.path.join(os.path.expanduser("~"), ".u2net")):
        f = os.path.join(d, name)
        if os.path.exists(f) and os.path.getsize(f) >= least:
            return f
    import urllib.request
    d = os.path.join(BASE, "models", "vcut")
    os.makedirs(d, exist_ok=True)
    f, tmp = os.path.join(d, name), os.path.join(d, f"{name}.{os.getpid()}.part")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "VideoAI"}), timeout=60) as r, open(tmp, "wb") as o:
            n, tot = 0, int(r.headers.get("Content-Length") or 0)
            while b := r.read(1 << 20):
                o.write(b)
                n += len(b)
                say(f"第一次使用，下載去背模型 {n >> 20}/{max(tot, n) >> 20} MB")
        if os.path.getsize(tmp) < least:
            raise OSError("檔案不完整")
        os.replace(tmp, f)
    except OSError as e:
        raise RuntimeError(f"去背模型下載失敗，請確認網路後再試一次（{e}）") from e
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return f


def sessions(kind, say):
    """→ [(名稱, 模型)]，先試顯示卡，不行再用 CPU"""
    import onnxruntime as ort
    f = model(kind, say)
    av = ort.get_available_providers()
    for pv in ("DmlExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"):
        if pv not in av or (pv.startswith("Dml") and os.environ.get("VCUT_CPU")):
            continue
        o = ort.SessionOptions()
        o.log_severity_level = 4
        if pv.startswith("Dml"):
            o.enable_mem_pattern, o.execution_mode = False, ort.ExecutionMode.ORT_SEQUENTIAL
        try:
            s = ort.InferenceSession(f, o, providers=[pv])
            if s.get_providers()[0] == pv:
                yield ("顯示卡" if pv[0] != "C" or pv.startswith("CUDA") else "CPU"), s
        except Exception as e:  # noqa: BLE001
            print(f"{pv} 不能用：{str(e)[:200]}", flush=True)


class Person:
    def __init__(self, sess, w, h):
        import numpy as np
        self.s, self.r = sess, [np.zeros((1, 1, 1, 1), np.float32)] * 4
        self.k = np.array([min(1.0, 512 / max(w, h))], np.float32)

    def infer(self, im):
        import numpy as np
        x = im.astype(np.float32).transpose(2, 0, 1)[None] / 255
        fg, a, *self.r = self.s.run(None, {"src": x, **{f"r{i + 1}i": r for i, r in enumerate(self.r)}, "downsample_ratio": self.k})
        return fg, a

    def finish(self, im, x):
        import numpy as np
        fg, a = x
        a = np.clip((a[0, 0] - .04) / .92, 0, 1)
        return (np.clip(fg[0], 0, 1).transpose(1, 2, 0) * 255).astype(np.uint8), (a * 255).astype(np.uint8)


class Thing:
    def __init__(self, sess, anime):
        self.s, self.n, self.anime, self.pi, self.pa = sess, sess.get_inputs()[0].name, anime, None, None

    def infer(self, im):
        import cv2
        import numpy as np
        h, w = im.shape[:2]
        q = cv2.resize(im, (1024, 1024), interpolation=cv2.INTER_AREA if max(h, w) > 1024 else cv2.INTER_LINEAR).astype(np.float32)
        m = np.array([.485, .456, .406] if self.anime else [.5, .5, .5], np.float32)
        x = (q / max(1.0, float(q.max())) - m).transpose(2, 0, 1)[None]
        a = self.s.run(None, {self.n: x.astype(np.float32)})[0][0, 0].astype(np.float32)
        if a.max() > .5:
            a = (a - a.min()) / max(1e-6, float(a.max() - a.min()))
        g = cv2.resize(q, (256, 256), interpolation=cv2.INTER_AREA)
        if self.pi is not None:                                  # 畫面沒動的地方，跟上一格平均，邊緣才不會閃
            still = np.exp(-np.abs(g - self.pi).max(2) / 9)
            k = cv2.resize(cv2.GaussianBlur(still, (0, 0), 2), (1024, 1024)) * .6
            a = a * (1 - k) + self.pa * k
        self.pi, self.pa = g, a
        return a

    def finish(self, im, a):
        import cv2
        import numpy as np
        h, w = im.shape[:2]
        a = np.clip((cv2.resize(a, (w, h)) - .06) / .88, 0, 1)
        return clean(im, a), (a * 255).astype(np.uint8)


def clean(im, a):
    """邊緣半透明的地方會帶到原本背景的顏色，用旁邊人物的顏色補回來"""
    import cv2
    import numpy as np
    h, w = a.shape
    s = (max(2, w // 4), max(2, h // 4))
    c = cv2.resize((a > .95).astype(np.float32), s, interpolation=cv2.INTER_AREA)
    f = cv2.resize(im, s, interpolation=cv2.INTER_AREA).astype(np.float32)
    n = cv2.GaussianBlur(c, (0, 0), 3)
    f = cv2.GaussianBlur(f * c[..., None], (0, 0), 3) / np.maximum(n, 1e-3)[..., None]
    f = cv2.resize(f, (w, h))
    e = (np.clip((.97 - a) * 3, 0, 1) * (cv2.resize(n, (w, h)) > .02) * (a > .004))[..., None]
    return np.clip(im * (1 - e) + f * e, 0, 255).astype(np.uint8)


class Key:
    def __init__(self, col):
        import numpy as np
        self.c = np.array(col, np.float32)
        self.l = lab(np.array([[col]], np.uint8))[0, 0]
        self.sat = float(np.linalg.norm(self.l[1:]))
        self.hue = int(np.argmax(self.c))

    def infer(self, im):
        return None

    def finish(self, im, x):
        import cv2
        import numpy as np
        L = lab(im)
        if self.sat > 35:                                        # 有顏色的背景：看色相，陰影和皺摺也去得掉
            u = self.l[1:] / self.sat
            p, q = L[..., 1] * u[0] + L[..., 2] * u[1], np.abs(-L[..., 1] * u[1] + L[..., 2] * u[0])
            d = 1 - (p - q * 1.1) / self.sat
            dark = np.clip((self.l[0] * .35 - L[..., 0]) / 12, 0, 1)
            a = np.maximum(np.clip((d - .38) / .34, 0, 1), dark)
            o = im.astype(np.float32)
            r = [i for i in range(3) if i != self.hue]
            top = np.maximum(o[..., r[0]], o[..., r[1]])
            if self.c[self.hue] > self.c[r].max() + 25:          # 去掉反光在身上的綠色
                o[..., self.hue] = np.minimum(o[..., self.hue], top)
            o = o.astype(np.uint8)
        else:                                                    # 白、灰、黑：只去掉跟邊邊連在一起的，人物身上的白色會留著
            d = np.linalg.norm(L - self.l, axis=2)
            bg = (d < 9).astype(np.uint8)
            n, lb = cv2.connectedComponents(bg, connectivity=4)
            ed = np.unique(np.concatenate([lb[0], lb[-1], lb[:, 0], lb[:, -1]]))
            m = np.isin(lb, ed[ed > 0]).astype(np.uint8)
            a = np.where(cv2.dilate(m, np.ones((5, 5), np.uint8)) > 0, np.clip((d - 5) / 16, 0, 1), 1.0).astype(np.float32)
            a[m > 0] = 0
            o = clean(im, a)
        a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), .7)
        return o, (a * 255).astype(np.uint8)


# ------------------------------------------------------------------ 做
def make(src, out, mode, say=print):
    import numpy as np
    w0, h0, fps, dur = probe(src)
    if dur > MAX_SEC + 1:
        raise RuntimeError(f"這支有 {dur / 60:.1f} 分鐘，去背最多 {MAX_SEC // 60} 分鐘。先用「長影片選片段」切短再去背")
    import studio as ST
    k = min(1.0, 1080 / min(w0, h0))
    w, h, fps = int(w0 * k) // 2 * 2, int(h0 * k) // 2 * 2, min(fps, 60.0 if ST.out_size()[1] >= 50 else 30.0)
    if mode == "auto":
        say("看一下是哪一種背景…")
        mode = pick_mode(src, dur)
    total = max(1, int(dur * fps))
    if mode == "key":
        tries = [("", Key(key_color(src, dur, False) or [0, 255, 0]))]
    else:
        tries = ((n, Person(s, w, h) if mode == "person" else Thing(s, mode == "anime")) for n, s in sessions(mode, say))
    err, tmp = "", out[:-5] + ".tmp.webm"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for name, fn in tries:
        rd = subprocess.Popen([FF, "-v", "error", "-i", src, "-map", "0:v:0", "-vf", f"fps={fps:.6f},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, creationflags=NOWIN)
        wr = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a:0?",
                               "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-crf", "24", "-b:v", "0", "-deadline", "realtime", "-cpu-used", "5", "-row-mt", "1", "-threads", "8", "-auto-alt-ref", "0", "-g", "15",
                               "-metadata:s:v:0", "alpha_mode=1", "-c:a", "libopus", "-b:a", "160k", "-ac", "2", "-shortest", tmp], stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
        n, seen, t0, last, cost = 0, 0, time.time(), 0.0, [0.0, 0.0]
        try:
            with ThreadPoolExecutor(4) as ex:                    # 模型要照順序跑，邊緣和顏色可以好幾格一起做
                wait, more = collections.deque(), True
                while more or wait:
                    b = rd.stdout.read(w * h * 3) if more else b""
                    if len(b) == w * h * 3:
                        im, t1 = np.frombuffer(b, np.uint8).reshape(h, w, 3), time.time()
                        x = fn.infer(im)
                        cost[0] += time.time() - t1
                        wait.append(ex.submit(fn.finish, im, x))
                    else:
                        more = False
                    if not wait or more and len(wait) < 7:
                        continue
                    t1 = time.time()
                    rgb, a = wait.popleft().result()
                    seen += int((a > 128).mean() > .004)
                    wr.stdin.write(np.dstack([rgb, a]).tobytes())
                    cost[1] += time.time() - t1
                    n += 1
                    if time.time() - last > .5:
                        last = time.time()
                        left = (time.time() - t0) / n * (total - n)
                        say(f"去背中 {min(99, n * 100 // total)}%" + (f"，剩約 {left / 60:.0f} 分鐘" if left > 90 else f"，剩約 {max(1, left):.0f} 秒" if n > 5 else "") + (f"（{name}）" if name else ""))
            wr.stdin.close()
            er = wr.stderr.read().decode("utf-8", "replace")
            print(f"{name} {w}x{h} {n} 格，共 {time.time() - t0:.1f} 秒：辨識 {cost[0]:.1f}、等後處理和寫檔 {cost[1]:.1f}", flush=True)
            if wr.wait() or not n:
                raise OSError(er[-300:] or "讀不到畫面")
        except Exception as e:  # noqa: BLE001   顯示卡跑不動就換 CPU
            err = f"{type(e).__name__} {str(e)[:300]}"
            print("失敗：", name, err, flush=True)
            for p in (rd, wr):
                p.kill()
                p.wait()
            continue
        rd.wait()
        if seen < max(1, n * .03):
            os.remove(tmp)
            raise RuntimeError(f"用「{MODES[mode]}」找不到要留下的東西，換一種去背方式再試一次")
        os.replace(tmp, out)
        return mode
    raise RuntimeError("去背失敗：" + (err or "模型開不起來"))


# ------------------------------------------------------------------ 剪輯器裡的工作
def gpu_ready(say):
    """顯示卡版的 onnxruntime（DirectML，約 25 MB）裝在自己的資料夾。裝不起來就用 CPU，慢一點而已"""
    if os.name != "nt" or os.path.isdir(os.path.join(GPU_DIR, "onnxruntime")) or os.path.exists(GPU_DIR + ".no"):
        return
    say("第一次使用，準備顯示卡加速…")
    tmp = GPU_DIR + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", tmp, "onnxruntime-directml==1.24.4"], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN, timeout=900)
        if r.returncode == 0:
            os.replace(tmp, GPU_DIR)
        else:
            print("顯示卡加速裝不起來，改用 CPU：", r.stderr[-300:], flush=True)
            if "No matching distribution" in r.stderr:
                open(GPU_DIR + ".no", "w").close()
    except (OSError, subprocess.SubprocessError) as e:
        print("顯示卡加速裝不起來，改用 CPU：", e, flush=True)


def do_vcut(j, p, say):
    import aigen as G
    import studio as ST
    work = G.CTX["work"]
    a = ST._read(os.path.join(work, "assets.json"), {}).get(p["key"])
    if not a or a.get("type") != "video" or a.get("alpha"):
        raise RuntimeError("這個素材不能去背")
    if a.get("dur") and a["dur"] > MAX_SEC + 1:
        raise RuntimeError(f"這支有 {a['dur'] / 60:.1f} 分鐘，去背最多 {MAX_SEC // 60} 分鐘。先用「長影片選片段」切短再去背")
    mode = p.get("mode") if p.get("mode") in MODES else "auto"
    out = out_path(work, a["key"], mode)
    old = a.get("vcut") or {}
    used = old.get("used") if old.get("mode") == mode else None
    if not os.path.exists(out):
        if mode != "key":
            gpu_ready(say)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        if os.path.isdir(os.path.join(GPU_DIR, "onnxruntime")):
            env["PYTHONPATH"] = GPU_DIR + os.pathsep + env.get("PYTHONPATH", "")
        q = subprocess.Popen([sys.executable, os.path.abspath(__file__), a["path"], out, mode], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", env=env, creationflags=NOWIN)
        done = threading.Event()

        def watch():
            while not done.wait(.4):
                if j.get("stop"):
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(q.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
                    else:
                        q.kill()
                    return
        threading.Thread(target=watch, daemon=True).start()
        err, tail = "", []
        for ln in q.stdout:
            ln = ln.rstrip()
            m = re.match(r"@(SAY|ERR|OK) (.*)", ln)
            if not m:
                tail = (tail + [ln])[-30:]
            elif m[1] == "SAY":
                say(m[2])
            elif m[1] == "ERR":
                err = m[2]
            else:
                used = m[2]
        rc = q.wait()
        done.set()
        try:                                                     # 取消或失敗留下的半成品
            os.remove(out[:-5] + ".tmp.webm")
        except OSError:
            pass
        try:
            with open(os.path.join(work, "vcut_log.txt"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%m-%d %H:%M:%S')} {a['file']} {mode}→{used} rc={rc} {err}\n" + "\n".join(tail) + "\n")
        except OSError:
            pass
        if j.get("stop"):
            raise RuntimeError("已取消")
        if rc or not os.path.exists(out):
            raise RuntimeError(err or "去背失敗：" + " ".join(tail)[-200:])
    G.patch_asset(a["key"], vcut={"on": True, "mode": mode, "used": used or mode, "file": os.path.basename(out)})
    return {"key": a["key"], "used": MODES.get(used or mode)}


def register(G):
    G.FN["vcut"], G.NAME["vcut"] = do_vcut, "影片去背"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        print("@OK " + make(sys.argv[1], sys.argv[2], sys.argv[3], lambda m: print("@SAY " + m, flush=True)), flush=True)
    except Exception as e_:  # noqa: BLE001
        if not isinstance(e_, RuntimeError):
            import traceback
            traceback.print_exc()
        print("@ERR " + (str(e_) or type(e_).__name__).replace("\n", " ")[:400], flush=True)
        sys.exit(1)
