"""剪輯器預覽用的「接好的人聲」：一條跟成品一樣長的聲音，接點的做法跟輸出（roughcut._joined）一樣。
以前預覽是主影片自己跳到下一段，每一刀聲音都會斷 0.1～0.3 秒，聽起來像剪得很生硬。現在聲音連續播，畫面跟著它走（editor/sound.js 的 JV）"""
import glob
import hashlib
import json
import os
import subprocess
import threading
import wave

import studio as ST
from roughcut import XF

SR, LOCK = 48000, threading.Lock()


def _raw(work):
    """整條工作檔的聲音（所有原片接在一起），第一次用的時候解開放著。片段之間的空隙記在時間戳記裡，aresample=async 一定要留著，不然越後面差越多"""
    src = os.path.join(work, "proxy.mp4")
    st = os.stat(src)
    f = os.path.join(work, f"_voice2_{st.st_size}_{int(st.st_mtime)}.raw")
    if not os.path.exists(f):
        r = subprocess.run([ST.FF, "-v", "error", "-y", "-i", src, "-map", "0:a:0", "-vn", "-af", "aresample=async=1:min_hard_comp=0.01:first_pts=0", "-ac", "1", "-ar", str(SR), "-f", "s16le", f + ".tmp"],
                           stdin=subprocess.DEVNULL, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise RuntimeError("工作檔的聲音讀不出來")
        for old in glob.glob(os.path.join(glob.escape(work), "_voice*_*.raw")):
            _rm(old)
        os.replace(f + ".tmp", f)
    return f


def _rm(f):
    try:
        os.remove(f)
    except OSError:
        pass


def path(work, k):
    return os.path.join(work, "_voicecut", k + ".wav")


def make(work, spans, mute, offsets):
    """spans：照順序播的 [c, s, e] → 代號（內容一樣就不重做）。沒聲音的實景（mute）是靜音"""
    import numpy as np

    import reel
    spans = [[int(c), round(float(s), 3), round(float(e), 3)] for c, s, e in spans if e > s]
    with LOCK:
        f = _raw(work)
        g = gains(work, spans)
        k = hashlib.md5(json.dumps([1, os.path.basename(f), spans, mute, offsets, sorted(g.items())]).encode()).hexdigest()[:14]
        out = path(work, k)
        if os.path.exists(out):
            os.utime(out)
            return k
        os.makedirs(os.path.dirname(out), exist_ok=True)
        src = np.memmap(f, "<i2", "r")
        q = reel.ranges(spans, mute or [])
        at, edge = 0.0, [0]
        for _, s, e in spans:
            at += e - s
            edge.append(round(at * SR))
        x = round(XF * SR)
        buf = np.zeros(edge[-1] + 2 * x, np.float32)              # 前後各多 x 個，最後切掉
        for i, (c, s, e) in enumerate(spans):
            if any(a - .05 <= edge[i] / SR < b - .05 for a, b in q):
                continue
            n = edge[i + 1] - edge[i]
            a = round((offsets[c] + s) * SR) + 1024 - x             # 工作檔的 AAC 開頭固定多 1024 個取樣
            y = np.zeros(n + 2 * x, np.float32)
            lo, hi = max(0, a), min(len(src), a + n + 2 * x)
            if hi <= lo:
                continue
            y[lo - a:hi - a] = src[lo:hi]
            y *= 10 ** (g.get(c, 0) / 20)
            w = min(2 * x, n)
            r = (np.arange(w, dtype=np.float32) + .5) / w
            join = lambda p, z: p[0] == z[0] and abs(z[1] - p[2]) < .005  # noqa: E731
            y[:w] *= r if i and join(spans[i - 1], spans[i]) else np.sin(r * np.pi / 2)
            y[len(y) - w:] *= r[::-1] if i + 1 < len(spans) and join(spans[i], spans[i + 1]) else np.sin(r[::-1] * np.pi / 2)
            buf[edge[i]:edge[i] + len(y)] += y
        with wave.open(out + ".tmp", "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(np.clip(np.rint(buf[x:len(buf) - x]), -32768, 32767).astype("<i2").tobytes())
        os.replace(out + ".tmp", out)
        for old in sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(out)), "*.wav")), key=os.path.getmtime)[:-4]:
            _rm(old)
        return k


def gains(work, spans):
    """每段原片的講話音量拉到差不多（離鏡頭遠近不同會差到 6、7 dB，接起來忽大忽小）→ {第幾段: dB}。只動有講話的，最多加 6、減 4。
    預覽（make）和輸出（roughcut._joined）用同一份，整支的音量仍然由 finish.py 最後調"""
    import wave as W

    import numpy as np
    try:
        d = json.load(open(os.path.join(work, "phrases.json"), encoding="utf-8"))
        n = {}
        for p in d if isinstance(d, list) else d["phrases"]:
            for w in p["words"]:
                if any(c == w["c"] and s <= w["s"] < e for c, s, e in spans):
                    n[w["c"]] = n.get(w["c"], 0) + 1
        lv = {}
        for c in [c for c, k in n.items() if k >= 6]:
            with W.open(os.path.join(work, f"clip{c}.wav")) as f:
                r, ch, L = f.getframerate(), f.getnchannels(), []
                for k, s, e in spans:
                    if k == c:
                        f.setpos(min(f.getnframes(), int(s * r)))
                        y = np.frombuffer(f.readframes(int((e - s) * r)), "<i2")[::ch].astype(np.float32) / 32768
                        h = r // 25
                        y = y[:len(y) // h * h].reshape(-1, h)
                        L.append(20 * np.log10(np.sqrt((y ** 2).mean(1)) + 1e-6))
            L = np.concatenate(L)
            if len(L) >= 50:
                lv[c] = (float(np.percentile(L, 85)), len(L))
        if len(lv) < 2:
            return {}
        o, half, mid = sorted(lv.values()), sum(k for _, k in lv.values()) / 2, 0.0
        for x, k in o:
            mid, half = x, half - k
            if half <= 0:
                break
        return {c: round(max(-4.0, min(6.0, mid - x)), 1) for c, (x, _) in lv.items() if abs(mid - x) > .7}
    except (OSError, ValueError, KeyError, EOFError, W.Error):
        return {}
