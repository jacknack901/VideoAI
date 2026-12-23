"""美顏：在本機追蹤臉（track，記在 work\\faces.json），輸出時逐格處理（render）。不用 AI 用量。
預覽在 editor/fx.js 用顯示卡即時算，公式和這裡的 paint 一樣，改一邊要改另一邊。
臉的座標以畫面高度為 1；S 是兩眼距離和眼睛到嘴巴距離取大的，所有範圍都用 S 的倍數，遠近都一樣。
"""
import hashlib
import json
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import studio as ST

MODEL = os.path.join(ST.BASE, "fx", "yunet.onnx")          # OpenCV Zoo 的 YuNet（MIT 授權）
VER, FPS, Q = 2, 10, 256
KEYS = {"smooth": "磨皮", "white": "亮白", "rosy": "紅潤", "bright": "亮眼", "eye": "大眼", "slim": "瘦臉"}
PRESETS = {"off": ("不用", {}), "soft": ("自然", dict(smooth=45, white=20, rosy=12, bright=15)), "cam": ("上鏡", dict(smooth=60, white=32, rosy=18, bright=28, eye=15, slim=22)),
           "full": ("明顯", dict(smooth=85, white=50, rosy=28, bright=45, eye=35, slim=45))}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clean(b):
    b = b if isinstance(b, dict) else {}
    out = {}
    for k in KEYS:
        try:
            out[k] = max(0, min(100, int(round(float(b.get(k, 0))))))
        except (TypeError, ValueError):
            out[k] = 0
    return out


def active(b):
    return any(clean(b).values())


# ------------------------------------------------------------------ 追蹤
def detector(w, h):
    import cv2
    m = np.fromfile(MODEL, np.uint8)                        # 路徑有中文時 OpenCV 讀不到檔，所以自己讀
    return cv2.FaceDetectorYN.create("onnx", m, np.empty(0, np.uint8), (w, h), .7, .3, 20)


def faces_in(det, im):
    """→ [[兩眼 x1 y1 x2 y2, 嘴巴 x y, 膚色 r g b]]，座標以高度為 1"""
    h, w = im.shape[:2]
    _, r = det.detect(im)
    out = []
    for f in r if r is not None else []:
        p = f[4:14].reshape(5, 2)
        e = p[:2][np.argsort(p[:2, 0])]
        m = p[3:5].mean(0)
        ec = e.mean(0)
        S = max(np.linalg.norm(e[1] - e[0]), np.linalg.norm(m - ec))
        if S < 5 or f[14] < .7:
            continue
        c = ec + (m - ec) * .45                             # 兩頰和鼻子附近取膚色
        x0, x1, y0, y1 = int(max(0, c[0] - .6 * S)), int(min(w, c[0] + .6 * S)), int(max(0, c[1] - .22 * S)), int(min(h, c[1] + .3 * S))
        q = im[y0:y1, x0:x1].reshape(-1, 3)
        if len(q) < 12:
            continue
        s = np.median(q, 0)[::-1] / 255
        if not (s[0] > s[2] - .02 and s[0] > .15):           # 不是膚色（公仔、海報、藍光）就不處理
            continue
        out.append([*(e / h).ravel(), *(m / h), *s])
    return out


def size(f):
    ec = (np.array(f[:2]) + f[2:4]) / 2
    return max(np.hypot(f[2] - f[0], f[3] - f[1]), np.linalg.norm(np.array(f[4:6]) - ec))


def track(work, clips, say=lambda p: None):
    """整支影片每秒看 10 次 → {v, fps, total, tracks:[{s 第幾格開始, d:[[9 個數字]…]}]}，時間是工作用影片（proxy）的時間"""
    pj = ST._read(os.path.join(work, "proxy.json"), {})
    px = os.path.join(work, "proxy.mp4")
    if isinstance(pj, dict) and pj.get("total") and os.path.exists(px):
        srcs, total = [(px, 0.0)], float(pj["total"])
        offs = pj.get("offsets") or [0]
    else:
        srcs, offs, total = [], [], 0.0
        for c in clips:
            srcs.append((c["path"], total))
            offs.append(total)
            total += c["duration"]
    v0 = clips[0]
    W, H = (640, 360) if v0["w"] >= v0["h"] else (360, 640)
    live, done = [], []
    cuts = {int(round(o * FPS)) for o in offs}
    for src, off in srcs:
        pr = subprocess.Popen([ST.FF, "-v", "error", "-i", src, "-an", "-vf", f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=disable,format=bgr24", "-f", "rawvideo", "-"],
                              stdout=subprocess.PIPE, creationflags=NOWIN)
        det, i = detector(W, H), int(round(off * FPS))
        while True:
            b = pr.stdout.read(W * H * 3)
            if len(b) < W * H * 3:
                break
            if i in cuts:
                done += live
                live = []
            left = faces_in(det, np.frombuffer(b, np.uint8).reshape(H, W, 3))
            for t in live:
                if not left:
                    break
                a = t["d"][-1]
                dd = [np.hypot((a[0] + a[2] - f[0] - f[2]) / 2, (a[1] + a[3] - f[1] - f[3]) / 2) / size(a) + 1.5 * abs(np.log(size(f) / size(a))) for f in left]
                k = int(np.argmin(dd))
                gap = i - t["e"]
                if dd[k] < 1.0 + .25 * gap:
                    f = left.pop(k)
                    for g in range(1, gap):                 # 漏掉的幾格補起來
                        t["d"].append([x + (y - x) * g / gap for x, y in zip(a, f)])
                    t["d"].append(f)
                    t["e"] = i
            live += [{"s": i, "e": i, "d": [f]} for f in left]
            done += [t for t in live if i - t["e"] > 6]
            live = [t for t in live if i - t["e"] <= 6]
            i += 1
            if i % 50 == 0:
                say(min(.99, i / FPS / max(1, total)))
        pr.wait()
    done += live
    done = [t for t in done if len(t["d"]) >= 6]
    big = np.percentile(np.concatenate([[size(f) for f in t["d"]] for t in done]), 85) if done else 0
    out = []
    g = np.array([.06, .24, .4, .24, .06])
    for t in sorted(done, key=lambda t: t["s"]):
        d = np.array(t["d"])
        if np.median([size(f) for f in d]) < max(.02, big * .4):          # 背景的海報、公仔
            continue
        p = np.pad(d, ((2, 2), (0, 0)), "edge")
        d = sum(p[k:len(p) - 4 + k] * g[k] for k in range(5))             # 抖動去掉
        n = min(15, len(d))                                                # 膚色變化要慢
        q = np.pad(d[:, 6:], ((n, n), (0, 0)), "edge")
        cs = np.cumsum(np.vstack([np.zeros(3), q]), 0)
        d[:, 6:] = ((cs[2 * n + 1:] - cs[:-2 * n - 1]) / (2 * n + 1))[:len(d)]
        out.append({"s": t["s"], "d": np.round(d, 4).tolist()})
    r = {"v": VER, "fps": FPS, "total": round(total, 2), "tracks": out}
    tmp = os.path.join(work, "faces.json.tmp")
    with open(tmp, "w") as f:
        json.dump(r, f, separators=(",", ":"))
    os.replace(tmp, os.path.join(work, "faces.json"))
    return r


def load(work):
    r = ST._read(os.path.join(work, "faces.json"), {})
    return r if r.get("v") == VER else None


def at(tracks, t):
    """這一刻的臉 → [(9 個數字, 淡入淡出 0~1)]"""
    x, out = t * FPS, []
    for k in tracks:
        n = len(k["d"])
        p = x - k["s"]
        if p < -1 or p > n:
            continue
        w = min(1.0, (p + 1) / 2, (n - p) / 2)
        q = min(max(p, 0), n - 1)
        i = min(int(q), n - 1)
        a, b = k["d"][i], k["d"][min(i + 1, n - 1)]
        if w > 0:
            out.append(([u + (v - u) * (q - i) for u, v in zip(a, b)], w))
    return out


# ------------------------------------------------------------------ 處理一張臉（和 fx.js 一樣）
def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def clip(z):
    return np.clip(z, 0, 1, out=z)


def paint(im, x0, y0, H, f, w, P):
    """im：這張臉附近的畫面（float32 rgb 0~1），左上角在 (x0,y0)，H 是整張畫面高度。回傳處理好的"""
    import cv2
    h_, w_ = im.shape[:2]
    e1, e2, mo = np.array(f[0:2]) * H, np.array(f[2:4]) * H, np.array(f[4:6]) * H
    ec = (e1 + e2) / 2
    v = mo - ec
    S = max(np.hypot(*(e2 - e1)), np.hypot(*v))
    d = v / (np.hypot(*v) + 1e-6)
    r = np.array([d[1], -d[0]])
    eyes = [(float((c - ec) @ r / S), float((c - ec) @ d / S)) for c in (e1, e2)]
    S, d, r, ec = float(S), d.tolist(), r.tolist(), ec.tolist()               # 用一般的數字，numpy 才會一直用 float32 算
    k = min(Q, max(w_, h_))
    lw, lh = max(8, round(w_ * k / max(w_, h_))), max(8, round(h_ * k / max(w_, h_)))
    lo = cv2.resize(im, (lw, lh), interpolation=cv2.INTER_AREA)
    gx, gy = np.meshgrid(x0 + (np.arange(lw, dtype=np.float32) + .5) * w_ / lw, y0 + (np.arange(lh, dtype=np.float32) + .5) * h_ / lh)
    qx, qy = (gx - ec[0]) / S, (gy - ec[1]) / S
    X, Y = qx * r[0] + qy * r[1], qx * d[0] + qy * d[1]                    # 臉的座標：兩眼中間是 0，嘴巴大約在 (0,1)
    rad = max(1, int(round(.11 * S * lw / w_)))
    bx = lambda z: cv2.blur(z, (2 * rad + 1, 2 * rad + 1), borderType=cv2.BORDER_REPLICATE)  # noqa: E731
    m = bx(lo)
    var = np.maximum(bx(lo * lo) - m * m, 0)
    A = var / (var + .0045)
    B = bx(m * (1 - A))
    A = bx(A)
    # 膚色遮罩：離這張臉的膚色越遠越不處理（頭髮、衣服、背景）
    sk = np.array(f[6:9], np.float32)
    cb = lambda c: (-.1146 * c[..., 0] - .3854 * c[..., 1] + .5 * c[..., 2], .5 * c[..., 0] - .4542 * c[..., 1] - .0458 * c[..., 2])  # noqa: E731
    (u, t), (u0, t0) = cb(m), map(float, cb(sk))
    ym, y0_ = m @ np.array([.2126, .7152, .0722], np.float32), float(sk @ [.2126, .7152, .0722])
    skin = np.exp(-((u - u0) ** 2 + (t - t0) ** 2) / .0032) * sstep(.3, .62, ym / max(.05, y0_))
    ell = np.sqrt((X / 1.25) ** 2 + ((Y - .4) / 1.6) ** 2)
    m1 = 1 - sstep(.72, 1.05, ell)
    m2 = 1 - sstep(.7, 1.0, np.sqrt(X ** 2 + (Y - .5) ** 2) / 2.1)
    ex = [np.exp(-(((X - a) / .34) ** 2 + ((Y - b) / .2) ** 2)) for a, b in eyes]
    lip = np.exp(-((X / .5) ** 2 + ((Y - 1) / .2) ** 2))
    keep = np.clip(1 - 1.0 * (ex[0] + ex[1]) - .75 * lip, 0, 1)
    ms, mw = m1 * skin * keep * (P["smooth"] / 100 * .92 * w), m2 * skin * w
    me = np.clip(sum(np.exp(-(((X - a) / .2) ** 2 + ((Y - b) / .11) ** 2)) for a, b in eyes), 0, 1) * (P["bright"] / 100 * w)
    big = lambda z: cv2.resize(z.astype(np.float32), (w_, h_), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    out = im                                                 # 係數在小圖算好再放大，大畫面只做乘加，4K 也快
    if P["smooth"]:
        ms = ms[..., None]
        out = cv2.add(cv2.multiply(out, big(1 + ms * (A - 1))), big(ms * B))
    a, b = P["white"] / 100, P["rosy"] / 100
    g = np.array([.62 * a + .22 * b, .60 * a - .10 * b, .70 * a + .02 * b], np.float32)
    if a or b or P["bright"]:
        kk = big(mw[..., None] * g + me[..., None] * .7)
        out = cv2.add(out, cv2.multiply(kk, cv2.subtract(out, cv2.multiply(out, out))))
    if P["slim"] or P["eye"]:
        dx, dy = np.zeros_like(X), np.zeros_like(X)
        if P["slim"]:
            t_ = np.clip(1 - (X / 1.9) ** 2 - ((Y - 1.0) / 1.6) ** 2, 0, 1)
            dx += X * (P["slim"] / 100 * .17 * w) * t_ * t_ * sstep(.15, .95, np.abs(X)) * sstep(-.1, .9, Y)
        if P["eye"]:
            for a, b in eyes:
                z = np.clip(1 - ((X - a) ** 2 + (Y - b) ** 2) / .42 ** 2, 0, 1) ** 2 * (P["eye"] / 100 * .2 * w)
                dx -= (X - a) * z
                dy -= (Y - b) * z
        mx, my = big((dx * r[0] + dy * d[0]) * S), big((dx * r[1] + dy * d[1]) * S)
        mx += np.arange(w_, dtype=np.float32)
        my += np.arange(h_, dtype=np.float32)[:, None]
        out = cv2.remap((clip(out) * 255 + .5).astype(np.uint8), mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) * (1 / 255)
    return out


def box(f, W, H):
    """這張臉要處理的範圍（像素，偶數）"""
    ec = np.array([(f[0] + f[2]) / 2, (f[1] + f[3]) / 2]) * H
    v = np.array(f[4:6]) * H - ec
    S = max(np.hypot(f[2] - f[0], f[3] - f[1]) * H, np.hypot(*v))
    c, R = ec + v / (np.hypot(*v) + 1e-6) * .5 * S, 2.15 * S
    e = lambda x, m: int(min(max(0, x), m)) // 2 * 2  # noqa: E731
    return e(c[0] - R, W), e(c[1] - R, H), e(c[0] + R + 1, W), e(c[1] + R + 1, H)


_y, _u, _v = 1 / 219, 1 / 224, 1 / 224                         # bt709，電視範圍
TO_RGB = np.array([[_y, 0, 1.5748 * _v, -16 * _y - 1.5748 * 128 * _v], [_y, -.18732 * _u, -.46812 * _v, -16 * _y + (.18732 + .46812) * 128 * _u], [_y, 1.8556 * _u, 0, -16 * _y - 1.8556 * 128 * _u]], np.float32)
_w = np.array([.2126, .7152, .0722])
TO_YUV = np.vstack([np.append(_w * 219, 16.5), np.append((np.array([0, 0, 1]) - _w) / 1.8556 * 224, 128.5), np.append((np.array([1, 0, 0]) - _w) / 1.5748 * 224, 128.5)]).astype(np.float32)


def frame(buf, W, H, faces, P):
    """直接改 yuv420p 的一張畫面，只動臉附近，其他地方一個位元都不變"""
    import cv2
    Yp = buf[:W * H].reshape(H, W)
    U, V = buf[W * H:W * H * 5 // 4].reshape(H // 2, W // 2), buf[W * H * 5 // 4:].reshape(H // 2, W // 2)
    for f, w in faces:
        a, b, c, d = box(f, W, H)
        if c - a < 24 or d - b < 24:
            continue
        sz = (c - a, d - b)
        yuv = cv2.merge([Yp[b:d, a:c], *[cv2.resize(p[b // 2:d // 2, a // 2:c // 2], sz, interpolation=cv2.INTER_LINEAR) for p in (U, V)]])
        im = clip(cv2.transform(yuv.astype(np.float32), TO_RGB))
        o = cv2.transform(clip(paint(im, a, b, H, f, w, P)), TO_YUV)
        o = o.astype(np.uint8)                                  # 係數裡已經加了 0.5，等於四捨五入；範圍不會超過 16~240
        y, u, v = cv2.split(o)
        Yp[b:d, a:c] = y
        hs = (sz[0] // 2, sz[1] // 2)
        for p, q in ((U, u), (V, v)):
            p[b // 2:d // 2, a // 2:c // 2] = cv2.resize(q, hs, interpolation=cv2.INTER_AREA)


# ------------------------------------------------------------------ 輸出：處理切好的片段
def one(src, dst, t0, tracks, P, enc):
    """t0：這個片段在工作用影片的第幾秒"""
    j = json.loads(subprocess.run([ST.FP, "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", src], capture_output=True, text=True, creationflags=NOWIN).stdout)["streams"][0]
    W, H = j["width"], j["height"]
    a, b = j["r_frame_rate"].split("/")
    fps = float(a) / float(b)
    n = W * H * 3 // 2
    rd = subprocess.Popen([ST.FF, "-v", "error", "-i", src, "-an", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    wr = subprocess.Popen([ST.FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", j["r_frame_rate"], "-color_range", "tv", "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a?", "-c:a", "copy", *enc,
                           "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", dst], stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    err = []
    th = threading.Thread(target=lambda: err.append(wr.stderr.read()), daemon=True)
    th.start()
    i = 0
    try:
        while True:
            buf = rd.stdout.read(n)
            if len(buf) < n:
                break
            fs = at(tracks, t0 + i / fps)
            if fs:
                buf = np.frombuffer(bytearray(buf), np.uint8)
                frame(buf, W, H, fs, P)
                buf = buf.tobytes()
            wr.stdin.write(buf)
            i += 1
        wr.stdin.close()
    except OSError:
        pass
    rd.kill()
    rd.wait()
    th.join(60)
    if wr.wait() or not i:
        raise RuntimeError("美顏處理失敗：" + b"".join(err).decode("utf-8", "replace")[-200:])


def render(files, spans, clips, work, beauty, enc, say=print):
    """files 是照 spans 切好的片段 → 處理過的片段。做過的不重做，沒有臉的直接用原本的"""
    import cv2
    P = clean(beauty)
    r = load(work)
    if not r:
        say("  美顏：先找出臉的位置…")
        r = track(work, clips)
    pj = ST._read(os.path.join(work, "proxy.json"), {})
    offs = pj.get("offsets") if isinstance(pj, dict) else None
    if not offs or len(offs) != len(clips):
        offs = [sum(c["duration"] for c in clips[:i]) for i in range(len(clips))]
    cv2.setNumThreads(2)
    od = os.path.join(work, "segs_face")
    os.makedirs(od, exist_ok=True)
    made, cnt = set(), [0]

    def go(x):
        f, (c, s, e) = x
        t0 = offs[c] + s
        tr = [t for t in r["tracks"] if t["s"] / FPS < t0 + e - s + .2 and (t["s"] + len(t["d"])) / FPS > t0 - .2]
        if tr:
            st = os.stat(f)
            k = hashlib.md5(repr((VER, P, os.path.basename(f), st.st_size, int(st.st_mtime), [(t["s"], len(t["d"]), t["d"][0]) for t in tr], enc)).encode()).hexdigest()[:16]
            o = os.path.join(od, k + ".mp4")
            made.add(k + ".mp4")
            if not os.path.exists(o):
                one(f, o + ".part.mp4", t0, tr, P, enc)
                os.replace(o + ".part.mp4", o)
            f = o
        cnt[0] += 1
        if cnt[0] % 10 == 0 or cnt[0] == len(files):
            say(f"  美顏 {cnt[0]}/{len(files)} 個片段")
        return f
    with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) // 2))) as ex:
        out = list(ex.map(go, zip(files, spans)))
    old = sorted((os.path.join(od, f) for f in os.listdir(od) if f not in made), key=os.path.getmtime)
    for f in old[:-150]:
        try:
            os.remove(f)
        except OSError:
            pass
    return out
