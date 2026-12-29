# -*- coding: utf-8 -*-
"""音效整理：每個音效都做一份「馬上有聲音」的乾淨版，剪輯器預覽和輸出都用同一份。原檔不動。
很多音效是從合輯照整秒切出來的，真正的聲音不在整秒開始，所以會有三種毛病：
  1. 前面有一段空白 → 放上去會慢半拍（咻 1 前面空 0.62 秒，拆盒一刀才 0.27 秒，就晚了兩刀）
  2. 開頭被切到前一個檔案的尾巴、尾巴被切到下一個檔案 → 同一批切出來的（編號連著、存檔時間連著）接回去
  3. 尾巴多了下一個音效的開頭，或開頭留著上一個的尾巴 → 拿掉
另外把大小聲調成差不多，有的原本差 15 dB。
lead 是從聲音開始到最用力那一下的時間（咻是慢慢變大的），放的時候提早這麼多，重音才會剛好落在標記上。
結果在 config\\sfx\\，index.json 記每個檔案；檔案大小或時間變了就重做。改算法 VER 加 1。"""
import hashlib
import json
import os
import re
import subprocess
import threading
import wave

VER = 2
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "config", "sfx")
SR, HOP = 48000, 240                                             # 5 毫秒一格
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
AUD = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")
LOCK = threading.RLock()
_IDX = {"t": None, "d": {}}


def _index():
    p = os.path.join(OUT, "index.json")
    try:
        t = os.path.getmtime(p)
        if t != _IDX["t"]:
            with open(p, encoding="utf-8") as f:
                _IDX.update(t=t, d=json.load(f))
    except (OSError, ValueError):
        pass
    return _IDX["d"]


def _sig(f):
    s = os.stat(f)
    return f"{VER}:{s.st_size}:{int(s.st_mtime)}"


def _key(f):
    return os.path.normcase(os.path.abspath(f)).replace("\\", "/")


def _load(f):
    import numpy as np
    import roughcut as R
    r = subprocess.run([R.FF, "-v", "error", "-i", f, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], stdin=subprocess.DEVNULL, capture_output=True, creationflags=NOWIN, timeout=60)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2) if r.stdout else np.zeros((0, 2), np.float32)


def _env(x):
    import numpy as np
    n = len(x) // HOP
    return 20 * np.log10(np.sqrt((x[:n * HOP].reshape(n, -1) ** 2).mean(1)) + 1e-7) if n else np.zeros(0)


def events(e, gap=.13):
    """音量曲線 → 一聲一聲 [(第幾格, 到第幾格, 最大聲)]。安靜超過 gap 秒就算下一聲"""
    import numpy as np
    if not len(e) or e.max() < -60:
        return []
    on = np.flatnonzero(e > max(-58.0, e.max() - 40))
    out, a = [], on[0]
    for p, q in zip(on, list(on[1:]) + [None]):
        if q is None or q - p > gap * SR / HOP:
            out.append((int(a), int(p) + 1, float(e[a:p + 1].max())))
            a = q
    return out


def _series(fs):
    """同一批切出來的排在一起：編號連著、存檔時間也連著（1.5 秒內）"""
    num = {}
    for f in fs:
        if m := re.match(r"(\d{2,4})[_ ]", os.path.basename(f)):
            num.setdefault(int(m.group(1)), []).append(f)
    mt, nx, has = {f: os.path.getmtime(f) for f in fs}, {}, set()
    for n, L in num.items():
        for f in L:
            c = [g for g in num.get(n + 1, []) if 0 <= mt[g] - mt[f] < 1.5 and g not in has]
            if c:
                nx[f] = min(c, key=lambda g: mt[g] - mt[f])
                has.add(nx[f])
    out = []
    for f in fs:
        if f not in has:
            L = [f]
            while L[-1] in nx:
                L.append(nx[L[-1]])
            out.append(L)
    return out


def _own(X, E):
    """一批連著的檔案 → 每個檔案真正的聲音在整條上的 (起, 迄)，單位是格。拿不準的回 None，用自己檔案裡的"""
    import numpy as np
    L, at = [len(e) for e in E], [0]
    for n in L:
        at.append(at[-1] + n)
    ev = []                                                      # 每個檔案各自找，再把跨過接縫的接起來
    for i, e in enumerate(E):
        for a, b, p in events(e):
            a, b = a + at[i], b + at[i]
            if ev and a - at[i] <= 1 and ev[-1][1] >= at[i] - 1 and i and abs(np.median(E[i - 1][-3:]) - np.median(e[:3])) < 14:
                ev[-1] = (ev[-1][0], b, max(ev[-1][2], p))
            else:
                ev.append((a, b, p))
    own = [[] for _ in E]
    for a, b, p in ev:
        i = int(np.searchsorted(at, a, "right")) - 1
        i = min(i, len(E) - 1)
        if own[i] and i + 1 < len(E) and at[i + 1] - a <= .7 * SR / HOP and b >= at[i + 1] - 2:      # 這個檔案已經有自己的聲音了，結尾又冒出來的是下一個的開頭
            i += 1
        own[i].append((a, b, p))
    for i in range(1, len(E)):                                   # 整個檔案都算成前一個的（中間沒有空隙）：從突然變大聲的地方分開
        if own[i] or not own[i - 1] or own[i - 1][-1][1] < at[i] + 20:
            continue
        a, b, p = own[i - 1][-1]
        e = E[i][:min(b - at[i], int(1.6 * SR / HOP))]
        up = [(float(e[k + 1:k + 5].max() - np.median(e[max(0, k - 20):k])), k) for k in range(4, len(e) - 5)]
        if up and max(up)[0] >= 15:
            k = next(k for v, k in up if v >= max(up)[0] - 3)
            while k < len(e) - 1 and e[k] < np.median(e[max(0, k - 20):k]) + 6:
                k += 1
            z = max(a + 1, at[i] + k - 10)
            own[i - 1][-1] = (a, z, float(np.concatenate(E)[a:z].max()))
            own[i].append((at[i] + k, b, p))
    return at, own


def _pick(evs):
    """一個檔案裡的幾聲 → 要留的 (起, 迄)：頭尾特別小聲的雜音不要"""
    top = max(p for *_, p in evs)
    while len(evs) > 1 and evs[0][2] < top - 20:
        evs = evs[1:]
    while len(evs) > 1 and evs[-1][2] < top - 20:
        evs = evs[:-1]
    return evs[0][0], evs[-1][1]


def _save(f, x, e):
    """x：剪好的聲音；e：它的音量曲線 → 索引裡的一筆"""
    import numpy as np
    n = max(1, min(len(e), int(1.2 * SR / HOP)))
    head = e[:n]
    k = 20                                                       # 100 毫秒的平均，當作聽起來多大聲
    loud = max(float(np.sqrt((x[i * HOP:(i + k) * HOP] ** 2).mean())) for i in range(0, max(1, len(e) - k + 1), 4)) + 1e-9
    peak = float(np.abs(x).max()) + 1e-9
    g = min(10 ** (-15 / 20) / loud, .8 / peak, 10 ** (18 / 20))
    lead = int(np.argmax(head > head.max() - 7)) * HOP / SR      # 開頭 1.2 秒裡第一次接近最大聲
    y = x * g
    fi, fo = min(48, len(y)), min(int(.03 * SR), len(y) // 3)
    y[:fi] *= np.linspace(0, 1, fi)[:, None]
    if fo:
        y[-fo:] *= np.linspace(1, 0, fo)[:, None]
    name = hashlib.md5(f"{_key(f)}|{_sig(f)}".encode()).hexdigest()[:16] + ".wav"
    tmp = os.path.join(OUT, name + ".part")
    with wave.open(tmp, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    os.replace(tmp, os.path.join(OUT, name))
    return {"sig": _sig(f), "f": name, "lead": round(min(lead, .2) if len(y) <= SR else min(lead, .05), 3), "d": round(len(y) / SR, 3), "gain": round(float(20 * np.log10(g)), 1)}


def build(files, say=lambda m: None):
    """整理這些檔案（同一個資料夾的一起給，才接得回去）→ {檔案: 那一筆}"""
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    os.makedirs(OUT, exist_ok=True)
    files = [f for f in files if f.lower().endswith(AUD) and os.path.getsize(f) < 60_000_000]
    done = {}
    with ThreadPoolExecutor(6) as ex:
        for L in _series(files):
            for q in range(0, len(L), 60):                       # 一次最多接 60 個，記憶體才不會太大
                part = L[max(0, q - 1):q + 61]                   # 前後各多帶一個，接縫才完整
                X = list(ex.map(lambda f: _try(_load, f), part))
                X = [x[:len(x) // HOP * HOP] if x is not None else np.zeros((0, 2), np.float32) for x in X]
                E = [_env(x) for x in X]
                at, own = _own(X, E)
                whole = np.concatenate(X)
                we = np.concatenate(E) if E else np.zeros(0)
                for i, f in enumerate(part):
                    if f not in L[q:q + 60]:
                        continue
                    raw = len(X[i]) / SR
                    if not own[i]:                               # 整個檔案都沒有聲音，或只剩別人的碎片：用原檔
                        done[f] = {"sig": _sig(f), "f": "", "lead": 0, "d": round(raw, 3), "why": "沒有聲音" if not events(E[i]) else "分不出來"}
                        continue
                    a, b = _pick(own[i])
                    a0, b0 = max(0, a - 1), min(len(we), b + 4)
                    try:
                        r = _save(f, whole[a0 * HOP:b0 * HOP].copy(), we[a0:b0])
                    except (OSError, ValueError) as err:
                        say(f"{os.path.basename(f)}：{err}")
                        continue
                    done[f] = {**r, "raw": round(raw, 3), "cut": round((a0 - at[i]) * HOP / SR, 3), "end": round((b0 - at[i + 1]) * HOP / SR, 3)}
    with LOCK:
        d = {**{k: v for k, v in _index().items() if v["sig"].startswith(f"{VER}:")}, **{_key(f): v for f, v in done.items()}}
        p = os.path.join(OUT, "index.json")
        with open(p + ".part", "w", encoding="utf-8") as h:
            json.dump(d, h, ensure_ascii=False)
        os.replace(p + ".part", p)
        _IDX.update(t=os.path.getmtime(p), d=d)
    return done


def _try(g, *a):
    try:
        return g(*a)
    except Exception as e:  # noqa: BLE001
        print("音效讀不到：", a[0], repr(e)[:100], flush=True)
        return None


def get(f):
    """→ {file, lead, d}。還沒整理過就整理那個資料夾；整理不了就用原檔"""
    raw = {"file": f, "lead": 0.0, "d": None}
    try:
        for _ in range(2):
            r = _index().get(_key(f))
            if r and r["sig"] == _sig(f) and (not r["f"] or os.path.exists(os.path.join(OUT, r["f"]))):
                return {"file": os.path.join(OUT, r["f"]), "lead": r["lead"], "d": r["d"]} if r["f"] else raw
            with LOCK:
                r = _index().get(_key(f))
                if not (r and r["sig"] == _sig(f)) or not os.path.exists(os.path.join(OUT, r["f"])):
                    d = os.path.dirname(f)
                    build([os.path.join(d, x) for x in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, x))])
    except Exception as e:  # noqa: BLE001                       整理失敗不可以讓音效不見
        print("音效整理略過：", repr(e)[:200], flush=True)
    return raw


def scan(files, say=lambda m: None):
    """還沒整理過的一次整理完（剪輯器打開時在背景跑）→ 新整理了幾個"""
    by = {}
    for f in files:
        r = _index().get(_key(f))
        if os.path.exists(f) and not (r and r["sig"] == _sig(f) and (not r["f"] or os.path.exists(os.path.join(OUT, r["f"])))):
            by.setdefault(os.path.dirname(f), []).append(f)
    n = 0
    for d in by:
        with LOCK:
            n += len(build([os.path.join(d, x) for x in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, x))], say))
    return n


def report(files):
    """→ [[檔名, 原長, 整理後長, 前面拿掉幾秒（負的是從前一個檔案接回來）, 後面, 調幾 dB, 提早幾秒, 問題]]"""
    out = []
    for f in files:
        r = _index().get(_key(f)) or {}
        out.append([os.path.basename(f), r.get("raw"), r.get("d"), r.get("cut"), r.get("end"), r.get("gain"), r.get("lead"), r.get("why") or ("" if r else "還沒整理")])
    return out
