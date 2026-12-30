"""畫面穩不穩：量每一支素材的晃動（手抖、甩一下），剪片時只用穩的地方。都在本機算，讀小影片 proxy_c*.mp4，結果記在 work\\shake"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import studio as ST

VER = 1
JIT, SWING = .35, 18                                             # 抖（畫面寬的 %）、甩（% / 秒²）超過就不要用。站長說晃的兩支是 2.4／97、5.1／155
BASE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _path(work, c):
    return os.path.join(work, "shake", f"{VER}_{c}.npy")


def _scan(src, out):
    """一格一格比：整個畫面移了多少、轉了多少"""
    import cv2
    import numpy as np
    cv2.setNumThreads(1)
    v, prev, L = cv2.VideoCapture(src), None, []
    fps = v.get(cv2.CAP_PROP_FPS) or 30
    while True:
        ok, f = v.read()
        if not ok:
            break
        g, d = cv2.cvtColor(cv2.resize(f, (480, round(f.shape[0] * 480 / f.shape[1]))), cv2.COLOR_BGR2GRAY), (0, 0, 0)
        if prev is not None:
            k = cv2.goodFeaturesToTrack(prev, 150, .01, 10)
            if k is not None and len(k) > 12:
                n, s, _ = cv2.calcOpticalFlowPyrLK(prev, g, k, None, winSize=(21, 21), maxLevel=3)
                s, mid = s.ravel() > 0, np.float32([g.shape[1] / 2, g.shape[0] / 2])
                if s.sum() > 10:
                    M, _ = cv2.estimateAffinePartial2D(k[s] - mid, n[s] - mid, ransacReprojThreshold=1.5)
                    if M is not None:
                        d = (M[0, 2] / 4.8, M[1, 2] / 4.8, np.degrees(np.arctan2(M[1, 0], M[0, 0])))
        L.append(d)
        prev = g
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part.npy"
    np.save(tmp, np.array([[fps, 0, 0], *L], np.float32))
    os.replace(tmp, out)


def scan(work, n, say=lambda m: None):
    """量全部素材（量過的不重量）"""
    todo = [c for c in range(n) if not os.path.exists(_path(work, c)) and os.path.exists(os.path.join(work, f"proxy_c{c}.mp4"))]
    if not todo:
        return
    done = [0]

    def one(c):
        subprocess.run([sys.executable, os.path.join(BASE, "steady.py"), os.path.join(work, f"proxy_c{c}.mp4"), _path(work, c)], cwd=BASE, stdin=subprocess.DEVNULL, capture_output=True, timeout=900, creationflags=NOWIN)
        done[0] += 1
        say(f"找晃到的畫面… {done[0]}／{len(todo)}")
    with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        list(ex.map(one, todo))


def _gauss(x, s, odd=True):
    import numpy as np
    r = int(s * 4) + 1
    k = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2)
    r = min(r, len(x) - 1)                                       # 頭尾照原本的方向延伸：慢慢平移的時候才不會當成甩
    k = k[len(k) // 2 - r:len(k) // 2 + r + 1]
    return np.convolve(np.pad(x, r, "reflect", reflect_type="odd" if odd else "even"), k / k.sum(), "valid")


def curve(work, c, cache={}):  # noqa: B006
    """→ (每秒幾格, 抖, 甩)；沒量過是 None"""
    import numpy as np
    p = _path(work, c)
    if not os.path.exists(p):
        return None
    k = (p, os.path.getmtime(p))
    if k not in cache:
        a = np.load(p)
        fps, a = float(a[0, 0]), a[1:].astype(float)
        if len(a) < 8:
            return None
        a[0] = a[1]                                              # 第一格沒有前一格可以比
        u = fps / 30
        P = np.cumsum(a, 0)
        res = [P[:, i] - _gauss(P[:, i], 7 * u) for i in range(3)]
        jit = np.sqrt(_gauss(res[0] ** 2 + res[1] ** 2, 7 * u, False)) + .6 * np.sqrt(_gauss(res[2] ** 2, 7 * u, False))
        V = np.stack([_gauss(a[:, i], 4 * u) for i in (0, 1)], 1) * fps
        cache[k] = fps, jit, np.hypot(*(np.gradient(V, axis=0) * fps).T)
    return cache[k]


def shaky(work, c, s, e):
    """這一段晃不晃 → (幾倍於上限, 最晃的那一秒)；沒量過是 (0, s)"""
    q = curve(work, c)
    if q is None:
        return 0.0, s
    import numpy as np
    fps, j, w = q
    a, b = int(s * fps) + 1, max(int(s * fps) + 2, int(e * fps))
    x = np.maximum(j[a:b] / JIT, w[a:b] / SWING)
    return (float(x.max()), s + int(np.argmax(x)) / fps) if len(x) else (0.0, s)


def calm(work, c, least=1.8):
    """穩的地方 → [[起, 迄]]"""
    q = curve(work, c)
    if q is None:
        return []
    fps, j, w = q
    ok, out, k = (j < JIT) & (w < SWING), [], 0
    while k < len(ok):
        m = k
        while m < len(ok) and ok[m] == ok[k]:
            m += 1
        if ok[k] and (m - k) / fps >= least:
            out.append([round(k / fps + .05, 1), round(m / fps - .05, 1)])
        k = m
    return out


if __name__ == "__main__":
    _scan(sys.argv[1], sys.argv[2])
