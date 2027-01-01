# -*- coding: utf-8 -*-
"""封面用的圖：影片任何一秒的原畫質畫面、整支影片的總覽、精修過的去背、臉的美顏、剪輯師給的參考圖。
以前 Claude 只有事先挑好的十幾張，剪輯師說「抓 0:55 那一格」它拿不到又不講，就隨便拿一張充數。"""
import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import cover as CV
import studio as ST


# ------------------------------------------------------------------ 成品的第幾秒 → 原片的哪一格
def plan(proj):
    """跟剪輯器時間軸同一種時間（成品時間，插入的片段算在裡面）"""
    work = os.path.join(proj, "work")
    ctx, A = ST.context(os.path.join(proj, "job.json")), ST._read(os.path.join(work, "assets.json"), {})
    sp = ctx["spans"]
    body = sum(e - s for _, s, e in sp)

    def src(k):
        a = A.get(k) or {}
        return a.get("path") if a.get("type") in ("video", "image") and not a.get("alpha") and os.path.exists(a.get("path") or "") else None
    ins, over = [], []
    for m in ST._read(os.path.join(work, "marks.json"), []):
        if m.get("kind") == "insert":
            o = body if m.get("end") else ST.mark_time(sp, m.get("c"), m.get("t") or 0)
            if o is not None:
                ins.append((o, m.get("o") or 0, float(m.get("dur") or 3), src(m.get("key")), float(m.get("ss") or 0), bool(m.get("end"))))
    for p in ST._read(os.path.join(work, "placements.json"), []):
        if p.get("mode") == "full" and p.get("source") != "removed" and p.get("c") is not None and src(p.get("key")):
            o = ST.mark_time(sp, p["c"], p["t"])
            if o is not None:
                over.append((o, o + float(p.get("dur") or 3), src(p["key"]), float(p.get("ss") or 0)))
    ins.sort(key=lambda x: (x[5], x[0], x[1]))
    return {"proj": proj, "work": work, "clips": ctx["clips"], "spans": sp, "ins": ins, "over": over, "body": body, "total": body + sum(x[2] for x in ins if not x[5]), "job": ctx.get("job") or {}}


def find(P, t):
    """成品第 t 秒看到的 → {src, s, c}。c 有值是主影片（可以做美顏）"""
    t, add = min(max(0.0, t), P["total"] - .05), 0.0
    for o, _, d, src, ss, end in P["ins"]:
        if end or t < o + add:
            break
        if t < o + add + d:
            return {"src": src, "s": ss + t - o - add, "c": None} if src else None
        add += d
    b = t - add
    for o, e, src, ss in reversed(P["over"]):
        if o <= b < e:
            return {"src": src, "s": ss + b - o, "c": None}
    at = 0.0
    for c, s, e in P["spans"]:
        if b < at + e - s:
            return {"src": CV.source_for(P["clips"], c, P["work"])[0], "s": s + b - at, "c": c}
        at += e - s
    return None


def mmss(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


NOW = re.compile(r"(?:現在|目前|這)(?:個|張|一|停)?(?:的)?(?:格|畫面|播放)|播放頭")


def times(say, total, now=None):
    """從他說的話裡找出指定的秒數 → [秒]。「0:55」「55秒的」「1分20秒」「現在這一格」"""
    out, s = [], say
    for rx, f in ((r"(?<![\d:])(\d{1,2})\s*[:：]\s*(\d{2})(?![\d:：])", lambda m: int(m[1]) * 60 + int(m[2])), (r"(\d{1,2})\s*分\s*(\d{1,2})?\s*秒?(?!鐘)", lambda m: int(m[1]) * 60 + int(m[2] or 0)),
                  (r"(\d{1,3}(?:\.\d+)?)\s*秒(?!鐘|內|以內|看懂|就)", lambda m: float(m[1]))):
        for m in re.finditer(rx, s):
            out.append((m.start(), f(m)))
        s = re.sub(rx, lambda m: " " * len(m[0]), s)
    if now is not None and NOW.search(say):
        out.append((9999, float(now)))
    return [t for t in dict.fromkeys(x for _, x in sorted(out)) if t < total + .5][:5]


# ------------------------------------------------------------------ 美顏（照片版，同一套公式）
def beautify(im, P):
    """一張照片的臉做美顏。沒有臉就原樣回傳 → (圖, 有沒有做)"""
    import cv2
    import numpy as np
    from PIL import Image

    import beauty as B
    P = B.clean(P)
    if not B.active(P):
        return im, False
    w, h = im.width // 2 * 2, im.height // 2 * 2
    rgb = np.array(im.convert("RGB"))[:h, :w]
    bgr, faces = rgb[:, :, ::-1].copy(), []
    k = 640 / max(w, h)
    dw, dh = int(w * k) // 32 * 32, int(h * k) // 32 * 32
    _, r = B.detector(dw, dh).detect(cv2.resize(bgr, (dw, dh), interpolation=cv2.INTER_AREA))
    if r is None:
        return im, False
    net = B.Mesh()
    for q in r[:4]:
        x, y, bw, bh = q[:4] * np.tile([w / dw, h / dh], 2)
        e = q[4:8].reshape(2, 2) * [w / dw, h / dh]
        e = e[np.argsort(e[:, 0])]
        p, f = net(bgr, np.array([x + bw / 2, y + bh / 2]), float(np.arctan2(*(e[1] - e[0])[::-1])), 1.5 * max(bw, bh))
        for _ in range(2):
            p, f = net(bgr, *B.roi(p))
        s = B.tone(bgr, p) if f > .6 else None
        if s is not None:
            faces.append((p[B.USED].astype(np.float32) / h, np.asarray(s, np.float32), B.turn(p), bw))
    if not faces:
        return im, False
    big = max(f[3] for f in faces)
    faces = [f[:3] for f in faces if f[3] > .4 * big]
    x = rgb.astype(np.float32) / 255
    y = x @ np.array([.2126, .7152, .0722], np.float32)
    half = lambda z: cv2.resize(z, (w // 2, h // 2), interpolation=cv2.INTER_AREA)  # noqa: E731
    u, v = half((x[:, :, 2] - y) / 1.8556), half((x[:, :, 0] - y) / 1.5748)
    q = lambda z, a, b: np.clip(np.round(z * a + b), 0, 255).astype(np.uint8)  # noqa: E731
    buf = np.concatenate([q(y, 219, 16).ravel(), q(u, 224, 128).ravel(), q(v, 224, 128).ravel()])
    old = buf.astype(np.float32)
    B.frame(buf, w, h, faces, P)
    d, n = buf.astype(np.float32) - old, w * h                    # 只加上「差多少」，沒動到的地方一點都不變
    up = lambda z: cv2.resize(z.reshape(h // 2, w // 2), (w, h), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    dy, du, dv = d[:n].reshape(h, w) / 219, up(d[n:n * 5 // 4]) / 224, up(d[n * 5 // 4:]) / 224
    add = np.stack([dy + 1.5748 * dv, dy - .18732 * du - .46812 * dv, dy + 1.8556 * du], 2)
    out = np.array(im.convert("RGB"))
    out[:h, :w] = np.clip((x + add) * 255 + .5, 0, 255).astype(np.uint8)
    return Image.fromarray(out), True


WANT_B = re.compile(r"美顏|美白|磨皮|皮膚|膚質|氣色|瘦臉|痘|斑|黑眼圈|法令紋|皺紋|化妝|修臉|年輕|變漂亮|漂亮一點")


def looks(work, more=False):
    """封面的美顏：跟影片同一套；影片沒開就用自然。more：他說還要再美顏，加重"""
    import beauty as B
    b = B.clean((ST._read(os.path.join(work, "studio.json"), {}) or {}).get("beauty"))
    if not B.active(b):
        b = {**B.clean(B.PRESETS["soft"][1]), "who": b["who"]}
    if more:
        lo = {"smooth": 70, "spot": 85, "even": 65, "white": 35, "bag": 55, "fold": 45, "matte": 35, "teeth": 35, "bright": 40, "sharp": 25, "slim": 20, "vface": 15, "eye": 10}
        b = {**b, **{k: min(100, max(v, round(b[k] * 1.35))) for k, v in lo.items()}}
    return b


# ------------------------------------------------------------------ 去背：先找到人，再放大那一塊精修邊緣
def person(im):
    """→ RGBA（裁到剛好），沒有人回 None"""
    import cv2
    import numpy as np
    from PIL import Image
    from rembg import new_session, remove
    a0 = np.array(CV.cutout(im, "person").split()[3])
    ys, xs = np.where(a0 > 90)
    if len(xs) < .004 * a0.size:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    mx, my = int((x1 - x0) * .1) + 8, int((y1 - y0) * .06) + 8
    box = (max(0, x0 - mx), max(0, y0 - my), min(im.width, x1 + mx), min(im.height, y1 + my))
    c, a = im.crop(box).convert("RGB"), a0[box[1]:box[3], box[0]:box[2]].astype(np.float32)
    try:
        if "isnet-general-use" not in CV._SESS:
            CV._SESS["isnet-general-use"] = new_session("isnet-general-use")
        m = np.array(remove(c, session=CV._SESS["isnet-general-use"], only_mask=True).resize(c.size, Image.BICUBIC)).astype(np.float32)
        g = max(5, int(min(a.shape) * .03)) | 1
        near = cv2.dilate((a > 90).astype(np.uint8), np.ones((g, g), np.uint8))      # 只留人附近的，背景的家具不要
        m *= cv2.GaussianBlur(near.astype(np.float32), (0, 0), g / 4)
        u, v = m > 128, a > 128
        if (u & v).sum() / max(1, (u | v).sum()) > .8:           # 兩個模型看到的是同一個人才用精修的
            n = max(3, int(min(a.shape) * .012)) | 1              # 精修的只管邊緣，裡面照原本的：白外套站在白牆前會被它當成背景挖掉
            a = np.maximum(m, cv2.GaussianBlur(cv2.erode(a, np.ones((n, n), np.uint8)), (0, 0), n / 3))
    except Exception as e:  # noqa: BLE001
        print("精修去背略過：", repr(e)[:120], flush=True)
    a = np.clip((a - 28) / 200, 0, 1)
    # 邊緣的顏色換成人自己的：不然會帶到原本背景，貼到別的底上就有一圈毛邊
    rgb = np.array(c)
    core = (a > .97).astype(np.uint8)
    core = cv2.erode(core, np.ones((3, 3), np.uint8), iterations=max(1, round(min(a.shape) / 700)))
    if core.any():
        _, lab = cv2.distanceTransformWithLabels(1 - core, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        L = np.zeros(lab.max() + 1, np.int64)
        idx = np.flatnonzero(core)
        L[lab.ravel()[idx]] = idx
        fill = rgb.reshape(-1, 3)[L[lab]].astype(np.float32)
        fill = cv2.GaussianBlur(fill, (0, 0), max(1, min(a.shape) / 900))
        k = np.clip((1 - a) * 1.6, 0, 1)[..., None] * (1 - core[..., None])
        rgb = np.clip(rgb * (1 - k) + fill * k, 0, 255).astype(np.uint8)
    out = Image.fromarray(np.dstack([rgb, (a * 255).astype(np.uint8)]), "RGBA")
    bb = out.split()[3].point(lambda z: 255 if z > 40 else 0).getbbox()
    if not bb:
        return None
    o = out.crop(bb)
    x, y = box[0] + bb[0], box[1] + bb[1]
    o.info["edge"] = [s for s, t in (("左", x < 6), ("右", x + o.width > im.width - 6), ("下", y + o.height > im.height - 6)) if t]
    return o


# ------------------------------------------------------------------ 放進封面的 pic 資料夾
def save(d, im, name, where, more=False, work=None, cut=True):
    """一張畫面＋去背的人 → 說明。im 是原畫質"""
    from PIL import Image
    pic, rows = os.path.join(d, "pic"), []
    os.makedirs(pic, exist_ok=True)
    try:
        im, did = beautify(im, looks(work, more)) if work else (im, False)
    except Exception as e:  # noqa: BLE001
        print("封面美顏略過：", repr(e)[:160], flush=True)
        did = False
    big = im.convert("RGB")
    big.thumbnail((2600, 2600), Image.LANCZOS)
    big.save(os.path.join(pic, name + ".jpg"), quality=93)
    fc = CV.faces(big)
    rows.append(f"pic/{name}.jpg　{where}，{big.width}×{big.height}" + (f"，臉在 x {fc[0][0]}～{fc[0][0] + fc[0][2]}、y {fc[0][1]}～{fc[0][1] + fc[0][3]}" if fc else "") + ("，臉做過美顏" if did else ""))
    p = person(im) if cut else None
    if p:
        e = p.info.get("edge") or []
        p.thumbnail((2200, 2200), Image.LANCZOS)
        p.save(os.path.join(pic, name + "p.png"))
        rows.append(f"pic/{name}p.png　同一格去背的人（透明），{p.width}×{p.height}" + (f"，{'、'.join(e)}邊被原畫面切斷，要貼齊畫面邊緣或藏起來" if e else ""))
    return rows


def shot(P, d, t, more=False):
    """成品第 t 秒 → 放進 pic，回傳 [說明]。檔名 t0m55"""
    from PIL import Image
    x = find(P, t)
    os.makedirs(os.path.join(d, "pic"), exist_ok=True)
    if not x or not x["src"]:
        return []
    name, tmp = f"t{int(t // 60)}m{int(t % 60):02d}" + ("b" if more else ""), os.path.join(d, f"_shot{threading.get_ident()}.png")
    if x["src"].lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp")):
        im = Image.open(x["src"]).convert("RGB")
    elif CV.grab(x["src"], x["s"], tmp, 3840):
        im = Image.open(tmp).convert("RGB")
        im.load()
        os.remove(tmp)
    else:
        return []
    rows = save(d, im, name, f"成品 {mmss(t)} 的畫面，原畫質", more, P["work"])
    if len(rows) > 1 and x["c"] is not None:
        try:
            b = plate(im, x["src"], x["s"], P["clips"][x["c"]].get("duration") or x["s"] + 1)
        except Exception as e:  # noqa: BLE001
            print("沒有人的背景略過：", repr(e)[:120], flush=True)
            b = None
        if b:
            b.thumbnail((2600, 2600), Image.LANCZOS)
            b.save(os.path.join(d, "pic", name + "bg.jpg"), quality=93)
            rows.append(f"pic/{name}bg.jpg　同一個畫面，人已經拿掉，{b.width}×{b.height}。要在上面另外放去背的人就用這張當底，不然會有兩個人")
        else:
            rows[0] += "。畫面裡有人，拿來當底又另外放去背的人會變成兩個人，要把原本那個裁掉或擋住"
    return rows


def plate(im, src, s, dur):
    """固定鏡頭拍的：同一段前後多看幾格，人走開的時候露出來的背景拼起來 → 沒有人的畫面。鏡頭有動就回 None"""
    import cv2
    import numpy as np
    import tempfile
    from PIL import Image
    T = sorted({round(min(max(.1, s + k), dur - .2), 1) for k in (-90, -70, -52, -38, -26, -16, -8, 8, 16, 26, 38, 52, 70, 90)} - {round(s, 1)})
    with tempfile.TemporaryDirectory() as tmp:
        fs = [os.path.join(tmp, f"{i}.png") for i in range(len(T))]
        with ThreadPoolExecutor(3) as ex:
            ok = list(ex.map(lambda i: CV.grab(src, T[i], fs[i], 3840), range(len(T))))
        L = [im.convert("RGB")] + [Image.open(f).convert("RGB") for f, k in zip(fs, ok) if k]
    L = [x for x in L if x.size == im.size]
    k = 960 / max(im.size)
    sz = (round(im.width * k), round(im.height * k))
    S = [np.array(x.resize(sz, Image.BILINEAR)).astype(np.int16) for x in L]
    g = max(9, sz[0] // 45) | 1
    M = [cv2.dilate((np.array(CV.cutout(Image.fromarray(q.astype(np.uint8)), "person").split()[3]) > 40).astype(np.uint8), np.ones((g, g), np.uint8)) for q in S]
    good = [0]
    for i in range(1, len(L)):
        u = (M[0] | M[i]) == 0
        if u.sum() > .2 * u.size and np.median(np.abs(S[i] - S[0]).max(2)[u]) < 7 and np.abs(S[i] - S[0]).max(2)[u].mean() < 14:
            good.append(i)                                       # 鏡頭沒有動、光線也差不多的才拿來用
    if len(good) < 5:
        return None
    # 先拼出沒有人的樣子，再看這一格跟它哪裡不一樣：手上的紙、影子去背抓不到，也要一起拿掉
    Z = np.stack([S[i] for i in good[1:]]).astype(np.float32)
    Z[np.stack([M[i] for i in good[1:]]) > 0] = np.nan
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bg = np.nanmedian(Z, 0)
    dif = (cv2.GaussianBlur(np.nan_to_num(np.abs(S[0] - bg), nan=255).max(2).astype(np.float32), (0, 0), 1.2) > 22).astype(np.uint8)
    dif = cv2.morphologyEx(dif, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, lab = cv2.connectedComponents(cv2.dilate(dif | M[0], np.ones((g, g), np.uint8)))
    M[0] = np.isin(lab, np.unique(lab[M[0] > 0])).astype(np.uint8)
    need = M[0] > 0
    if need.mean() > .7:
        return None
    free = sum(((M[i] == 0) & need) for i in good[1:])
    if (free[need] > 0).mean() < .985:            # 有地方從頭到尾都被人擋住
        return None
    ys, xs = np.where(need)
    f = 1 / k
    pad = 12
    x0, x1, y0, y1 = [int(v) for v in (max(0, xs.min() * f - pad), min(im.width, (xs.max() + 1) * f + pad), max(0, ys.min() * f - pad), min(im.height, (ys.max() + 1) * f + pad))]
    box, wh = (x0, y0, x1, y1), (x1 - x0, y1 - y0)
    A, W = [], []
    for i in good[1:]:
        A.append(np.array(L[i].crop(box)).astype(np.float32))
        W.append(cv2.resize(M[i], im.size, interpolation=cv2.INTER_LINEAR)[y0:y1, x0:x1] == 0)
    A, W = np.stack(A), np.stack(W)
    A[~W] = np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        med = np.nanmedian(A, 0)
    o = np.array(L[0].crop(box)).astype(np.float32)
    bad = np.isnan(med).any(2)
    m = cv2.GaussianBlur(cv2.resize(M[0], im.size, interpolation=cv2.INTER_LINEAR)[y0:y1, x0:x1].astype(np.float32), (0, 0), max(2, wh[0] / 120))
    med[bad] = o[bad]
    fill = med.astype(np.uint8)
    if bad.any():
        fill = cv2.inpaint(fill, bad.astype(np.uint8), 5, cv2.INPAINT_TELEA)
    m = np.clip(m * 1.6, 0, 1)[..., None]
    out = L[0].copy()
    out.paste(Image.fromarray(np.clip(o * (1 - m) + fill * m, 0, 255).astype(np.uint8)), (x0, y0))
    return out


def ref(d, files, work):
    """剪輯師自己加的圖（covers\\ref）→ [說明]"""
    from PIL import Image
    rows = []
    for i, f in enumerate(files[:6]):
        p = os.path.join(work, "covers", "ref", os.path.basename(str(f)))
        if not os.path.exists(p):
            continue
        im = Image.open(p)
        al = im.mode in ("RGBA", "LA", "P") and im.convert("RGBA").split()[3].getextrema()[0] < 250
        n = f"r{hashlib.md5(os.path.basename(p).encode()).hexdigest()[:4]}"
        os.makedirs(os.path.join(d, "pic"), exist_ok=True)
        if al:
            im.convert("RGBA").save(os.path.join(d, "pic", n + ".png"))
            rows.append(f"pic/{n}.png　剪輯師給的圖 {i + 1}（透明），{im.width}×{im.height}")
        else:
            rows += save(d, im.convert("RGB"), n, f"剪輯師給的圖 {i + 1}")
    return rows


def sheet(P, d, say=lambda m: None, n=60):
    """整支成品的總覽：每格左上角是成品時間 → [檔名]。剪接沒變就用上次的"""
    import edit_ai as ED
    from PIL import Image
    keep = os.path.join(P["work"], "covers", "film")
    sig = hashlib.md5(json.dumps([P["spans"], P["ins"], P["over"], n], default=str).encode()).hexdigest()
    old = ST._read(os.path.join(keep, "i.json"), {})
    if old.get("sig") != sig or not all(os.path.exists(os.path.join(keep, f)) for f in old["fs"]):
        say("看整支影片…")
        os.makedirs(keep, exist_ok=True)
        m = min(n, max(8, int(P["total"] / 2)))
        T = [P["total"] * (i + .5) / m for i in range(m)]

        def one(i):
            x, f = find(P, T[i]), os.path.join(keep, f"_{i}.jpg")
            if not x or not x["src"]:
                return None
            px = os.path.join(P["work"], f"proxy_c{x['c']}.mp4")
            src = px if x["c"] is not None and os.path.exists(px) else x["src"]
            if src.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp")):
                Image.open(src).convert("RGB").resize((480, 270)).save(f)
            elif not CV.grab(src, x["s"], f, 480):
                return None
            return f, mmss(T[i])
        with ThreadPoolExecutor(6) as ex:
            L = [x for x in ex.map(one, range(m)) if x]
        fs = []
        for i in range(0, len(L), 30):
            fs.append(f"影片{i // 30 + 1}.jpg")
            ED.sheet(L[i:i + 30], os.path.join(keep, fs[-1]), 5, 340)
        for f, _ in L:
            os.remove(f)
        old = {"sig": sig, "fs": fs}
        ST._write(os.path.join(keep, "i.json"), old)
    import shutil
    for f in old["fs"]:
        shutil.copy(os.path.join(keep, f), os.path.join(d, f))
    return list(old["fs"])


def prettier(d, html):
    """他說還要再美顏：把這張封面用到的人做一份加重的 → [說明]。透明的照樣透明"""
    from PIL import Image
    rows = []
    for f in dict.fromkeys(re.findall(r"pic/([\w.-]+\.(?:png|jpg))", html)):
        p = os.path.join(d, "pic", f)
        if not os.path.exists(p):
            continue
        im = Image.open(p)
        im.load()
        try:
            o, did = beautify(im, looks(os.path.dirname(os.path.dirname(os.path.dirname(d))), True))
        except Exception as e:  # noqa: BLE001
            print("封面加強美顏略過：", repr(e)[:160], flush=True)
            continue
        if not did:
            continue
        a, b = os.path.splitext(f)
        n = f"{a}b{b}"
        if im.mode == "RGBA":
            o = o.convert("RGB")
            o.putalpha(im.split()[3])
            o.save(os.path.join(d, "pic", n))
        else:
            o.save(os.path.join(d, "pic", n), quality=93)
        rows.append(f"pic/{n}　{f} 的臉再加強美顏，大小一樣，直接換檔名就好")
    return rows


def board(d, names, out, big=900):
    """要給 Claude 看清楚的圖，拼大一點、標檔名 → 檔名"""
    from PIL import Image, ImageDraw
    L = []
    for n in names[:6]:
        im = Image.open(os.path.join(d, "pic", n))
        t = Image.new("RGB", im.size, (120, 120, 124))
        t.paste(im.convert("RGB"), (0, 0), im.split()[3] if im.mode == "RGBA" else None)
        t.thumbnail((big if len(names) < 3 else 640, 560))
        L.append((t, n))
    if not L:
        return None
    cols = min(3, len(L))
    w, h = max(t.width for t, _ in L) + 10, max(t.height for t, _ in L) + 34
    S = Image.new("RGB", (cols * w, -(-len(L) // cols) * h), (18, 18, 20))
    dr = ImageDraw.Draw(S)
    for i, (t, n) in enumerate(L):
        x, y = i % cols * w, i // cols * h
        dr.text((x + 6, y + 3), n, font=CV.font(20), fill=(255, 230, 0))
        S.paste(t, (x + 5, y + 30))
    S.save(os.path.join(d, out), quality=88)
    return out
