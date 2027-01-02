# -*- coding: utf-8 -*-
"""背景音樂要避開的地方：插入或蓋上去的影片自己有聲音時停、使用者指定的句子停、原片本來就有音樂的地方停。
studio.json：bgm_skip（總開關）、bgm_mute [{id,c,s,e,auto}]（原片的秒數）。marks、placements 的 bgm="on" 是這一段照樣播。
預覽（ai.js 的 bsRanges）和輸出（finish.py）的算法要一起改。"""
import os
import re
import subprocess
import threading

import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
JOB = {"running": False, "msg": "", "err": "", "n": None}
_L, _BUSY = threading.RLock(), set()
DOWN, UP, JOIN = .30, .60, 1.5          # 淡出、淡入幾秒；兩段空檔比 JOIN 短就不要讓音樂跑出來一下又停


# ------------------------------------------------------------------ 這個檔案有沒有聲音
def _file(work):
    return os.path.join(work, "bgm_skip.json")


def measure(path):
    """有聲音軌而且聽得到"""
    r = subprocess.run([ST.FF, "-hide_banner", "-nostats", "-i", path, "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NOWIN).stderr
    a, b = re.search(r"mean_volume: (-?[\d.]+) dB", r), re.search(r"max_volume: (-?[\d.]+) dB", r)
    return bool(a and b and float(a.group(1)) > -55 and float(b.group(1)) > -36)


def heard(work, key, path):
    c = ST._read(_file(work), {}).get("snd", {})
    if key in c:
        return c[key]
    v = measure(path)
    with _L:
        d = ST._read(_file(work), {})
        d.setdefault("snd", {})[key] = v
        ST._write(_file(work), d)
    return v


def state(work, assets, marks, pls):
    """剪輯器用：哪些素材有聲音（還沒量過的在背景量）"""
    c = ST._read(_file(work), {}).get("snd", {})
    use = {m.get("key") for m in marks if m.get("kind") == "insert"} | {p["key"] for p in pls if p.get("source") != "removed"}
    todo = [(k, assets[k]["path"]) for k in use if k in assets and k not in c and k not in _BUSY and assets[k].get("type") == "video" and not assets[k].get("alpha") and os.path.exists(assets[k]["path"])]
    if todo:
        _BUSY.update(k for k, _ in todo)

        def go():
            for k, p in todo:
                try:
                    heard(work, k, p)
                except Exception as e:  # noqa: BLE001
                    print("量聲音略過：", e, flush=True)
                _BUSY.discard(k)
        threading.Thread(target=go, daemon=True).start()
    return {"snd": {k: c[k] for k in use if k in c}, "job": dict(JOB)}


# ------------------------------------------------------------------ 要停的範圍（成品時間）
def join(L):
    out = []
    for a, b in sorted((max(0.0, a), b) for a, b in L if b - a > .05):
        if out and a - out[-1][1] < JOIN:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in out]


def ranges(set_, spans, ins, covers, lead=0.0, more=()):
    """ins：[(主片時間, 秒數, 有沒有聲音)] 照先後；covers：[(主片時間, 秒數)] 有聲音的；more：已經是成品時間的。→ [(開始, 結束)]"""
    at = lambda o, eq: lead + o + sum(d for t, d, _ in ins if t < o - .02 or eq and t <= o + .02)  # noqa: E731
    L, acc = list(more), 0.0
    if set_.get("bgm_skip", True):
        for t, d, on in ins:
            if on:
                L.append((lead + t + acc, lead + t + acc + d))
            acc += d
        L += [(at(o, True), at(o + d, False)) for o, d in covers]
    for m in set_.get("bgm_mute") or []:
        o = 0.0
        for c, s, e in spans:
            a, b = max(s, m["s"]), min(e, m["e"])
            if c == m["c"] and b - a > .05:
                L.append((at(o + a - s, True), at(o + b - s, False)))
            o += e - s
    return join(L)


def expr(L):
    """ffmpeg 的 volume：在範圍前淡出、範圍後淡入"""
    return "*".join(f"(1-clip((t-{max(0.0, a - DOWN + .05):.3f})/{DOWN},0,1)*clip(({b + UP - .05:.3f}-t)/{UP},0,1))" for a, b in L) or "1"


def filt(L):
    return f"asetnsamples=n=480,volume='{expr(L)}':eval=frame" if L else "anull"


LIFT = 5.0                                                       # 展示段音樂放大幾倍（14 dB）。ai.js 的 bsLift 要一起改


def lifts(set_, spans, mute, ins, lead=0.0):
    """現場聲音關掉、沒人講話的段落（2 秒以上）→ 成品的 [(開始, 結束)]，那裡音樂是主角，要聽得清楚"""
    if not set_.get("bgm_lift", True) or not mute:
        return []
    at = lambda o: lead + o + sum(d for t, d, _ in ins if t <= o + .02)  # noqa: E731
    o, L = 0.0, []
    for c, s, e in spans:
        if any(m[0] == c and min(e, m[2]) - max(s, m[1]) > .6 * (e - s) for m in mute):
            if L and at(o) - L[-1][1] < .1:
                L[-1][1] = at(o) + e - s
            else:
                L.append([at(o), at(o) + e - s])
        o += e - s
    return [(round(a, 3), round(b, 3)) for a, b in L if b - a >= 2]


def lift_filt(L):
    """前 0.1 秒放大，結束前 0.5 秒收回來，不會壓到下一句話"""
    if not L:
        return "anull"
    return "asetnsamples=n=480,volume='1+%.2f*(%s)':eval=frame" % (LIFT - 1, "+".join(f"clip((t-{a - .05:.3f})/.1,0,1)*clip(({b:.3f}-t)/.5,0,1)" for a, b in L))


# ------------------------------------------------------------------ 找原片本來就有的音樂（CED-tiny，在本機跑）
def _feats(x, B, W):
    import numpy as np
    x = np.pad(x, 256, mode="reflect")
    i = np.arange(512)[None] + 160 * np.arange(1 + (len(x) - 512) // 160)[:, None]
    m = 10 * np.log10(np.maximum((np.abs(np.fft.rfft(x[i] * W, axis=1)) ** 2) @ B.T, 1e-10))
    return np.maximum(m, m.max() - 120).T.astype(np.float32)


def scan(wav, say=lambda f: None, win=5.0, hop=2.5):
    """→ [(開始, 結束)] 有音樂的地方"""
    import wave
    import numpy as np
    import onnxruntime as ort
    f = np.linspace(0, 8000, 257)
    p = 700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + 8000 / 700), 66) / 2595) - 1)
    d, s = np.diff(p), p[:, None] - f[None]
    B, W = np.maximum(0, np.minimum(-s[:-2] / d[:-1, None], s[2:] / d[1:, None])), np.hanning(513)[:512]
    with open(os.path.join(BASE, "fx", "music.onnx"), "rb") as h:       # 路徑有中文時，直接給檔名會開不起來
        S = ort.InferenceSession(h.read(), providers=["CPUExecutionProvider"])
    w = wave.open(wav)
    r, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
    if r != 16000 or w.getsampwidth() != 2:
        raise RuntimeError("聲音格式不對，請重新做一次粗剪")
    N, H, P, i = int(win * r), int(hop * r), [], 0
    while i == 0 or i + N // 2 < n:
        w.setpos(i)
        x = np.frombuffer(w.readframes(min(N, n - i)), np.int16).astype(np.float32).reshape(-1, ch)[:, 0] / 32768
        x = np.pad(x, (0, max(0, N - len(x))))
        P.append(float(S.run(None, {"feats": _feats(x, B, W)[None]})[0][0, 137]) if np.sqrt((x ** 2).mean()) > 1e-3 else 0.0)
        i += H
        say(min(1.0, i / n))
    w.close()
    q = np.convolve(np.pad(P, 1, mode="edge"), [.25, .5, .25], "valid")      # q[k] 對到 k*hop+win/2
    out, on = [], None
    for k, v in enumerate(q):
        if v > (.10 if on is not None else .22):
            on = k if on is None else on
        elif on is not None:
            out.append((on, k - 1))
            on = None
    if on is not None:
        out.append((on, len(q) - 1))
    T, m = n / r, []
    for a, b in out:                                             # 中間只斷一下的接起來
        if m and a - m[-1][1] <= 4:
            m[-1] = (m[-1][0], b)
        else:
            m.append((a, b))
    out = m
    return [(round(0.0 if a == 0 else a * hop + win / 2 - hop / 2, 2), round(T if b == len(q) - 1 else b * hop + win / 2 + hop / 2, 2)) for a, b in out if b > a or q[a] > .6]


def find(work, clips):
    """背景工作：每段原片都聽一遍，找到的放進 bgm_mute（使用者自己加的不動）"""
    if JOB["running"]:
        return
    JOB.update(running=True, msg="聽原片…", err="", n=None)

    def go():
        try:
            got, tot, base = [], sum(c["duration"] for c in clips) or 1, 0.0
            for i, c in enumerate(clips):
                f = os.path.join(work, f"clip{i}.wav")
                if os.path.exists(f):
                    got += [{"id": f"mu{i}_{int(a * 100)}", "c": i, "s": a, "e": b, "auto": True} for a, b in scan(f, lambda x, b_=base, c_=c: JOB.update(msg=f"聽原片 {int((b_ + x * c_['duration']) / tot * 100)}%"))]
                base += c["duration"]
            mine = [m for m in ST.settings(work)["bgm_mute"] if not m.get("auto")]
            ST.save_settings(work, {"bgm_mute": mine + got})
            JOB.update(n=len(got))
        except Exception as e:  # noqa: BLE001
            JOB.update(err=str(e)[:200] or type(e).__name__)
        JOB.update(running=False, msg="")
    threading.Thread(target=go, daemon=True).start()
