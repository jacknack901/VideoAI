"""固定圖示：一直放在四個角落的 Logo、帳號、店名。
- 每支影片都放：記在 brands\\<品牌>\\brand.json 的 fixed，圖在 brands\\<品牌>\\fixed。沒有 fixed 時沿用舊的 logo 和 overlays，第一次修改才寫成 fixed
- 只有這支影片：記在 work\\fixed.json 的 items，圖在 work\\fixed。off 是這支影片不放的代號
- 位置是「哪個角落＋離邊多遠」：w、mx、my 都是畫面寬度的比例，橫式直式都不會跑掉。預覽（editor/fixed.js 的 fiCss）和輸出（overlay）算法一樣"""
import json
import os
import re
import shutil
import threading
import time

import safe
import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
POS = ("top_left", "top_right", "bottom_left", "bottom_right")
IMG = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".gif"}
EDGE = .01                                                      # 預設離邊多遠
LOCK = threading.RLock()


def num(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return round(min(hi, max(lo, v)), 4) if v == v else d


def clean(x):
    return {"id": str(x["id"]), "file": x["file"], "name": str(x.get("name") or "圖示")[:30], "pos": x.get("pos") if x.get("pos") in POS else "top_left", "w": num(x.get("w"), .15, .03, .6),
            "mx": num(x.get("mx"), EDGE, 0, .45), "my": num(x.get("my"), EDGE, 0, .8), "op": num(x.get("op"), 1.0, .1, 1), "show": [k for k in ("long", "short") if k in (x.get("show") or [])],
            **({"orig": x["orig"], "cutf": x.get("cutf"), "cut": bool(x.get("cut"))} if x.get("orig") else {})}


def size(ar, vertical=False):
    """建議大小（ar 是高除以寬）：Logo 高度約畫面寬的 5%，長條的帳號最寬 15%。直式畫面窄，放大 1.8 倍。fixed.js 的 fiFit 一樣"""
    return round(min(.15, .05 / max(ar, .01)) * (1.8 if vertical else 1), 4)


def tight(name, rel):
    """舊的 Logo 圖四周常有透明空白，放角落會往內縮。→ (裁好的檔, 內容占原本多寬)"""
    from PIL import Image
    p = os.path.join(bdir(name), rel)
    try:
        o = f"fixed/t_{re.sub(r'[^0-9A-Za-z]+', '_', os.path.splitext(rel)[0])}_{int(os.path.getmtime(p))}.png"
        q = os.path.join(bdir(name), o)
        with Image.open(p) as im:
            w = im.width
            if os.path.exists(q):
                with Image.open(q) as t:
                    return o, t.width / w
            t = trim(im.convert("RGBA"))
        if t.width > w * .98 and t.height > im.height * .98:
            return rel, 1
        os.makedirs(os.path.dirname(q), exist_ok=True)
        t.save(q)
        return o, t.width / w
    except OSError:
        return rel, 1


def of_brand(b, name):
    """brand.json → 固定圖示"""
    if isinstance(b.get("fixed"), list):
        return [clean(x) for x in b["fixed"] if x.get("file")]
    old = [("logo", "Logo", b.get("logo") or {}, "top_left", 12)] + [(f"ov{i}", "圖示", o, "top_right", 15) for i, o in enumerate(b.get("overlays") or [])]
    out = []
    for i, n, o, p, s in old:
        if o.get("file"):
            f, k = tight(name, o["file"])
            out.append(clean({"id": i, "file": f, "name": n, "pos": o.get("position") or p, "w": (o.get("size_pct") or s) / 100 * k, "op": o.get("opacity", 1), "show": o.get("show_on") or []}))
    return out


def bdir(name):
    return os.path.join(BASE, "brands", name)


def bread(name):
    return ST._read(os.path.join(bdir(name), "brand.json"), None) if name else None


def items(name, work, brand=None):
    """→ 全部的固定圖示，加上 scope、path、off。圖檔不見的不列"""
    pj = ST._read(os.path.join(work, "fixed.json"), {})
    b = brand if brand is not None else bread(name) or {}
    out = [{**x, "scope": "brand", "path": os.path.join(bdir(name), x["file"]), "off": x["id"] in pj.get("off", [])} for x in (of_brand(b, name) if name else [])]
    out += [{**clean(x), "scope": "proj", "path": os.path.join(work, x["file"]), "off": False} for x in pj.get("items", [])]
    return [x for x in out if os.path.isfile(x["path"])]


def active(name, work, kind, brand=None):
    return [x for x in items(name, work, brand) if kind in x["show"] and not x["off"]]


def overlay(x, W, H):
    """→ (縮放, overlay 的位置)"""
    mx, my = safe.edge(x["pos"], x["mx"], x["my"]) if H > W else (x["mx"], x["my"])      # 直式要避開平台的按鈕
    m, n = round(W * mx), round(W * my)
    v, h = x["pos"].split("_")
    return f"scale={max(2, round(W * x['w']))}:-1", f"{m if h == 'left' else f'W-w-{m}'}:{n if v == 'top' else f'H-h-{n}'}"


def state(name, work, kind):
    from PIL import Image
    out = []
    for x in items(name, work):
        try:
            with Image.open(x["path"]) as im:
                ar = im.height / im.width
        except OSError:
            continue
        out.append({**{k: v for k, v in x.items() if k not in ("path", "file", "orig", "cutf")}, "can_cut": bool(x.get("orig")), "ar": round(ar, 4), "v": int(os.path.getmtime(x["path"])) % 10 ** 7, "f": os.path.basename(x["file"])})
    return {"brand": name or "", "kind": kind, "items": out}


# ------------------------------------------------------------------ 不要蓋到別的圖
def tops(name, work, kind, k):
    """上面兩個角落的圖示占的範圍 → [(左, 右, 下緣)]，都是畫面的比例。k 是畫面寬除以高"""
    out = []
    for x in state(name, work, kind)["items"]:
        if x["pos"].startswith("top") and kind in x["show"] and not x["off"]:
            mx, my = safe.edge(x["pos"], x["mx"], x["my"]) if k < 1 else (x["mx"], x["my"])
            left = x["pos"].endswith("left")
            out.append((mx if left else 1 - mx - x["w"], mx + x["w"] if left else 1 - mx, (my + x["w"] * x["ar"]) * k))
    return out


def clear(T, b):
    """素材的位置會蓋到上面的圖示 → 往下移多少才不會，不會蓋到回傳 None。fixed.js 的 fiClear 一樣"""
    if b.get("x") is None or b.get("w", 1) > .6:
        return None
    low = max([t[2] for t in T if b["y"] < t[2] - .005 and min(b["x"] + b["w"], t[1]) - max(b["x"], t[0]) > .25 * (t[1] - t[0])], default=0)
    return round(low + .015, 4) if low else None


def dodge(pls, name, work, clips, job, only):
    """剛放上去的素材（only 是代號）避開角落的圖示"""
    w, h = clips[0].get("w") or 16, clips[0].get("h") or 9
    T = tops(name, work, job.get("type") or ("short" if h > w else "long"), w / h)
    for p in pls:
        if p["key"] in only and (y := clear(T, p)) is not None:
            p["y"] = y


# ------------------------------------------------------------------ 圖片
def trim(im):
    bb = im.split()[3].point(lambda v: 255 if v > 12 else 0).getbbox()
    return im.crop(bb) if bb else im


def cutout(im):
    """去背。四周是同一個顏色就直接去掉那個顏色（Logo 邊緣比較乾淨），不然用去背模型"""
    import cv2
    import numpy as np
    from PIL import Image
    a = np.array(im.convert("RGB"))
    h, w = a.shape[:2]
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]).astype(int)
    c = np.median(edge, 0)
    if (np.abs(edge - c).max(1) < 18).mean() > .97:
        d = np.abs(a.astype(np.int16) - c.astype(np.int16)).max(2)
        m = np.zeros((h + 2, w + 2), np.uint8)
        near = (d < 26).astype(np.uint8)
        near = cv2.copyMakeBorder(near, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
        m = np.zeros((h + 4, w + 4), np.uint8)
        cv2.floodFill(near, m, (0, 0), 2)
        bg = (near[1:-1, 1:-1] == 2).astype(np.uint8)
        rim = cv2.dilate(bg, np.ones((3, 3), np.uint8)) & (1 - bg)      # 邊緣一圈照顏色差多少變半透明，並扣掉混進去的底色
        al = np.where(bg == 1, 0, 255).astype(np.float32)
        al = np.where(rim == 1, np.clip(d / 110, .25, 1) * 255, al)
        k = np.maximum(al / 255, .05)[..., None]
        rgb = np.where(rim[..., None] == 1, np.clip((a - c * (1 - k)) / k, 0, 255), a)
        out = Image.fromarray(np.dstack([rgb, al]).astype(np.uint8), "RGBA")
    else:
        import cover
        cover.need_libs()
        out = cover.cutout(im.convert("RGB"), "product").convert("RGBA")
    if (np.asarray(out)[..., 3] > 40).mean() < .02:
        raise ValueError("去背後沒有東西")
    return out


def _slot(scope, name, work):
    root = bdir(name) if scope == "brand" else work
    os.makedirs(os.path.join(root, "fixed"), exist_ok=True)
    return root


def _edit(scope, name, work, f):
    """讀 → 改清單 → 存。f(list) 可以直接改清單"""
    if scope == "brand":
        b = bread(name)
        if b is None:
            raise ValueError("先在上面選這支影片的品牌")
        L = of_brand(b, name)
        f(L)
        ST._write(os.path.join(bdir(name), "brand.json"), {**b, "fixed": L})
    else:
        p = os.path.join(work, "fixed.json")
        d = ST._read(p, {})
        L = [clean(x) for x in d.get("items", [])]
        f(L)
        ST._write(p, {**d, "items": L})


def add(path, title, scope, name, work, kind, keep_bg=False, vertical=False):
    from PIL import Image, ImageOps
    if scope == "brand" and not name:
        scope = "proj"
    try:
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    except Exception as e:  # noqa: BLE001
        raise ValueError("這個檔案不是可以用的圖片") from e
    im.thumbnail((1600, 1600))
    i = f"f{int(time.time() * 1000):x}"
    root = _slot(scope, name, work)
    x = {"id": i, "name": re.sub(r"\s+", " ", title).strip()[:30] or "圖示", "show": [kind]}
    if im.split()[3].getextrema()[0] < 250:                      # 本來就是透明背景
        x["file"] = f"fixed/{i}.png"
        im = trim(im)
        im.save(os.path.join(root, x["file"]))
    else:
        x["orig"] = x["file"] = f"fixed/{i}_o.png"
        im.save(os.path.join(root, x["file"]))
        if not keep_bg:
            try:
                c = trim(cutout(im))
                x["cutf"] = x["file"] = f"fixed/{i}.png"
                c.save(os.path.join(root, x["file"]))
                x["cut"] = True
                im = c
            except Exception as e:  # noqa: BLE001  （去背失敗就用原圖）
                print("固定圖示去背失敗，先用原圖：", e, flush=True)
    x["w"] = size(im.height / im.width, vertical)
    with LOCK:
        busy = {y["pos"] for y in active(name, work, kind)}
        x["pos"] = next((p for p in POS if p not in busy), "top_left")
        _edit(scope, name, work, lambda L: L.append(clean(x)))
    return i


def do(b, name, work, kind):
    """介面的動作：set 改設定、del 移除、off 這支不放、scope 換成每支或只有這支、cut 去背開關、swap 左右對調"""
    op, i = b.get("op"), str(b.get("id") or "")
    with LOCK:
        L = {x["id"]: x for x in items(name, work)}
        if op == "swap":
            sw = lambda p: p.replace("left", "?").replace("right", "left").replace("?", "right")
            for sc in {x["scope"] for x in L.values() if kind in x["show"]}:
                _edit(sc, name, work, lambda l_: [y.update(pos=sw(y["pos"])) for y in l_ if kind in y["show"]])
            return
        x = L.get(i)
        if not x:
            raise ValueError("找不到這個圖示，請重新整理")
        sc = x["scope"]

        def one(f):
            _edit(sc, name, work, lambda l_: [f(y) for y in l_ if y["id"] == i])
        if op == "set":
            p = {k: v for k, v in (b.get("v") or {}).items() if k in ("name", "pos", "w", "mx", "my", "op", "show")}
            one(lambda y: y.update(clean({**y, **p})))
        elif op == "cut":
            if not x.get("orig"):
                raise ValueError("這張本來就是透明背景")
            root = _slot(sc, name, work)
            on, cf = bool(b.get("on")), x.get("cutf")
            if on and not cf:
                from PIL import Image
                cf = f"fixed/{i}.png"
                try:
                    trim(cutout(Image.open(os.path.join(root, x["orig"])))).save(os.path.join(root, cf))
                except Exception as e:  # noqa: BLE001
                    raise ValueError("這張圖去背沒有成功，先用原圖") from e
            one(lambda y: y.update(cut=on, cutf=cf, file=cf if on else y["orig"]))
        elif op == "off":
            p = os.path.join(work, "fixed.json")
            d = ST._read(p, {})
            s = set(d.get("off", [])) - {i} | ({i} if b.get("on") else set())
            ST._write(p, {**d, "off": sorted(s)})
        elif op == "del":
            _edit(sc, name, work, lambda l_: l_.__setitem__(slice(None), [y for y in l_ if y["id"] != i]))     # 圖檔留著
        elif op == "scope":
            to = "brand" if b.get("to") == "brand" else "proj"
            if to == sc:
                return
            if to == "brand" and not name:
                raise ValueError("先在上面選這支影片的品牌")
            src, dst, y = _slot(sc, name, work), _slot(to, name, work), clean(x)
            y["id"] = n = f"f{int(time.time() * 1000):x}"
            for k in ("file", "orig", "cutf"):
                if y.get(k):
                    f = f"fixed/{n}{'_o' if y[k] == y.get('orig') and k != 'cutf' else ''}{os.path.splitext(y[k])[1].lower()}"
                    shutil.copy2(os.path.join(src, x[k]), os.path.join(dst, f))
                    y["_" + k] = f
            for k in ("file", "orig", "cutf"):
                if "_" + k in y:
                    y[k] = y.pop("_" + k)
            _edit(to, name, work, lambda l_: l_.append(clean(y)))
            _edit(sc, name, work, lambda l_: l_.__setitem__(slice(None), [z for z in l_ if z["id"] != i]))
        else:
            raise ValueError("不認得的動作")
