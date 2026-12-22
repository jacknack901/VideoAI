"""讓剪輯器順的小工具：狀態快取、素材縮圖、預覽用的小影片。輸出成品一律用原檔，不受這裡影響。"""
import json
import os
import queue
import subprocess
import threading
import time

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0) | (0x4000 if os.name == "nt" else 0)      # 背景轉檔用較低優先權，不搶剪輯的速度
_V, _RUN, _LOCK = {}, set(), threading.Lock()


def cached(key, fn, ttl=30, wait=1.5, default=None):
    """先回上一次的結果，過期就在背景更新。第一次最多等 wait 秒"""
    def work():
        try:
            _V[key] = (time.time(), fn())
        except Exception:  # noqa: BLE001
            _V[key] = (time.time(), default)
        finally:
            _RUN.discard(key)
    v = _V.get(key)
    if v and time.time() - v[0] < ttl:
        return v[1]
    with _LOCK:
        go = key not in _RUN
        _RUN.add(key)
    if go:
        threading.Thread(target=work, daemon=True).start()
    if v:
        return v[1]
    end = time.time() + wait
    while key in _RUN and time.time() < end:
        time.sleep(.01)
    return _V[key][1] if key in _V else default


def drop(*keys):
    for k in keys:
        _V.pop(k, None)


# ------------------------------------------------------------------ 素材
_A = {}


def assets(work):
    """assets.json，檔案沒變就不重讀"""
    p = os.path.join(work, "assets.json")
    try:
        m = os.stat(p).st_mtime_ns
        if _A.get("k") != (p, m):
            with open(p, encoding="utf-8") as f:
                _A.update(v=json.load(f), k=(p, m))
        return _A["v"]
    except (OSError, ValueError):
        return {}


def thumb(src, out, size=360):
    """去背圖的小圖（清單用）"""
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        from PIL import Image
        os.makedirs(os.path.dirname(out), exist_ok=True)
        im = Image.open(src).convert("RGBA")
        im.thumbnail((size, size))
        tmp = f"{out}.{threading.get_ident()}.tmp"
        im.save(tmp, "WEBP", quality=82, method=2)
        os.replace(tmp, out)
    return out


# ------------------------------------------------------------------ 預覽用的小影片
Q, WANT, BAD, HEAVY = queue.Queue(), set(), set(), {}


def pv_path(work, key):
    return os.path.join(work, "asset_pv", key + ".mp4")


def _probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,avg_frame_rate", "-of", "json", p], capture_output=True, text=True, creationflags=NOWIN)
    s = json.loads(r.stdout)["streams"][0]
    n, d = (s.get("avg_frame_rate") or "30/1").split("/")
    return s["width"], s["height"], s["codec_name"], float(n) / max(1.0, float(d))


def pv_need(work, a):
    """→ None 不需要、False 還沒做好、True 做好了"""
    k = a.get("key")
    if a.get("type") != "video" or a.get("alpha") or a.get("motion") or k in BAD:
        return None
    if os.path.exists(pv_path(work, k)):
        return True
    if k not in HEAVY:
        try:
            w, h, c, f = _probe(a["path"])
            HEAVY[k] = min(w, h) > 760 or c not in ("h264", "vp8", "vp9") or f > 61
        except Exception:  # noqa: BLE001
            HEAVY[k] = False
    return False if HEAVY[k] else None


def pv_make(work, a):
    if pv_need(work, a) is False and a["key"] not in WANT:
        WANT.add(a["key"])
        Q.put((work, a["key"], a["path"]))


def _worker():
    while True:
        work, k, src = Q.get()
        out = pv_path(work, k)
        tmp = out[:-4] + ".tmp.mp4"
        os.makedirs(os.path.dirname(out), exist_ok=True)
        base = ["-vf", "scale='if(gt(iw,ih),-2,540)':'if(gt(iw,ih),540,-2)',fps=30,format=yuv420p", "-g", "15", "-bf", "0", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", tmp]
        ok = False
        for hw, enc in ((["-hwaccel", "cuda"], ["-c:v", "h264_nvenc", "-preset", "p3", "-cq", "27", "-b:v", "0"]), ([], ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26"])):
            try:
                r = subprocess.run(["ffmpeg", "-v", "error", "-y", *hw, "-i", src, "-map", "0:v:0", "-map", "0:a:0?", *enc, *base], stdin=subprocess.DEVNULL, capture_output=True, creationflags=NOWIN, timeout=3600)
                ok = r.returncode == 0 and os.path.getsize(tmp) > 1000
            except (OSError, subprocess.SubprocessError):
                ok = False
            if ok:
                break
        try:
            if ok:
                os.replace(tmp, out)
            elif os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            ok = False
        if not ok:
            BAD.add(k)                                  # 做不出來就繼續用原檔
        WANT.discard(k)


threading.Thread(target=_worker, daemon=True).start()
