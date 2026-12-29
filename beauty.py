"""美顏：在本機追蹤臉（track，記在 work\\faces.json 和 faces.bin），輸出時逐格處理（render）。不用 AI 用量。
臉用 478 點的網格（fx\\facemesh.onnx，Google MediaPipe，Apache 2.0），一秒 30 次；先由 fx\\yunet.onnx 找到臉在哪（OpenCV Zoo，MIT）。
預覽在 editor/fx.js 用顯示卡即時算，這裡的 MASKS、brushes、shade 和那邊的 masks、brushes、face shader 是同一套公式，改一邊要改另一邊。
座標以畫面高度為 1；S 是兩眼距離和眼睛到嘴巴距離取大的，所有範圍都用 S 的倍數，遠近都一樣。
臉的座標 (X,Y)：兩眼中間是 (0,0)，嘴巴大約 (0,1)，下巴大約 (0,1.9)，額頭頂大約 (0,-1)。
"""
import ctypes as ct
import hashlib
import json
import os
import subprocess
import threading

import numpy as np

import studio as ST

MODEL = os.path.join(ST.BASE, "fx", "yunet.onnx")
MESH = os.path.join(ST.BASE, "fx", "facemesh.onnx")
VER, FPS, Q, UNIT = 4, 30, 256, 8000                            # UNIT：座標存成整數，畫面高度 = 8000
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 代號: (名稱, 分類, 最小值)。最小值 -100 的是可以往兩邊調的
KEYS = {"smooth": ("磨皮", "skin", 0), "spot": ("祛斑祛痘", "skin", 0), "even": ("勻膚", "skin", 0), "white": ("美白", "skin", 0), "tone": ("膚色冷暖", "skin", -100), "rosy": ("紅潤", "skin", 0), "bag": ("去黑眼圈", "skin", 0), "fold": ("去法令紋", "skin", 0),
        "matte": ("去油光", "skin", 0), "teeth": ("白牙", "skin", 0), "bright": ("亮眼", "skin", 0), "sharp": ("五官清晰", "skin", 0),
        "slim": ("瘦臉", "shape", 0), "small": ("小臉", "shape", 0), "vface": ("V 臉", "shape", 0), "jaw": ("下頜骨", "shape", 0), "cheek": ("顴骨", "shape", 0), "chin": ("下巴長短", "shape", -100), "fore": ("額頭高低", "shape", -100),
        "eye": ("大眼", "shape", 0), "eyed": ("眼距", "shape", -100), "nose": ("瘦鼻", "shape", 0), "nlen": ("鼻子長短", "shape", -100), "mouth": ("嘴巴大小", "shape", -100), "lipt": ("嘴唇厚薄", "shape", -100), "smile": ("微笑", "shape", 0), "browh": ("眉毛高低", "shape", -100),
        "lip": ("口紅", "make", 0), "blush": ("腮紅", "make", 0), "shadow": ("眼影", "make", 0), "liner": ("眼線", "make", 0), "brow": ("眉毛加深", "make", 0), "contour": ("修容立體", "make", 0)}
COLORS = {"lip": {"nude": ("裸粉", "#c77a6e"), "rose": ("玫瑰", "#c4475a"), "red": ("正紅", "#b5161f"), "coral": ("珊瑚", "#e0644e"), "brick": ("磚紅", "#94382f"), "berry": ("莓果", "#8e2347")},
          "blush": {"pink": ("粉嫩", "#ee8d98"), "peach": ("蜜桃", "#f09a78"), "rosewood": ("玫瑰木", "#c9736f")},
          "shadow": {"earth": ("大地", "#8a5a44"), "rosebrown": ("玫瑰棕", "#a25f60"), "plum": ("梅子", "#6e4560"), "gold": ("金棕", "#a9783f")}}
PRESETS = {"off": ("不用", {}),
           "soft": ("自然", dict(smooth=40, spot=50, even=40, white=15, bag=30, fold=20, matte=20, teeth=20, bright=15, sharp=15)),
           "cam": ("上鏡", dict(smooth=60, spot=80, even=60, white=30, tone=-5, rosy=10, bag=45, fold=35, matte=30, teeth=30, bright=25, sharp=25, slim=25, vface=15, eye=12, nose=15)),
           "full": ("明顯", dict(smooth=85, spot=100, even=80, white=50, tone=-10, rosy=15, bag=65, fold=55, matte=40, teeth=45, bright=40, sharp=35, slim=40, small=15, vface=30, eye=28, nose=30)),
           "cold": ("冷白皮", dict(smooth=60, spot=90, even=75, white=70, tone=-35, rosy=12, bag=50, fold=40, matte=35, teeth=35, bright=30, sharp=25, slim=20, vface=15, eye=10, nose=15)),
           "man": ("男生清爽", dict(smooth=45, spot=80, even=60, white=18, bag=45, fold=25, matte=40, teeth=25, bright=18, sharp=35, slim=15, jaw=15, brow=25, contour=20)),
           "sweet": ("女生甜美", dict(smooth=65, spot=90, even=65, white=40, tone=-10, rosy=18, bag=50, fold=40, matte=25, teeth=35, bright=35, sharp=25, slim=30, vface=25, eye=25, nose=22, lip=45, lipC="coral", blush=45, blushC="pink", shadow=20, shadowC="rosebrown", liner=25)),
           "chic": ("氣質淡妝", dict(smooth=60, spot=85, even=60, white=28, rosy=8, bag=50, fold=40, matte=35, teeth=30, bright=28, sharp=30, slim=25, vface=20, eye=14, nose=20, lip=50, lipC="rose", blush=28, blushC="rosewood", shadow=35, shadowC="earth", liner=40, brow=30, contour=35))}


# 2026.12.24 以前的一鍵數值。以前選過、沒改過的，自動換成同一個一鍵的新數值
OLD = {"soft": dict(smooth=45, even=30, white=18, rosy=10, bag=35, fold=20, matte=20, teeth=20, bright=20, sharp=15),
       "cam": dict(smooth=60, even=45, white=30, rosy=16, bag=55, fold=40, matte=35, teeth=35, bright=35, sharp=25, slim=25, vface=15, eye=15, nose=15),
       "full": dict(smooth=85, even=70, white=48, rosy=24, bag=80, fold=70, matte=50, teeth=55, bright=55, sharp=35, slim=45, small=20, vface=35, eye=38, nose=35),
       "man": dict(smooth=40, even=45, white=12, bag=60, fold=35, matte=50, teeth=30, bright=25, sharp=40, slim=15, jaw=15, brow=30, contour=25),
       "sweet": dict(smooth=65, even=50, white=38, rosy=14, bag=60, fold=45, matte=25, teeth=40, bright=45, sharp=25, slim=30, vface=25, eye=28, nose=22, lip=45, lipC="coral", blush=45, blushC="pink", shadow=20, shadowC="rosebrown", liner=25),
       "chic": dict(smooth=60, even=50, white=26, rosy=8, bag=60, fold=45, matte=40, teeth=35, bright=35, sharp=30, slim=25, vface=20, eye=15, nose=20, lip=50, lipC="rose", blush=28, blushC="rosewood", shadow=35, shadowC="earth", liner=40, brow=30, contour=35)}


def clean(b):
    b = b if isinstance(b, dict) else {}
    if b and "spot" not in b:
        for k, v in OLD.items():
            if all((b.get(q) or 0) == (v.get(q) or 0) for q in KEYS) and all(b.get(q) == x for q, x in v.items() if q.endswith("C")):
                b = dict(PRESETS[k][1], who=b.get("who"))
                break
    out = {}
    for k, (_, _, lo) in KEYS.items():
        try:
            out[k] = max(lo, min(100, int(round(float(b.get(k, 0))))))
        except (TypeError, ValueError):
            out[k] = 0
    for k, c in COLORS.items():
        out[k + "C"] = b.get(k + "C") if b.get(k + "C") in c else next(iter(c))
    out["who"] = "main" if b.get("who") == "main" else "all"
    return out


def active(b):
    b = clean(b)
    return any(b[k] for k in KEYS)


# ------------------------------------------------------------------ 臉上的點（MediaPipe 編號）。左右是以畫面看的
PTS = {
    "oval": [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109],
    "lipo": [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185],
    "lipi": [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191],
    "eyl": [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246], "eyr": [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466],
    "brl": [46, 53, 52, 65, 55, 107, 66, 105, 63, 70], "brr": [276, 283, 282, 295, 285, 336, 296, 334, 293, 300],
    "unl": [31, 228, 229, 230, 231, 232, 233], "unr": [261, 448, 449, 450, 451, 452, 453],
    "upl": [113, 225, 224, 223, 222, 221, 189], "upr": [342, 445, 444, 443, 442, 441, 413],
    "fol": [129, 203, 206, 216], "for": [358, 423, 426, 436],
    "chl": [50, 116, 205], "chr": [280, 345, 425], "bridge": [168, 6, 197, 195, 5, 4], "alar": [129, 358, 64, 294], "irl": [468, 469, 470, 471, 472], "irr": [473, 474, 475, 476, 477]}
USED = sorted({i for v in PTS.values() for i in v})
IX = {k: [USED.index(i) for i in v] for k, v in PTS.items()}
LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 185, 40, 39, 37, 0, 267, 269, 270, 409, 78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 191, 80, 81, 82, 13, 312, 311, 310, 415]
EYE1 = [33, 7, 163, 144, 145, 153, 154, 155, 133, 246, 161, 160, 159, 158, 157, 173, 130, 25, 110, 24, 23, 22, 26, 112, 243, 247, 30, 29, 27, 28, 56, 190, 226, 31, 228, 229, 230, 231, 232, 233, 244, 113, 225, 224, 223, 222, 221, 189,
        35, 124, 46, 53, 52, 65, 143, 111, 117, 118, 119, 120, 121, 128, 245, 156, 70, 63, 105, 66, 107, 55, 193]
EYE2 = [263, 249, 390, 373, 374, 380, 381, 382, 362, 466, 388, 387, 386, 385, 384, 398, 359, 255, 339, 254, 253, 252, 256, 341, 463, 467, 260, 259, 257, 258, 286, 414, 446, 261, 448, 449, 450, 451, 452, 453, 464, 342, 445, 444, 443, 442, 441, 413,
        265, 353, 276, 283, 282, 295, 372, 340, 346, 347, 348, 349, 350, 357, 465, 383, 300, 293, 334, 296, 336, 285, 417]


# ------------------------------------------------------------------ 追蹤
def detector(w, h):
    import cv2
    m = np.fromfile(MODEL, np.uint8)                        # 路徑有中文時 OpenCV 讀不到檔，所以自己讀
    return cv2.FaceDetectorYN.create("onnx", m, np.empty(0, np.uint8), (w, h), .7, .3, 20)


class Mesh:
    def __init__(self):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = max(2, min(6, (os.cpu_count() or 4) // 2))
        o.log_severity_level = 3
        with open(MESH, "rb") as f:
            self.s = ort.InferenceSession(f.read(), o, providers=["CPUExecutionProvider"])
        self.i, self.o = self.s.get_inputs()[0].name, [x.name for x in self.s.get_outputs()]

    def __call__(self, im, c, a, size):
        """im bgr；c 中心、a 轉幾弧度、size 範圍邊長（像素）→ (478 個點, 是臉的把握)"""
        import cv2
        R = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) * 192 / size
        M = np.hstack([R, (96 - R @ c)[:, None]])
        x = cv2.warpAffine(im, M, (192, 192), flags=cv2.INTER_LINEAR if size > 150 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        r = dict(zip(self.o, self.s.run(None, {self.i: x[None, :, :, ::-1].astype(np.float32) / 255})))
        p = np.zeros((478, 2))
        p[:468] = r["output_mesh_identity"].reshape(-1, 3)[:, :2]
        p[LIPS] = r["output_lips"].reshape(-1, 2)[:40]
        p[EYE1], p[EYE2] = r["output_left_eye"].reshape(-1, 2), r["output_right_eye"].reshape(-1, 2)
        p[468:473], p[473:478] = r["output_left_iris"].reshape(-1, 2), r["output_right_iris"].reshape(-1, 2)
        mi = np.linalg.inv(R)
        return (p - M[:, 2]) @ mi.T, float(1 / (1 + np.exp(-r["conv_faceflag"].ravel()[0])))


def roi(p):
    """下一格要看的範圍：照這一格的臉"""
    e = p[263] - p[33]
    b = p[:468]
    return (b.max(0) + b.min(0)) / 2, float(np.arctan2(e[1], e[0])), 1.5 * float(max(np.ptp(b[:, 0]), np.ptp(b[:, 1])))


def tone(im, p):
    """膚色：兩頰和鼻子附近的中間值；不像膚色（公仔、海報、藍光）回傳 None"""
    h, w = im.shape[:2]
    S = np.hypot(*(p[263] - p[33])) * .7
    q = []
    for c in (p[50], p[280], p[5], p[151]):
        x0, y0 = int(max(0, c[0] - .16 * S)), int(max(0, c[1] - .12 * S))
        z = im[y0:int(min(h, c[1] + .12 * S)) + 1, x0:int(min(w, c[0] + .16 * S)) + 1].reshape(-1, 3)
        if len(z):
            q.append(z)
    if not q:
        return None
    s = np.median(np.concatenate(q), 0)[::-1] / 255
    return s if s[0] > s[2] - .02 and s[0] > .12 else None


def turn(p):
    """臉轉多側：1 正面，0 幾乎全側"""
    a, b = np.hypot(*(p[1] - p[234])), np.hypot(*(p[1] - p[454]))
    return float(np.clip((min(a, b) / max(a, b, 1e-6) - .1) / .15, 0, 1))


def steady(P):
    """去抖動：不動的時候多平均一點，動得快就跟緊。P (n,k,2)"""
    n = len(P)

    def g(sig):
        r = max(1, int(sig * 3))
        k = np.exp(-.5 * (np.arange(-r, r + 1) / sig) ** 2)
        k /= k.sum()
        z = np.pad(P, ((r, r), (0, 0), (0, 0)), "edge")
        return sum(z[i:i + n] * k[i] for i in range(2 * r + 1))
    a, b = g(3.0), g(.75)
    S = np.hypot(*(P[:, IX["eyr"]].mean(1) - P[:, IX["eyl"]].mean(1)).T)[:, None, None] + 1e-6
    w = np.clip(np.linalg.norm(a - b, axis=2, keepdims=True) / S / .02, 0, 1)
    return (a + (b - a) * w).astype(np.float32)


def track(work, clips, say=lambda p: None):
    """整支影片每秒看 30 次。時間是工作用影片（proxy）的時間"""
    import cv2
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
    import frame
    W, H = frame.size(frame.tall(clips, work=work), min(540, *(min(c["w"], c["h"]) for c in clips)) // 2 * 2)
    dw, dh = (640, 360) if W >= H else (360, 640)
    net, live, done = Mesh(), [], []
    cuts = {int(round(o * FPS)) for o in offs}
    for j, (src, off) in enumerate(srcs):
        vf = f"scale={W}:{H}" if src == px else frame.fit(clips[j], H > W, W, H)
        pr = subprocess.Popen([ST.FF, "-v", "error", "-i", src, "-an", "-vf", f"fps={FPS},{vf},format=bgr24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, creationflags=NOWIN, bufsize=W * H * 6)
        det, i = detector(dw, dh), int(round(off * FPS))
        while True:
            b = pr.stdout.read(W * H * 3)
            if len(b) < W * H * 3:
                break
            im = np.frombuffer(b, np.uint8).reshape(H, W, 3)
            if i in cuts:
                done += live
                live = []
            keep = []
            for t in live:                                  # 已經跟到的臉：從上一格的位置接著看
                p, f = net(im, *roi(t["l"]))
                a0, a1 = roi(t["l"]), roi(p)
                if f > .5 and np.hypot(*(a1[0] - a0[0])) < .6 * a0[2] and .6 < a1[2] / a0[2] < 1.6:
                    t["l"] = p
                    t["p"].append(p[USED].astype(np.float32) / H)
                    s = tone(im, p) if i % 6 == 0 else None
                    t["c"].append(s if s is not None else t["c"][-1])
                    t["w"].append(turn(p) * min(1, (f - .5) * 4))
                    keep.append(t)
                else:
                    done.append(t)
            live = keep
            if i % 6 == 0:                                  # 一秒找 5 次有沒有新的臉
                _, r = det.detect(cv2.resize(im, (dw, dh), interpolation=cv2.INTER_AREA))
                for q in r if r is not None else []:
                    x, y, bw, bh = q[:4] * np.tile([W / dw, H / dh], 2)
                    c = np.array([x + bw / 2, y + bh / 2])
                    if bw < 24 or any(np.hypot(*(c - roi(t["l"])[0])) < .5 * roi(t["l"])[2] / 1.5 for t in live):
                        continue
                    e = q[4:8].reshape(2, 2) * [W / dw, H / dh]
                    e = e[np.argsort(e[:, 0])]
                    p, f = net(im, c, float(np.arctan2(*(e[1] - e[0])[::-1])), 1.5 * max(bw, bh))
                    if f > .5:
                        p, f = net(im, *roi(p))
                    s = tone(im, p) if f > .7 else None
                    if s is not None:
                        live.append({"s": i, "l": p, "p": [p[USED].astype(np.float32) / H], "c": [s], "w": [turn(p)]})
            i += 1
            if i % 60 == 0:
                say(min(.99, i / FPS / max(1, total)))
        pr.wait()
    done += live
    done = [t for t in done if len(t["p"]) >= FPS // 2]
    sz = [float(np.median(np.hypot(*(np.array(t["p"])[:, IX["eyr"][0]] - np.array(t["p"])[:, IX["eyl"][0]]).T))) for t in done]
    big = np.percentile(np.repeat(sz, [len(t["p"]) for t in done]), 85) if done else 0
    out, blob, at_ = [], [], 0
    for t, z in sorted(zip(done, sz), key=lambda x: x[0]["s"]):
        if z < max(.03, big * .4):                          # 背景的海報、公仔
            continue
        P = steady(np.array(t["p"]))
        n = len(P)
        r = min(45, n)
        q = np.pad(np.array(t["c"]), ((r, r), (0, 0)), "edge")
        cs = np.cumsum(np.vstack([np.zeros(3), q]), 0)
        C = ((cs[2 * r + 1:] - cs[:-2 * r - 1]) / (2 * r + 1))[:n]          # 膚色變化要慢
        w = np.convolve(np.pad(np.array(t["w"]), 4, "edge"), np.ones(9) / 9, "valid")
        d = np.concatenate([(P.reshape(n, -1) * UNIT), C * UNIT, w[:, None] * UNIT], 1)
        blob.append(np.clip(np.round(d), -32000, 32000).astype("<i2"))
        out.append({"s": t["s"], "n": n, "o": at_, "z": round(z, 4)})
        at_ += n
    B = os.path.join(work, "faces.bin")
    with open(B + ".tmp", "wb") as f:
        for d in blob:
            f.write(d.tobytes())
    os.replace(B + ".tmp", B)
    r = {"v": VER, "fps": FPS, "unit": UNIT, "k": len(USED), "ix": IX, "total": round(total, 2), "tracks": out, "id": hashlib.md5(b"".join(d.tobytes() for d in blob)).hexdigest()[:12]}
    ST._write(os.path.join(work, "faces.json"), r)
    return load(work)


def load(work, data=True):
    r = ST._read(os.path.join(work, "faces.json"), {})
    if r.get("v") != VER or not os.path.exists(os.path.join(work, "faces.bin")):
        return None
    if data:
        d = np.fromfile(os.path.join(work, "faces.bin"), "<i2").reshape(-1, r["k"] * 2 + 4)
        for t in r["tracks"]:
            t["d"] = d[t["o"]:t["o"] + t["n"]]
    return r


def at(tracks, t, who="all"):
    """這一刻的臉 → [(點 (k,2), 膚色, 強度 0~1)]"""
    x, out = t * FPS, []
    for k in tracks:
        n = k["n"]
        p = x - k["s"]
        if p < -3 or p > n + 2:
            continue
        q = min(max(p, 0), n - 1)
        i = int(q)
        a, b = k["d"][i].astype(np.float32), k["d"][min(i + 1, n - 1)].astype(np.float32)
        d = (a + (b - a) * (q - i)) / UNIT
        w = float(d[-1]) * min(1.0, (p + 3) / 6, (n + 2 - p) / 6)
        if w > .01:
            out.append((d[:-4].reshape(-1, 2), d[-4:-1], w, k["z"]))
    if who == "main" and len(out) > 1:
        out = [max(out, key=lambda q: q[3])]
    return [q[:3] for q in out]


# ------------------------------------------------------------------ 處理一張臉（和 fx.js 一樣）
W3 = np.array([.2126, .7152, .0722], np.float32)


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def axes(p):
    """→ 兩眼中間、S、往右的方向、往下的方向、兩眼中心"""
    e1, e2, mo = p[IX["eyl"]].mean(0), p[IX["eyr"]].mean(0), (p[IX["lipo"][0]] + p[IX["lipo"][10]]) / 2
    ec = (e1 + e2) / 2
    v = mo - ec
    S = max(float(np.hypot(*(e2 - e1))), float(np.hypot(*v)), 1e-6)
    d = v / (float(np.hypot(*v)) + 1e-9)
    return ec, S, np.array([d[1], -d[0]]), d, e1, e2


def shapes(p, S, r, d):
    """遮罩怎麼畫：[(名字, 種類, 點, 線寬或半徑, 模糊)]，單位都是 S。poly 兩個以上的輪廓是挖洞"""
    g = lambda k: p[IX[k]]  # noqa: E731
    lidl, lidr = g("eyl"), g("eyr")
    dn = d * S
    return {"face": ([("poly", [g("oval")])], .07), "lips": ([("poly", [g("lipo"), g("lipi")])], .018), "inner": ([("poly", [g("lipi")])], .012), "eyes": ([("poly", [lidl]), ("poly", [lidr])], .014),
            "brows": ([("poly", [g("brl")]), ("poly", [g("brr")])], .03),
            "nose": ([("line", np.array([g("alar")[2] * .8 + g("alar")[3] * .2, g("alar")[2] * .2 + g("alar")[3] * .8]) + dn * .05, .17), ("line", g("alar")[[0, 2]], .07), ("line", g("alar")[[1, 3]], .07)], .045),
            "under": ([("poly", [np.concatenate([lidl[1:8] + dn * .05, g("unl")[::-1] + dn * .04])]), ("poly", [np.concatenate([lidr[1:8] + dn * .05, g("unr")[::-1] + dn * .04])])], .05),
            "folds": ([("line", g("fol"), .12), ("line", g("for"), .12)], .05),
            "cheeks": ([("dot", g("chl").mean(0) - r * S * .04, .27), ("dot", g("chr").mean(0) + r * S * .04, .27)], .13),
            "sides": ([("line", g("oval")[8:16], .3), ("line", g("oval")[21:29], .3)], .12), "light": ([("line", g("bridge"), .09), ("dot", g("unl")[1:4].mean(0) + dn * .14, .1), ("dot", g("unr")[1:4].mean(0) + dn * .14, .1)], .06),
            "lids": ([("poly", [np.concatenate([lidl[[0, 15, 14, 13, 12, 11, 10, 9, 8]], g("upl")[::-1]])]), ("poly", [np.concatenate([lidr[[0, 15, 14, 13, 12, 11, 10, 9, 8]], g("upr")[::-1]])])], .045),
            "lash": ([("line", lidl[[0, 15, 14, 13, 12, 11, 10, 9]], .03), ("line", lidr[[0, 15, 14, 13, 12, 11, 10, 9]], .03)], .01)}


NEED = {"face": (), "lips": (), "inner": (), "eyes": (), "brows": (), "nose": (), "under": ("bag",), "folds": ("fold",), "cheeks": ("blush",), "sides": ("contour",), "light": ("contour",), "lids": ("shadow",), "lash": ("liner",)}


def mask(sh, w, h, T, px):
    """→ uint8 0~255。T：點 → 小圖座標；px：1 S 是幾個像素"""
    import cv2
    sg = max(.3, sh[1] * px)
    z = np.zeros((h, w), np.uint8)
    f = lambda q: np.round((T(np.asarray(q)) - .5) * 16).astype(np.int32)  # noqa: E731
    lo, hi, m = np.array([w, h]), np.array([0, 0]), int(sg * 4) + 3
    for s in sh[0]:
        q = T(np.concatenate(s[1]) if s[0] == "poly" else np.atleast_2d(s[1]))
        e = m + (0 if s[0] == "poly" else s[2] * px)
        lo, hi = np.minimum(lo, q.min(0) - e), np.maximum(hi, q.max(0) + e)
    (x0, y0), (x1, y1) = np.clip(lo, 0, [w, h]).astype(int), np.clip(hi + 1, 0, [w, h]).astype(int)      # 只模糊有東西的那一塊
    for s in sh[0]:
        if s[0] == "poly":
            cv2.fillPoly(z, [f(q) for q in s[1]], 255, cv2.LINE_AA, 4)
        elif s[0] == "line":
            cv2.polylines(z, [f(s[1])], False, 255, max(1, int(round(s[2] * px))), cv2.LINE_AA, 4)
        else:
            c = f(s[1])
            cv2.circle(z, (int(c[0]), int(c[1])), int(s[2] * px * 16), 255, -1, cv2.LINE_AA, 4)
    if x1 > x0 and y1 > y0:
        q = z[y0:y1, x0:x1]
        n = 1 if sg < 5 else 2 if sg < 10 else 4                 # 很模糊的先縮小再模糊，看起來一樣，快很多
        if n > 1 and min(q.shape) >= 32:
            q[:] = cv2.resize(cv2.GaussianBlur(cv2.resize(q, (q.shape[1] // n, q.shape[0] // n), interpolation=cv2.INTER_AREA), (0, 0), sg / n), (q.shape[1], q.shape[0]), interpolation=cv2.INTER_LINEAR)
        else:
            q[:] = cv2.GaussianBlur(q, (0, 0), sg)
    return z


def brushes(p, P, ec, S, r, d):
    """美型：每個點要往哪裡推。→ 兩組 [(X, Y, 往右, 往下, 範圍)]，輪廓一組、五官一組，同一組重疊的地方取平均"""
    k = {q: P[q] / 100 for q in KEYS}
    lim = 1.5 / max(1.5, k["slim"] + k["small"] + k["vface"] + k["jaw"] + k["cheek"])         # 好幾項一起開很大時收斂一點，畫面才不會折到
    for q in ("slim", "small", "vface", "jaw", "cheek"):
        k[q] *= lim
    L = lambda q: (float((q - ec) @ r / S), float((q - ec) @ d / S))  # noqa: E731
    s = lambda a, b, x: float(sstep(a, b, x))  # noqa: E731
    g = lambda x, c, w: float(np.exp(-((x - c) / w) ** 2))  # noqa: E731
    out, mid = [], []
    if any(k[q] for q in ("slim", "small", "vface", "jaw", "cheek", "chin", "fore")):
        for q in p[IX["oval"]]:
            X, Y = L(q)
            vx = -X * (k["slim"] * .13 * s(-.4, .5, Y) + k["small"] * .08 + k["vface"] * .22 * s(.7, 1.4, Y) + k["jaw"] * .15 * g(Y, 1.2, .38) + k["cheek"] * .12 * g(Y, .4, .38))
            vy = -(Y - .6) * k["small"] * .09 + k["chin"] * .17 * s(1.25, 1.8, Y) - k["fore"] * .17 * (1 - s(-.9, -.35, Y))
            out.append((X + vx, Y + vy, vx, vy, .36))
        for q in [p[i] for i in (IX["eyl"][0], IX["eyr"][0], IX["eyl"][8], IX["eyr"][8], IX["bridge"][5], IX["lipo"][0], IX["lipo"][10], IX["lipo"][5])]:      # 五官不要被拉走
            X, Y = L(q)
            vy = -(Y - .6) * k["small"] * .09
            vx = -X * k["small"] * .09
            out.append((X + vx, Y + vy, vx, vy, .3))
    F = lambda i, vx, vy, w: mid.append((L(p[i])[0] + vx, L(p[i])[1] + vy, vx, vy, w))  # noqa: E731
    if k["nose"] or k["nlen"]:
        for i in IX["alar"]:
            F(i, -(L(p[i])[0] - L(p[IX["bridge"][5]])[0]) * k["nose"] * .24, k["nlen"] * .05, .19)
        F(IX["bridge"][5], 0, k["nlen"] * .09, .16)
        F(IX["bridge"][2], 0, 0, .15)
    if k["mouth"] or k["smile"] or k["lipt"]:
        c = (L(p[IX["lipo"][0]])[0] + L(p[IX["lipo"][10]])[0]) / 2
        for i in (IX["lipo"][0], IX["lipo"][10]):
            X = L(p[i])[0] - c
            F(i, X * (k["mouth"] * .2 + k["smile"] * .07), -k["smile"] * .11, .2)
        F(IX["lipo"][15], 0, -k["lipt"] * .055 - k["mouth"] * .03, .13)
        F(IX["lipo"][5], 0, k["lipt"] * .065 + k["mouth"] * .03, .15)
    if k["eyed"]:
        for a, b in (("eyl", -1), ("eyr", 1)):
            X, Y = L(p[IX[a]].mean(0))
            mid.append((X + b * k["eyed"] * .06, Y, b * k["eyed"] * .06, 0, .3))
    if k["browh"]:
        for a in ("brl", "brr"):
            for i in (0, 2, 4):
                F(IX[a][i], 0, -k["browh"] * .08, .17)
        for a in ("eyl", "eyr"):
            X, Y = L(p[IX[a]].mean(0))
            mid.append((X, Y, 0, 0, .17))
    return out, mid


def push(X, Y, bs):
    dx, dy, sw = np.zeros_like(X), np.zeros_like(X), np.zeros_like(X)
    for a, b, vx, vy, w in bs:
        e = np.exp(-((X - a) ** 2 + (Y - b) ** 2) / (w * w))
        dx += e * vx
        dy += e * vy
        sw += e
    sw = np.maximum(sw, 1)
    return dx / sw, dy / sw


def hexc(s):
    return np.array([int(s[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def clip(z):
    return np.clip(z, 0, 1, out=z)


def cbcr(c):
    return -.1146 * c[..., 0] - .3854 * c[..., 1] + .5 * c[..., 2], .5 * c[..., 0] - .4542 * c[..., 1] - .0458 * c[..., 2]


def shade(im, X, Y, M, m, A, B, L, sk, P, w, iris, cl):
    """顏色的部分。im：畫面；cl：補掉小黑點的畫面；m：周圍平均；A、B：磨皮的係數；L：大範圍的膚色；M：遮罩"""
    k = {q: P[q] / 100 for q in KEYS}
    n = lambda q: q[..., None]  # noqa: E731
    c0, c = im, im.copy()
    ys = max(.05, float(sk @ W3))
    (u, t), (u0, t0) = cbcr(m), map(float, cbcr(sk))
    ym = m @ W3 / ys
    d2 = (u - u0) ** 2 + (t - t0) ** 2
    hair = sstep(.34, .56, cl @ W3 / ys)                          # 瀏海、鬢角很暗，不要一起變白
    skin, loose = np.exp(-d2 / .0065) * sstep(.25, .52, ym) * hair, np.exp(-d2 / .009) * sstep(.25, .45, ym) * hair
    face = M["face"]
    ex = np.clip(1 - M["eyes"] * 1.3 - M["brows"] * .85 - M["lips"] - M["inner"], 0, 1)
    sm = face * loose * ex * (1 - M["nose"] * .75)              # 鼻孔和鼻翼的線條留著，鼻子才立體
    # 臉上的皮膚：陰影和灰斑也算，頭髮、眼鏡、麥克風不算
    # 祛斑祛痘：小的黑點、紅點用旁邊的皮膚補。差太多的是鼻孔、頭髮，不要動
    q = cl - c0
    y = q @ W3 / ys
    c += q * n(sm * (1 - sstep(.3, .5, y)) * (1 - (1 - k["spot"]) * (1 - .7 * k["smooth"])))
    # 磨皮：底子換成平滑的，最細的毛孔留一點，才不會像塑膠
    if k["smooth"]:
        c += (A * c + B - c) * n(sm * (k["smooth"] * .86))
    # 勻膚：顏色往整張臉的膚色靠，暗沉的補亮
    D = L - m
    if k["even"]:
        z = sm * k["even"]
        yd = n(np.clip(D @ W3, -.03, .07))
        c += n(z * .5) * yd + n(z * .7) * np.clip(D - n(D @ W3), -.09, .09)
    if k["bag"]:
        c += n(M["under"] * loose * (k["bag"] * .8)) * np.clip(D, -.02, .2)
    if k["fold"]:
        c += n(M["folds"] * loose * ex * (k["fold"] * .7)) * np.clip(D, 0, .18)
    if k["matte"]:
        y = np.maximum(c @ W3, .01)
        c *= n(1 - sm * (k["matte"] * .7) * np.maximum(0, y - (L @ W3 + .04)) / y)
    if k["sharp"]:
        c += (c0 - m) * n(face * (1 - ex) * (k["sharp"] * .35))
    # 美白、冷暖、紅潤：臉、耳朵、脖子一起，才不會像戴面具
    if k["white"] or k["rosy"] or k["tone"] or k["even"]:
        far = np.sqrt(X ** 2 + (Y - .5) ** 2) / 2.1
        near = 1 - sstep(1.35, 1.75, np.abs(X))
        z = np.maximum(face * loose * ex, (1 - sstep(.84, 1.0, far)) * near * skin)
        clip(c)
        y = c @ W3
        v = c - n(y)
        y1 = y + z * y * (1 - y) * (.62 * k["white"] + .05 * k["rosy"])
        cb, cr = v[..., 2] / 1.8556, v[..., 0] / 1.5748
        v = L - n(L @ W3)
        y = z * (1 - face) * k["even"] * .5                      # 脖子和耳朵的顏色往臉靠
        cb, cr = cb + (v[..., 2] / 1.8556 - cb) * y, cr + (v[..., 0] / 1.5748 - cr) * y
        cb1 = cb * (1 - z * .3 * k["white"]) + z * (.012 * k["rosy"] - .03 * k["tone"])
        cr1 = cr * (1 - z * .3 * k["white"]) + z * (.022 * k["rosy"] + .012 * k["tone"])
        c = np.stack([y1 + 1.5748 * cr1, y1 - .18732 * cb1 - .46812 * cr1, y1 + 1.8556 * cb1], -1)
    if k["bright"]:
        ir = np.clip(sum(1 - sstep(q[2] * .85, q[2] * 1.15, np.sqrt((X - q[0]) ** 2 + (Y - q[1]) ** 2)) for q in iris), 0, 1)
        e = M["eyes"] * k["bright"]
        wh = e * (1 - ir)
        y = n(c @ W3)
        clip(c)
        c += (y - c) * n(wh * .35) + n(wh * .45 + e * ir * .35) * c * (1 - c) + np.maximum(c0 - m, 0) * n(e * ir * .5)
    if k["teeth"]:
        y = c @ W3
        g = M["inner"] * sstep(.3, .55, y / ys) * (1 - sstep(-.01, .04, cbcr(c)[1] - t0)) * k["teeth"]
        clip(c)
        c += (n(y) * np.array([1.0, 1.0, .99], np.float32) - c) * n(g * .8)
        c += n(g * .8) * c * (1 - c)
    if k["shadow"]:
        c *= 1 - n(M["lids"] * (1 - M["eyes"]) * loose * (k["shadow"] * .75)) * (1 - hexc(COLORS["shadow"][P["shadowC"]][1]))
    if k["liner"]:
        c *= n(1 - M["lash"] * (k["liner"] * .8))
    if k["brow"]:
        c *= n(1 - M["brows"] * (1 - sstep(.6, .95, (c @ W3) / ys)) * (k["brow"] * .5))
    if k["blush"]:
        c *= 1 - n(M["cheeks"] * skin * face * (k["blush"] * .6)) * (1 - hexc(COLORS["blush"][P["blushC"]][1]))
    if k["contour"]:
        c *= 1 - n(M["sides"] * skin * face * (k["contour"] * .3)) * np.array([.75, 1, 1.12], np.float32)
        c += n(M["light"] * skin * (k["contour"] * .4)) * c * (1 - c)
    if k["lip"]:
        y = c @ W3
        g = M["lips"] * sstep(-.012, .03, cbcr(m)[1] - t0 + .3 * (ys - m @ W3)) * (k["lip"] * .7)
        c += (hexc(COLORS["lip"][P["lipC"]][1]) * n(np.clip(.22 + .95 * y / (ys * .8), 0, 1.7)) - c) * n(g)
    clip(c)
    return c0 + (c - c0) * w if w < 1 else c


# 快速版（fx\\beauty_fast.dll，原始碼 native\\beauty_fast.c）：上色、加回去、變形用 C 算，公式和這裡一樣。載不進來就用這裡的 numpy 版
ORD = ("smooth", "even", "white", "rosy", "bag", "fold", "matte", "teeth", "bright", "sharp", "lip", "blush", "shadow", "liner", "brow", "contour", "spot", "tone")
MORD = ("face", "lips", "inner", "eyes", "brows", "nose", "under", "folds", "cheeks", "sides", "light", "lids", "lash")
_LIB = [0]


def lib():
    if _LIB[0] == 0:
        _LIB[0] = None
        try:
            import cv2
            f = os.path.join(ST.BASE, "fx", "beauty_fast." + ("dll" if os.name == "nt" else "so"))
            if cv2.checkHardwareSupport(11) and cv2.checkHardwareSupport(12) and not os.environ.get("VIDEOAI_SLOW_BEAUTY"):
                d = ct.CDLL(f)
                if d.bf_version() == 3:
                    I, V = ct.c_int, ct.c_void_p
                    d.bf_shade.argtypes = [I, I, V, V, I, I, V, V, V, V, V, V, V, ct.c_float, V]
                    d.bf_apply.argtypes = [V, I, I, I, V, I, I, V, V, I, I]
                    _LIB[0] = d
        except (OSError, AttributeError):
            pass
    return _LIB[0]


_KEEP = []


def pool():
    """讓 NumPy 和 OpenCV 重複使用記憶體（原因寫在 native\\beauty_fast.c）。只影響呼叫的這個執行緒，不行就照原本的"""
    d = lib()
    if not d:
        return False
    if _KEEP:                                                    # 別條線設過了，這條線照用
        _KEEP[3](_KEEP[2])
        return True
    try:
        class Alloc(ct.Structure):
            _fields_ = [("ctx", ct.c_void_p)] + [(k, ct.c_void_p) for k in ("malloc", "calloc", "realloc", "free")]

        class Handler(ct.Structure):                             # NumPy 的 PyDataMem_Handler，版本 1
            _fields_ = [("name", ct.c_char * 127), ("version", ct.c_uint8), ("a", Alloc)]
        api = ct.pythonapi
        api.PyCapsule_GetPointer.restype, api.PyCapsule_GetPointer.argtypes = ct.c_void_p, [ct.py_object, ct.c_char_p]
        api.PyCapsule_New.restype, api.PyCapsule_New.argtypes = ct.py_object, [ct.c_void_p, ct.c_char_p, ct.c_void_p]
        tab = ct.cast(api.PyCapsule_GetPointer(np._core._multiarray_umath._ARRAY_API, None), ct.POINTER(ct.c_void_p))
        if ct.CFUNCTYPE(ct.c_uint)(tab[211])() < 0x0F:           # PyArray_GetNDArrayCFeatureVersion：1.22 以後才有
            return False
        h = Handler(b"videoai", 1, Alloc(None, *[ct.cast(getattr(d, "bp_" + k), ct.c_void_p).value for k in ("malloc", "calloc", "realloc", "free")]))
        name = b"mem_handler"
        cap = api.PyCapsule_New(ct.addressof(h), name, None)
        put = ct.PYFUNCTYPE(ct.py_object, ct.py_object)(tab[304])      # PyDataMem_SetHandler
        put(cap)
        _KEEP.extend([h, name, cap, put])
        return np._core.multiarray.get_handler_name(np.zeros(9)) == "videoai"
    except (AttributeError, ValueError, OSError, TypeError):
        return False


def pt(a):
    return a.ctypes.data_as(ct.c_void_p)


_BUF = threading.local()                                       # 每條線各用各的，兩格可以同時算


def buf(name, shape, dtype=np.float32):
    """重複使用的記憶體。每一格都重新要一大塊的話，Windows 會花很多時間在清空和搬動"""
    n = int(np.prod(shape))
    d = _BUF.__dict__
    a = d.get((name, dtype))
    if a is None or a.size < n:
        a = d[(name, dtype)] = np.empty(int(n * 1.2), dtype)
    return a[:n].reshape(shape)


def paint(Y, U, V, x0, y0, H, f, P):
    """這張臉附近的 yuv420p 畫面（Y 全尺寸、U V 一半），左上角在 (x0,y0)，H 是整張畫面高度。直接改在上面。
    磨皮和上色在 512 格以內算好「差多少」再加回原畫面，所以 4K 只比 1080p 多一點點時間，細節也都是原本的。
    顏色的部分每個點各算各的，所以切成一條一條做，資料留在處理器的快取裡"""
    import cv2
    p, sk, w = f
    h_, w_ = Y.shape[:2]
    p = p.astype(np.float64) * H
    ec, S, r, d, e1, e2 = axes(p)
    fast, D = lib(), None

    def local(a, b, y1=0, y2=None):
        gx, gy = np.meshgrid(x0 + (np.arange(a, dtype=np.float32) + .5) * (w_ / a), y0 + (np.arange(y1, b if y2 is None else y2, dtype=np.float32) + .5) * (h_ / b))
        qx, qy = (gx - float(ec[0])) * (1 / S), (gy - float(ec[1])) * (1 / S)
        return qx * float(r[0]) + qy * float(r[1]), qx * float(d[0]) + qy * float(d[1])
    if any(P[q] for q, v in KEYS.items() if v[1] != "shape"):
        z = min(1, 512 / max(w_, h_))
        ww, wh = max(8, round(w_ * z)), max(8, round(h_ * z))
        small = lambda q: cv2.resize(q, (ww, wh), interpolation=cv2.INTER_AREA if q.shape[1] > ww else cv2.INTER_LINEAR)  # noqa: E731
        y3 = cv2.merge([small(Y), small(U), small(V)], buf("y3", (wh, ww, 3), np.uint8))
        z = min(1, Q / max(w_, h_))
        lw, lh = max(8, round(w_ * z)), max(8, round(h_ * z))
        STRIP = 48
        if fast:
            lo = clip(cv2.transform(cv2.resize(y3, (lw, lh), interpolation=cv2.INTER_AREA).astype(np.float32), TO_RGB))
        else:
            wk = buf("wk", (wh, ww, 3))
            for a in range(0, wh, STRIP):
                wk[a:a + STRIP] = clip(cv2.transform(y3[a:a + STRIP].astype(np.float32), TO_RGB))
            lo = cv2.resize(wk, (lw, lh), interpolation=cv2.INTER_AREA)
        px = S * ww / w_
        # 補掉小黑點、痘疤、鬍渣：先變亮再變暗（closing），比核心小的暗點就不見了，臉的輪廓不變
        r_ = max(1, int(round(.05 * px)))
        ke = np.ones((2 * r_ + 1, 1), np.uint8)
        mo = lambda f_, q: f_(f_(q, ke, borderType=cv2.BORDER_REPLICATE), ke.T, borderType=cv2.BORDER_REPLICATE)  # noqa: E731
        a, b, c = cv2.split(y3)
        y4 = cv2.merge([mo(cv2.erode, mo(cv2.dilate, a)), mo(cv2.erode, mo(cv2.dilate, b)), mo(cv2.dilate, mo(cv2.erode, c))])      # 紅色（V）要反過來做
        lc = clip(cv2.transform(cv2.resize(y4, (lw, lh), interpolation=cv2.INTER_AREA).astype(np.float32), TO_RGB))
        q = lc - lo
        g = q @ W3 / max(.05, float(sk @ W3))
        lo = lo + q * ((1 - sstep(.3, .5, g)) * (1 - (1 - P["spot"] / 100) * (1 - .7 * P["smooth"] / 100)))[..., None]
        px = S * lw / w_
        bx = lambda q, k: cv2.blur(q, (2 * k + 1, 2 * k + 1), borderType=cv2.BORDER_REPLICATE)  # noqa: E731
        rad = max(1, int(round(.11 * px)))
        m = bx(lo, rad)
        var = np.maximum(bx(lo * lo, rad) - m * m, 0)
        A = var / (var + .0045 + .003 * P["smooth"] / 100)
        B, A = bx(m * (1 - A), rad), bx(A, rad)
        sk = sk.astype(np.float32)
        T = lambda a, b: (lambda q: (q - [x0, y0]) * [a / w_, b / h_])  # noqa: E731
        sh = shapes(p, S, r, d)
        F = lambda q: q.astype(np.float32) * (1 / 255)  # noqa: E731
        lm = {q: F(mask(sh[q], lw, lh, T(lw, lh), px)) for q in ("face", "eyes", "brows", "lips", "inner")}
        (u, t), (u0, t0) = cbcr(m), map(float, cbcr(sk))
        g = np.exp(-((u - u0) ** 2 + (t - t0) ** 2) / .005) * sstep(.45, .8, m @ W3 / max(.05, float(sk @ W3))) * lm["face"] * np.clip(1 - lm["eyes"] - lm["brows"] - lm["lips"] - lm["inner"], 0, 1)
        R2 = max(1, int(round(.3 * px)))
        a, b = bx(bx(lo * g[..., None], R2), R2), bx(bx(g, R2), R2)
        L = (a + sk * .02) / (b + .02)[..., None]
        low = [m, A, B, L]
        big = lambda k, q: cv2.resize(q, (ww, wh), buf("big" + k, (wh, ww, 3)), interpolation=cv2.INTER_LINEAR) if (ww, wh) != (lw, lh) else q  # noqa: E731
        M = {q: mask(sh[q], ww, wh, T(ww, wh), S * ww / w_) for q, v in NEED.items() if not v or P[v[0]]}
        ir = []
        for q in ("irl", "irr"):
            c = p[IX[q]]
            ir.append((float((c[0] - ec) @ r / S), float((c[0] - ec) @ d / S), float(np.hypot(*(c[1:] - c[0]).T).mean() / S)))
        D = buf("D", (3, wh, ww))
        if fast:
            o = lambda q: (q @ [r[0], r[1]], q @ [d[0], d[1]])  # noqa: E731
            c0, cx, cy = o((np.array([x0 + .5 * w_ / ww, y0 + .5 * h_ / wh]) - ec) / S), o(np.array([w_ / ww / S, 0])), o(np.array([0, h_ / wh / S]))
            fl = lambda q: np.ascontiguousarray(q, np.float32)  # noqa: E731
            ls = buf("low", (12, lh, lw))
            for i, q in enumerate(low):
                for a, c in enumerate(cv2.split(q.astype(np.float32, copy=False))):
                    ls[i * 3 + a] = c
            ks, gs, irs, cs = fl([P[q] / 100 for q in ORD]), fl([c0[0], cx[0], cy[0], c0[1], cx[1], cy[1]]), fl(ir).ravel(), np.concatenate([hexc(COLORS[q][P[q + "C"]][1]) for q in ("lip", "blush", "shadow")])
            ms = (ct.c_void_p * len(MORD))(*[M[q].ctypes.data if q in M else None for q in MORD])
            if fast.bf_shade(ww, wh, pt(y3), pt(y4), lw, lh, pt(ls), ms, pt(ks), pt(gs), pt(irs), pt(cs), pt(fl(sk)), float(w), pt(D)):
                raise MemoryError("bf_shade")
        else:
            m, A, B, L = [big(k, q) for k, q in zip("mABL", low)]
        for a in range(0, 0 if fast else wh, STRIP):
            b = min(wh, a + STRIP)
            X, Y_ = local(ww, wh, a, b)
            o = shade(wk[a:b], X, Y_, {q: F(v[a:b]) for q, v in M.items()}, m[a:b], A[a:b], B[a:b], L[a:b], sk, P, w, ir, clip(cv2.transform(y4[a:b].astype(np.float32), TO_RGB)))
            D[0][a:b], D[1][a:b], D[2][a:b] = cv2.split(cv2.transform(o - wk[a:b], DELTA))
        for i, q in enumerate(() if fast else (Y, U, V)):
            cv2.add(q, cv2.resize(D[i], (q.shape[1], q.shape[0]), buf("up", q.shape), interpolation=cv2.INTER_LINEAR), dst=q, dtype=cv2.CV_8U)
    dx = None
    if any(P[q] for q, v in KEYS.items() if v[1] == "shape"):
        z = min(1, 128 / max(w_, h_))
        lw, lh = max(8, round(w_ * z)), max(8, round(h_ * z))
        X, Y_ = local(lw, lh)
        a, b = brushes(p, P, ec, S, r, d)
        dx, dy = push(X, Y_, a) if a else (np.zeros_like(X), np.zeros_like(X))
        if b:
            q = push(X, Y_, b)
            dx, dy = dx + q[0], dy + q[1]
        if P["eye"]:
            for c in (e1, e2):
                a, b = float((c - ec) @ r / S), float((c - ec) @ d / S)
                z = np.clip(1 - ((X - a) ** 2 + (Y_ - b) ** 2) / .42 ** 2, 0, 1) ** 2 * (P["eye"] / 100 * .2)
                dx, dy = dx + (X - a) * z, dy + (Y_ - b) * z
        edge = (1 - sstep(.82, 1.0, np.sqrt(X ** 2 + (Y_ - .5) ** 2) / 2.1)) * (-S * w)          # 範圍邊緣一定不動，接縫才看不出來
        dx, dy = dx * edge, dy * edge
        for q in () if fast else (Y, U, V):
            hh, wx = q.shape[:2]
            kx, ky = wx / w_, hh / h_
            up = lambda n, g, k_: cv2.resize((g * k_).astype(np.float32), (wx, hh), buf(n, (hh, wx)), interpolation=cv2.INTER_LINEAR)  # noqa: E731, B023
            mx, my = up("mx", dx * float(r[0]) + dy * float(d[0]), kx), up("my", dx * float(r[1]) + dy * float(d[1]), ky)
            mx += np.arange(wx, dtype=np.float32)
            my += np.arange(hh, dtype=np.float32)[:, None]
            q[:] = cv2.remap(q, mx, my, cv2.INTER_CUBIC, buf("rm", q.shape, np.uint8), borderMode=cv2.BORDER_REPLICATE)
    if fast and (D is not None or dx is not None):
        for i, q in enumerate((Y, U, V)):
            hh, wx = q.shape[:2]
            g = [None, None, 0, 0]
            if dx is not None:
                gx, gy = [np.ascontiguousarray((dx * float(a[0]) + dy * float(a[1])) * k, np.float32) for a, k in (((r[0], d[0]), wx / w_), ((r[1], d[1]), hh / h_))]
                g = [pt(gx), pt(gy), gx.shape[1], gx.shape[0]]
            dd = (pt(D[i]), D.shape[2], D.shape[1]) if D is not None else (None, 0, 0)
            if fast.bf_apply(pt(q), q.strides[0], wx, hh, *dd, *g):
                raise MemoryError("bf_apply")


def box(f, W, H):
    """這張臉要處理的範圍（像素，偶數）"""
    ec, S, _, d, _, _ = axes(f[0].astype(np.float64) * H)
    c, R = ec + d * .5 * S, 2.15 * S
    e = lambda x, m: int(min(max(0, x), m)) // 2 * 2  # noqa: E731
    return e(c[0] - R, W), e(c[1] - R, H), e(c[0] + R + 1, W), e(c[1] + R + 1, H)


_y, _u, _v = 1 / 219, 1 / 224, 1 / 224                         # bt709，電視範圍
TO_RGB = np.array([[_y, 0, 1.5748 * _v, -16 * _y - 1.5748 * 128 * _v], [_y, -.18732 * _u, -.46812 * _v, -16 * _y + (.18732 + .46812) * 128 * _u], [_y, 1.8556 * _u, 0, -16 * _y - 1.8556 * 128 * _u]], np.float32)
_w = np.array([.2126, .7152, .0722])
DELTA = np.vstack([_w * 219, (np.array([0, 0, 1]) - _w) / 1.8556 * 224, (np.array([1, 0, 0]) - _w) / 1.5748 * 224]).astype(np.float32)      # RGB 差多少 → YUV 差多少


def frame(b0, W, H, faces, P, roi=None):
    """直接改 yuv420p 的一張畫面，只動臉附近，其他地方一個位元都不變。roi：b0 只是整張畫面的一塊 (x, y, 寬, 高)"""
    x0, y0, w_, h_ = roi or (0, 0, W, H)
    n = w_ * h_
    Yp = b0[:n].reshape(h_, w_)
    U, V = b0[n:n * 5 // 4].reshape(h_ // 2, w_ // 2), b0[n * 5 // 4:n * 3 // 2].reshape(h_ // 2, w_ // 2)
    for f in faces:
        a, b, c, d = box(f, W, H)
        a, b, c, d = max(a, x0), max(b, y0), min(c, x0 + w_), min(d, y0 + h_)
        if c - a < 24 or d - b < 24:
            continue
        v = [Yp[b - y0:d - y0, a - x0:c - x0]] + [q[(b - y0) // 2:(d - y0) // 2, (a - x0) // 2:(c - x0) // 2] for q in (U, V)]
        if lib():                                                # 快速版自己會處理，不用先複製出來
            paint(*v, a, b, H, f, P)
            continue
        g = []
        for i, q in enumerate(v):
            g.append(buf(f"g{i}", q.shape, np.uint8))
            g[i][:] = q
        paint(*g, a, b, H, f, P)
        for q, z in zip(v, g):
            q[:] = z


def region(tracks, t0, n, fps, who, W, H):
    """這一段裡，臉會用到的範圍（整段固定一塊，對齊 16）→ (x, y, 寬, 高)"""
    q = [box(f, W, H) for i in range(n) for f in at(tracks, t0 + i / fps, who)]
    if not q:
        return None
    a, b, c, d = np.min([x[:2] for x in q], 0).tolist() + np.max([x[2:] for x in q], 0).tolist()
    a, b, c, d = a // 16 * 16, b // 16 * 16, min(W, -(-c // 16) * 16), min(H, -(-d // 16) * 16)
    return a, b, c - a, d - b


def direct(src, W, H):
    """整張畫面能不能一直留在顯示卡裡（不用縮放、不用轉方向）→ 解碼器名稱"""
    try:
        j = json.loads(subprocess.run([ST.FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,pix_fmt:stream_side_data=rotation", "-of", "json", src], capture_output=True, text=True, creationflags=NOWIN).stdout)["streams"][0]
    except (ValueError, KeyError, IndexError, OSError):
        return None
    if (j.get("width"), j.get("height")) != (W, H) or j.get("pix_fmt") not in ("yuv420p", "yuv420p10le") or any(x.get("rotation") for x in j.get("side_data_list") or []):
        return None
    return {"h264": "h264_cuvid", "hevc": "hevc_cuvid", "av1": "av1_cuvid", "vp9": "vp9_cuvid"}.get(j.get("codec_name"))


# ------------------------------------------------------------------ 輸出：處理切好的片段
def one(src, dst, t0, tracks, P, enc, beat=lambda: None, cut=None):
    """t0：這個片段在工作用影片的第幾秒。beat：每做好一格叫一次。
    cut：直接從原片切（{ss, n, fps, W, H, hw}），切和美顏一次做完，不用先壓一次再解開；沒給就是整個 src"""
    import queue
    import time
    if cut:
        W, H, rate, d = cut["W"], cut["H"], repr(cut["fps"]), cut["n"] / cut["fps"]
        fps = cut["fps"]
        ri = [*cut["hw"], "-ss", f"{cut['ss']:.3f}", "-i", src, "-an", "-frames:v", str(cut["n"]), "-t", f"{d + .5 / fps:.4f}", "-vf", f"scale={W}:{H},fps={rate},tpad=stop_mode=clone:stop_duration=1,format=yuv420p"]
        au = ["-ss", f"{cut['ss']:.3f}", "-t", f"{d + 1:.3f}", "-i", src]
        ac = ["-af", f"aresample=48000,apad=pad_dur=1,atrim=0:{d:.5f},afade=t=in:d=0.012,afade=t=out:st={max(d - 0.012, 0):.3f}:d=0.012", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    else:
        j = json.loads(subprocess.run([ST.FP, "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", src], capture_output=True, text=True, creationflags=NOWIN).stdout)["streams"][0]
        W, H, rate = j["width"], j["height"], j["r_frame_rate"]
        a, b = rate.split("/")
        fps = float(a) / float(b)
        ri, au, ac = ["-i", src, "-an"], ["-i", src], ["-c:a", "copy"]
    roi = cut and cut.get("dec") and region(tracks, t0, cut["n"], fps, P["who"], W, H)
    n = W * H * 3 // 2
    vin, vmap, pf = ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", rate, "-color_range", "tv", "-i", "-"], ["-map", "0:v"], ["-pix_fmt", "yuv420p"]
    if roi:                                                      # 整張 4K 留在顯示卡裡，只有臉那一塊拿出來算、再貼回去。每格少搬一百多 MB
        x_, y_, w_, h_ = roi
        n = w_ * h_ * 3 // 2
        sp = "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"      # 標記先寫成一樣，不然 FFmpeg 會自己插一個轉換，顯示卡裡的畫面不能轉
        t_ = ["-ss", f"{cut['ss']:.3f}", "-t", f"{d + .5 / fps:.4f}"]
        vin = ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w_}x{h_}", "-r", rate, "-color_range", "tv", "-i", "-"]
        if cut["dec"] == "cpu":                                  # 沒有顯示卡時測試用
            ri = [*t_, "-i", src, "-an", "-frames:v", str(cut["n"]), "-vf", f"fps={rate},crop={w_}:{h_}:{x_}:{y_},format=yuv420p"]
            vin += [*t_, "-i", src, "-filter_complex", f"[1:v]fps={rate},setpts=N/{rate}/TB,format=yuv420p[a];[a][0:v]overlay={x_}:{y_}:eof_action=endall:format=yuv420[v]"]
        else:
            ri = ["-c:v", cut["dec"], "-surfaces", "10", "-crop", f"{y_}x{H - y_ - h_}x{x_}x{W - x_ - w_}", *t_, "-i", src, "-an", "-frames:v", str(cut["n"]), "-vf", f"fps={rate},format=yuv420p"]
            vin = ["-init_hw_device", "cuda=cu", "-filter_hw_device", "cu", *vin, "-threads", "1", "-hwaccel", "cuda", "-hwaccel_device", "cu", "-hwaccel_output_format", "cuda", *t_, "-i", src,
                   "-filter_complex", f"[1:v]{sp},fps={rate},setpts=N/{rate}/TB,scale_cuda=format=yuv420p[a];[0:v]{sp},hwupload_cuda[b];[a][b]overlay_cuda=x={x_}:y={y_}:eof_action=endall[v]"]
            pf = []
        k = vin.index("-filter_complex")                         # 聲音是最後一個輸入，要排在濾鏡前面
        vin, vmap, au = vin[:k] + au + vin[k:], ["-map", "[v]"], []
    out_r, out_w = pipe(n * 2)
    in_r, in_w = pipe(n * 2)
    ai = "2" if roi else "1"
    rd = subprocess.Popen([ST.FF, "-v", "error", *ri, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdout=out_w, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    out_w.close()
    wr = subprocess.Popen([ST.FF, "-y", "-v", "error", *vin, *au, *vmap, "-map", f"{ai}:a:0?", *ac, *enc,
                           *pf, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", dst], stdin=in_r, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NOWIN)
    in_r.close()
    free = queue.Queue()                                         # 用完的記憶體拿回來再用，不要每格重新要 12MB
    err, got, put, T = [], queue.Queue(4), queue.Queue(3), [0.0, 0.0, 0.0]      # T：等讀、計算、等寫，各花幾秒
    th = threading.Thread(target=lambda: err.append(wr.stderr.read()), daemon=True)
    th.start()

    def reader():                                                # 讀、算、寫同時進行，不用互相等
        try:
            while True:
                try:
                    b = free.get_nowait()
                except queue.Empty:
                    b = bytearray(n)
                v, k = memoryview(b), 0
                while k < n:
                    q = out_r.readinto(v[k:])
                    if not q:
                        break
                    k += q
                got.put(b if k == n else None)
                if k < n:
                    return
        except (OSError, ValueError):
            got.put(None)

    def writer():
        ok = True
        while (b := put.get()) is not None:
            if ok:
                try:
                    v = memoryview(b)
                    while len(v):
                        v = v[in_w.write(v):]
                except OSError:
                    ok = False                                   # 編碼的程式先停了：剩下的丟掉，不要卡住
            free.put(b)
        try:
            in_w.close()
        except OSError:
            pass
    ths = [threading.Thread(target=f, daemon=True) for f in (reader, writer)]
    for x in ths:
        x.start()

    def calc(b, k):
        fs = at(tracks, t0 + k / fps, P["who"])
        if fs:
            frame(np.frombuffer(b, np.uint8), W, H, fs, P, roi)
        return b
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    i, k, end, run = 0, 0, False, deque()
    with ThreadPoolExecutor(2, initializer=pool) as ex:          # 兩格同時算，照順序寫出去
        while True:
            a_ = time.perf_counter()
            while not end and len(run) < 3:
                b = got.get()
                if b is None:
                    end = True
                else:
                    run.append(ex.submit(calc, b, k))
                    k += 1
            b_ = time.perf_counter()
            if not run:
                break
            b = run.popleft().result()
            c_ = time.perf_counter()
            put.put(b)
            T[0] += b_ - a_
            T[1] += c_ - b_
            T[2] += time.perf_counter() - c_
            i += 1
            beat()
            if wr.poll() is not None:
                break
    put.put(None)
    rd.kill()
    rd.wait()
    ths[1].join(120)
    th.join(120)
    if wr.wait() or not i or cut and i < cut["n"]:
        raise RuntimeError("美顏處理失敗：" + "\n".join(x[:200] for x in b"".join(err).decode("utf-8", "replace").splitlines())[:1500])
    return i, T


def pipe(size):
    """兩個程式之間傳畫面的管子。Windows 預設只有 4KB，4K 一格 12MB 要分三千次傳，會非常慢，所以開大一點"""
    if os.name == "nt":
        import _winapi
        import msvcrt
        r, w = _winapi.CreatePipe(None, min(size, 64 << 20))
        return os.fdopen(msvcrt.open_osfhandle(r, os.O_RDONLY | os.O_BINARY), "rb", 0), os.fdopen(msvcrt.open_osfhandle(w, os.O_BINARY), "wb", 0)
    r, w = os.pipe()
    return os.fdopen(r, "rb", 0), os.fdopen(w, "wb", 0)


_W = {}


def _child(work, cnt, sem=None):
    """另開的程式：每個各用一個核心，不會互相等"""
    import cv2
    import onejob
    onejob.awake()
    cv2.setNumThreads(1)
    pool()
    _W.update(r=load(work), n=cnt, sem=sem)


def _beat():
    with _W["n"].get_lock():
        _W["n"].value += 1


def prof(work):
    """work 裡有 _profile 檔（內容不是空的）時，記下每一步花多少時間"""
    try:
        return os.path.getsize(os.path.join(work, "_profile")) > 0
    except OSError:
        return False


def note(work, name, text):
    """寫紀錄。好幾個程式會同時寫，寫不進去就算了，不可以影響輸出"""
    try:
        with open(os.path.join(work, name), "a", encoding="utf-8") as h:
            h.write(text)
    except OSError:
        pass


def trim(f, W, H):
    """顯示卡解出來的畫面會補到 32 的倍數（4K 是 2176 高），多的是綠色的補邊。寫進檔頭裁掉，不用重壓。改過回傳 True"""
    j = json.loads(subprocess.run([ST.FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name", "-of", "json", f], capture_output=True, text=True, creationflags=NOWIN).stdout)["streams"][0]
    x, y = j["width"] - W, j["height"] - H
    if not x and not y:
        return False
    bsf = {"h264": "h264_metadata", "hevc": "hevc_metadata", "av1": ""}.get(j["codec_name"])
    if x < 0 or y < 0 or not bsf:
        raise RuntimeError(f"片段大小不對：{j['width']}x{j['height']}，應該是 {W}x{H}")
    r = subprocess.run([ST.FF, "-v", "error", "-y", "-i", f, "-map", "0", "-c", "copy", "-bsf:v", f"{bsf}=crop_right={x}:crop_bottom={y}", f + ".fit.mp4"], stdin=subprocess.DEVNULL, capture_output=True, creationflags=NOWIN)
    if r.returncode:
        raise RuntimeError("裁掉補邊失敗：" + r.stderr.decode("utf-8", "replace")[-200:])
    os.replace(f + ".fit.mp4", f)
    return True


def _work(x):
    """輪到才做：同時幾個由 render 看顯示卡記憶體決定"""
    if not _W.get("sem"):
        return _work1(x)
    with _W["sem"]:
        return _work1(x)


def _work1(x):
    """處理一段。顯示卡不行就改用 CPU，再不行回傳原因"""
    f, o, t0, P, enc, cut = x
    d = cut["n"] / cut["fps"]
    tr = [t for t in _W["r"]["tracks"] if t["s"] / FPS < t0 + d + .2 and (t["s"] + t["n"]) / FPS > t0 - .2]
    why = ""

    def log(m):                                                  # 哪裡慢、哪裡失敗，查問題用
        note(os.path.dirname(os.path.dirname(o)), "beauty_time.txt", m + "\n")
    for en in (enc, enc, ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-threads", "3"]):
        try:
            pf = os.path.join(os.path.dirname(os.path.dirname(o)), "_profile")
            if prof(os.path.dirname(pf)):                               # 查哪裡慢用：work 裡放一個 _profile 檔，結果寫在 beauty_prof.txt
                import cProfile
                import io
                import pstats
                pr = cProfile.Profile()
                n, T = pr.runcall(one, f, o + ".part.mp4", t0, tr, P, en, _beat, cut)
                h = io.StringIO()
                pstats.Stats(pr, stream=h).sort_stats("tottime").print_stats(22)
                note(pf[:-9], "beauty_prof.txt", f"\n==== {n} 格\n" + h.getvalue())
            else:
                n, T = one(f, o + ".part.mp4", t0, tr, P, en, _beat, cut)
            trim(o + ".part.mp4", cut["W"], cut["H"])
            os.replace(o + ".part.mp4", o)
            log(f"{n} 格　每格毫秒：等讀 {T[0] / n * 1000:.0f}　計算 {T[1] / n * 1000:.0f}　等寫 {T[2] / n * 1000:.0f}　{en[1]}{'　只搬臉' if cut.get('dec') else '　顯示卡解碼' if cut['hw'] else ''}{'' if lib() else '　（慢速版）'}")
            return ""
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            why, cut = str(e)[:1500], dict(cut, hw=[], dec=None)
            log(f"失敗：{why}")
    return why


def vram():
    """顯示卡還有多少記憶體（MB）。問不到就當 0"""
    try:
        return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, creationflags=NOWIN).stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def render(spans, frames, sizes, fps, clips, work, beauty, enc, hw=(), say=print, tick=None, src=None):
    """有臉的片段直接從原片切出來，順便做美顏 → {第幾段: 檔案}。沒有臉的不在裡面，roughcut.render 照平常切。
    frames：每段幾格；sizes：每段 (寬, 高)。做過的不重做。
    用好幾個程式一起算。超過 3 分鐘一格都沒動就重開，還是不行的那幾段就照平常切（沒有美顏），不會整支卡住"""
    import multiprocessing as mp
    import time
    P = clean(beauty)
    r = load(work, False)
    if not r:
        say("  美顏：先找出臉的位置…")
        seen = [0]

        def face(f):
            if f >= seen[0] + .05:
                seen[0] = f
                say(f"進度 1% 找臉的位置 {round(f * 100)}%（只有第一次）")
        track(work, clips, face)
        r = load(work, False)
    pj = ST._read(os.path.join(work, "proxy.json"), {})
    offs = pj.get("offsets") if isinstance(pj, dict) else None
    if not offs or len(offs) != len(clips):
        offs = [sum(c["duration"] for c in clips[:i]) for i in range(len(clips))]
    od = os.path.join(work, "segs_face")
    os.makedirs(od, exist_ok=True)
    out, made, todo, frm = {}, set(), [], {}
    for i, (c, s, e) in enumerate(spans):
        t0, f, k0 = offs[c] + s, clips[c]["path"], s
        if not any(t["s"] / FPS < t0 + e - s + .2 and (t["s"] + t["n"]) / FPS > t0 - .2 for t in r["tracks"]):
            continue
        if src and (g := src(i)):                                # 橫直混拍：先放進畫面再做美顏，臉的位置才對得上
            f, s = g, 0.0
        frm[i] = (f, s)
        st = os.stat(f)
        k = hashlib.md5(repr((VER, 9, P, f, st.st_size, int(st.st_mtime) if s == k0 else 0, r["id"], k0, frames[i], fps, sizes[i], enc)).encode()).hexdigest()[:16]
        out[i] = os.path.join(od, k + ".mp4")
        made.add(k + ".mp4")
        if not os.path.exists(out[i]):
            todo.append((frames[i], i, (f, out[i], t0, P, enc, dict(ss=s, n=frames[i], fps=fps, W=sizes[i][0], H=sizes[i][1], hw=[]))))
    new = {x[2][1] for x in todo}                                # 2026-12-24 以前做的片段底下可能有綠色補邊，沿用之前先裁掉
    ok = set(ST._read(os.path.join(od, "_fit.json"), []))
    for i, f in out.items():
        n = os.path.basename(f)
        if f not in new and n not in ok:
            try:
                trim(f, *sizes[i])
            except (RuntimeError, OSError, ValueError, KeyError, IndexError):
                os.remove(f)
                c, s, _ = spans[i]
                todo.append((frames[i], i, (frm[i][0], f, offs[c] + s, P, enc, dict(ss=frm[i][1], n=frames[i], fps=fps, W=sizes[i][0], H=sizes[i][1], hw=[]))))
    ST._write(os.path.join(od, "_fit.json"), sorted(made | ok)[-3000:])
    go1 = 4 if os.environ.get("VIDEOAI_CALM") else max(2, min(12 if (os.cpu_count() or 4) >= 20 else 8, (os.cpu_count() or 4) - 2))
    free = vram() if hw else 0
    dec = {}
    if os.environ.get("VIDEOAI_ROI") or enc[1] == "h264_nvenc" and free > 1300 * 2 + 1500:
        for x in todo:                                           # 大小跟原片一樣的：整張畫面留在顯示卡，只搬臉
            f, q = x[2][0], x[2][5]
            if (f, q["W"], q["H"]) not in dec:
                dec[(f, q["W"], q["H"])] = direct(f, q["W"], q["H"])
            q["dec"] = os.environ.get("VIDEOAI_ROI") or dec[(f, q["W"], q["H"])]
    if any(dec.values()) and free:
        go1 = min(go1, 8)
    elif free > 600 * min(go1, len(todo)) + 1500:                # 解碼也交給顯示卡，CPU 留給美顏。記憶體不夠時不要，不然編碼會失敗
        for x in todo:
            x[2][5]["hw"] = list(hw)
    say(f"  美顏：{len(todo)} 段要處理" + (f"，{len(made) - len(todo)} 段之前做過" if len(made) > len(todo) else ""))
    total, ctx = max(1, sum(n for n, *_ in todo)), mp.get_context("spawn")
    todo.sort(key=lambda x: -x[0])                               # 長的先做，最後才不會只剩一個在跑
    for go in (go1, 2):
        todo = [x for x in todo if not os.path.exists(x[2][1])]
        if not todo:
            break
        done0 = total - sum(n for n, *_ in todo)
        for v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ[v] = "1"
        cnt = ctx.Value("l", 0)
        gpu = bool(any(dec.values()) and free)
        many = min(go, len(todo))
        sem = ctx.Semaphore(2 if gpu else many)                  # 顯示卡記憶體塞滿會慢上百倍：先開 2 個，看一個實際用多少，再決定還能開幾個
        free0 = vram() if gpu else 0
        pool = ctx.Pool(many, _child, (work, cnt, sem))
        try:
            res = [pool.apply_async(_work, (x[2],)) for x in todo]
            last, t, tg, low, t_on = -1, time.time(), 0, free0, 0
            while not all(q.ready() for q in res):
                time.sleep(.5)
                if gpu and cnt.value > 0:
                    t_on = t_on or time.time()
                    low = min(low, vram())
                    if time.time() - t_on > 5:
                        gpu, one_ = False, max(500, (free0 - low) / min(2, many))
                        more = max(0, min(many, int((free0 - 1500) / one_)) - 2)
                        for _ in range(more):
                            sem.release()
                        note(work, "beauty_time.txt", f"顯示卡記憶體剩 {free0}MB，一個用 {one_:.0f}MB，同時做 {2 + more} 個\n")
                if time.time() - tg > 10 and prof(work):      # 查哪裡慢用
                    tg = time.time()
                    import pieces
                    g = pieces.load()
                    note(work, "beauty_time.txt", f"GPU {g} | 做好 {done0 + cnt.value} 格　{go} 個一起\n")
                if cnt.value != last:
                    last, t = cnt.value, time.time()
                elif time.time() - t > 180:
                    say("  美顏停住了，重新開始沒做完的片段…")
                    break
                if tick:
                    tick((done0 + cnt.value) / total)
            for q in res:
                if q.ready():
                    try:
                        if q.get():
                            say("  美顏有一段沒做好：" + q.get()[:300])
                    except Exception as e:  # noqa: BLE001
                        say(f"  美顏有一段沒做好：{str(e)[-200:]}")
        finally:
            pool.terminate()
            pool.join()
    bad = [x for x in todo if not os.path.exists(x[2][1])]
    for _, i, _ in bad:
        del out[i]
    if bad:
        say(f"  ⚠ 有 {len(bad)} 段美顏沒做成，先用原本的畫面")
    old = sorted((os.path.join(od, f) for f in os.listdir(od) if f not in made and f != "_fit.json"), key=os.path.getmtime)
    for f in old[:-30]:                                          # 4K 一段好幾十 MB，不要留太多
        try:
            os.remove(f)
        except OSError:
            pass
    return out
