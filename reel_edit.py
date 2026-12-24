# -*- coding: utf-8 -*-
"""精華短影音的編輯器（畫面在 editor/reel.js）。都在本機算，不用 AI。
open_ 把一支精華攤開：句子（可以刪句、刪字、換順序、加句）、設計的畫面（HTML，可以改字、換圖、移動）、B 畫面、音樂。
save 存回 shorts.json 和 work\\reels\\<代號>\\plan.json，並記 edited。畫面等輸出時才拍：ready（finish.py 呼叫），沒改的不重拍。
sync 把手動改過的結果換回行號，之後「請 Claude 改」才接得上。"""
import copy
import os
import re

import reel as RL
import studio as ST

PAD0, PAD1 = .04, .12


def _get(work, rid):
    it = next((x for x in RL._items(work) if x["id"] == rid and x.get("reel")), None)
    R = ST._read(os.path.join(RL.rdir(work, rid), "plan.json"), None) if it else None
    if not it or not R:
        raise RuntimeError("找不到這支精華，可能已經拿掉了")
    return it, R


def _words(ctx):
    """留在長片裡的每個字 [第幾段, 開始, 結束, 字]，照原片時間"""
    out = []
    for p in ctx["phrases"]:
        for w in p["words"]:
            t, m = w.get("t2", w["t"]), (w["s"] + w["e"]) / 2
            if str(t).strip() and any(c == p["c"] and s - .02 <= m < e + .02 for c, s, e in ctx["spans"]):
                out.append([p["c"], round(w["s"], 3), round(w["e"], 3), t])
    return out


def _within(ws, ps):
    return [w for c, s, e in ps for w in ws if w[0] == c and s - .01 <= (w[1] + w[2]) / 2 < e + .01]


def _line(ctx, i, ws):
    """長片的一行 → {i, text, base（原片範圍，前後多留一點點）, words}"""
    import bili
    L = ctx["lines"]
    x = L[i]
    a = max(0.0, x["o"] - PAD0, L[i - 1]["oe"] + .01 if i and L[i - 1]["oe"] <= x["o"] + .005 else 0.0)
    b = min(x["oe"] + PAD1, L[i + 1]["o"] if i + 1 < len(L) else ctx["total"])
    base = bili._src(ctx["spans"], a, b)
    while len(base) > 1 and base[0][2] - base[0][1] <= x["o"] - a + .005:      # 多留的剛好碰到隔壁片段會閃一下
        base.pop(0)
    while len(base) > 1 and base[-1][2] - base[-1][1] <= b - x["oe"] + .005:
        base.pop()
    return {"i": i, "o": x["o"], "text": x["text"], "base": base, "words": _within(ws, base)}


def sentences(ctx, parts, ws, it=None):
    """片段 → 一句一句。cur 是現在用到的範圍，words 是整句的字"""
    L, spans, segs = ctx["lines"], ctx["spans"], []
    for c, s, e in parts:
        o = ST.out_time(spans, c, s + .001)
        cut = [(None, s, e)]
        if it and it.get("cut") and (RL.ranges([[c, s, e]], it.get("mute")) or not _within(ws, [[c, s, e]])):      # 只要畫面的鏡頭，不是哪一句話
            o = None
        if o is not None:
            o -= .001
            at = [x for x in L if o + .08 < x["o"] < o + e - s - .13]
            pts = [s] + [s + x["o"] - o for x in at] + [e]
            cut = []
            for a, b in zip(pts, pts[1:]):
                m = o + (a + b) / 2 - s
                k = min(range(len(L)), key=lambda i: 0 if L[i]["o"] <= m <= L[i]["oe"] else min(abs(L[i]["o"] - m), abs(L[i]["oe"] - m)))
                cut.append((k, round(a, 3), round(b, 3)))
        for k, a, b in cut:
            if segs and segs[-1]["k"] == k and k is not None or segs and b - a < .1:
                segs[-1]["cur"].append([c, a, b])
            else:
                segs.append({"k": k, "cur": [[c, a, b]]})
    out = []
    for g in segs:
        if g["k"] is None and it and it.get("cut") and ((m := bool(RL.ranges(g["cur"], it.get("mute")))) or not _within(ws, g["cur"])):
            out.append({"i": None, "text": "", "base": g["cur"], "words": [], "cur": g["cur"], "shot": True, "mute": m})
        elif g["k"] is None:                                   # 這段後來在長片被剪掉了，精華照樣留著
            w = _within(ws, g["cur"])
            out.append({"i": None, "text": "".join(x[3] for x in w), "base": g["cur"], "words": w, "cur": g["cur"]})
        else:
            out.append({**_line(ctx, g["k"], ws), "cur": g["cur"]})
    return out


def subs(ctx, parts, fix=None, it=None):
    """這幾段的字幕，跟輸出用同一套規則 → [{s, e, text}]（精華的時間）"""
    import subtitles as SB
    kind = "short" if not ctx.get("wide") else "long"
    ch = SB.apply_overrides(SB.chunks(copy.deepcopy(ctx["phrases"]), ctx["job"], (SB.style_for(kind) or {}).get("max_chars_per_line", 16), parts, SB.breaks(ctx["work"]) if ctx["vertical"] or ctx.get("wide") else None), ctx["work"])
    out = []
    for x in ch:
        o = x["o"] if x.get("o") is not None else ST.out_time(parts, x["c"], x["s"])
        if o is None or x.get("hide"):
            continue
        e = x.get("oe") or o + x["e"] - x["s"]
        out.append({"s": round(o, 3), "e": round(e, 3), "org": x["text"], "text": (fix or {}).get(x["text"], x["text"])})
    if it and it.get("cut"):                                 # 跟 finish.py 一樣：靜音的鏡頭放自己寫的字
        q = RL.ranges(parts, it.get("mute"))
        out = [x for x in out if not any(a - .05 <= x["s"] < b - .05 for a, b in q)]
        out += [{"s": round(x["o"], 3), "e": round(x["oe"], 3), "org": x["text"], "text": (fix or {}).get(x["text"], x["text"]), "hl": x["hl"]} for x in RL.texts(it, parts)]
    out.sort(key=lambda x: x["s"])
    for a, b in zip(out, out[1:]):
        a["e"] = min(a["e"], b["s"])
    return out


def face_xs(ctx, parts):
    """每段裁切的水平位置 [[秒數, 位置], …]，跟輸出用同一份"""
    return [[[0, .5]]] * len(parts) if ctx.get("wide") or ctx["vertical"] else RL.track(ctx["work"], ctx["clips"], parts)


def calc(job_path, wide, parts, fix=None, rid=None, mute=None):
    """片段改過之後：字幕、每段裁切的位置"""
    ctx = ST.context(job_path)
    ctx["wide"] = wide
    parts = _parts(ctx, parts)
    it = next((x for x in RL._items(ctx["work"]) if x["id"] == rid), None)
    if it and it.get("cut") and isinstance(mute, list):
        it = {**it, "mute": _parts(ctx, mute)}
    return {"subs": subs(ctx, parts, fix, it), "xs": face_xs(ctx, parts), "parts": parts}


def _names(it, R):
    """舊的清單沒有記名稱：照順序對回計畫裡的名稱"""
    al, pl = it["gfx"], {str(g.get("name")): g for g in R["plan"].get("gfx") or []}
    if all(g.get("name") for g in al):
        return al
    import hashlib
    left, out = [n for n in pl if n in R["html"]], []
    for g in al:
        f, sec = os.path.basename(g["file"]), min(RL.HOLD, g["e"] - g["s"])
        n = next((n for n in left for k in (1.0, 2.0) if f"g_{hashlib.md5(f'{RL._page(R, n)}|{sec:.2f}|{k}'.encode()).hexdigest()[:10]}.webm" == f), None)
        n = n or next((n for n in left if (pl[n].get("kind") == "full") == bool(g["full"])), None) or (left[0] if left else None)
        if n:
            left.remove(n)
            out.append({**g, "name": n, "snd": next((x["p"] for x in it.get("sfx") or [] if abs(x["t"] - g["s"]) < .02), None)})
    return out


def open_(job_path, rid):
    ctx = ST.context(job_path)
    work = ctx["work"]
    it, R = _get(work, rid)
    if "name" not in (it["gfx"] or [{"name": 1}])[0]:
        it = {**it, "gfx": _names(it, R)}
    it = RL.tidy_item(work, it, ctx["phrases"])
    ctx["wide"] = wide = bool(it.get("wide"))
    ws = _words(ctx)
    S = sentences(ctx, it["parts"], ws, it)
    gz = RL._gaze(ctx, lambda m: None) if os.path.exists(os.path.join(work, "reel_face.json")) else {}
    d = os.path.join(RL.rdir(work, rid), "pic")
    vids = R.get("vids") or {}
    return {"id": rid, "title": it["title"], "wide": wide, "W": 1920 if wide else 1080, "H": 1080 if wide else 1920, "max": (R.get("style") or {}).get("len", [0, RL.MAX - RL.CTA])[1] + RL.CTA, "cut": bool(it.get("cut")), "secs": [round(c["duration"], 2) for c in ctx["clips"]], "zoomed": it.get("zoom") or [], "cta": RL.CTA, "file": bool(it.get("file")),
            "sents": S, "lines": [_line(ctx, i, ws) for i in range(len(ctx["lines"]))], "away": [i for i, v in gz.items() if v < .15],
            "gfx": [{"name": g["name"], "full": bool(g["full"]), "s": g["s"], "e": g["e"], "snd": g.get("snd")} for g in _names(it, R)],
            "clips": [{"v": next((k for k, x in vids.items() if x[0] == c["path"]), None), "ss": c["ss"], "s": c["s"], "e": c["e"]} for c in it.get("clips") or []],
            "vids": {k: {"n": os.path.basename(x[0]), "sec": x[2], "ss": x[1]} for k, x in vids.items() if os.path.exists(x[0])},
            "html": {n: clean(h) for n, h in R["html"].items()}, "css": clean(R["css"]), "pics": sorted(os.listdir(d), key=lambda n: (n == "cover.jpg", len(n), n)) if os.path.isdir(d) else [],
            "bgm": it.get("bgm") or "", "bgm_vol": it.get("bgm_vol") or ("mid" if ST.settings(work)["bgm_vol"] == "low" else ST.settings(work)["bgm_vol"]), "say": R["plan"].get("say") or "",
            "subs": subs(ctx, it["parts"], it.get("fix"), it), "fix": it.get("fix") or {}, "xs": face_xs(ctx, it["parts"]),
            "zoom": ST.PUNCH["strong"][1], "slide": RL.SLIDE}


def clean(h):
    """只留畫面：跟 eyes.safe_html 同一套規則，但不加外框"""
    import eyes
    b = eyes.safe_html(h, 1, 1)
    return b[b.index("<body>") + 6:b.rindex("</body>")]


def _parts(ctx, ps):
    out = []
    for x in ps or []:
        c, s, e = int(x[0]), float(x[1]), float(x[2])
        if not 0 <= c < len(ctx["clips"]):
            continue
        s, e = max(0.0, s), min(e, ctx["clips"][c]["duration"])
        if e - s < .04:
            continue
        if out and out[-1][0] == c and abs(out[-1][2] - s) < .012:      # 接得起來就不要切開，少一個接點
            out[-1][2] = round(e, 3)
        else:
            out.append([c, round(s, 3), round(e, 3)])
    return out


def save(job_path, rid, b):
    """存編輯的結果，不拍畫面"""
    ctx = ST.context(job_path)
    work = ctx["work"]
    it, R = _get(work, rid)
    op = os.path.join(RL.rdir(work, rid), "orig.json")
    if not os.path.exists(op):                               # 第一次改之前的樣子，給「還原成原本的」用
        ST._write(op, {"it": it, "R": R})
    parts = _parts(ctx, b.get("parts"))
    sec = sum(e - s for _, s, e in parts)
    if sec < 3:
        raise RuntimeError("至少要留 3 秒的內容")
    for n, h in (b.get("html") or {}).items():
        if re.fullmatch(r"[\w\-]{1,24}", n) and len(h) < 200_000:
            R["html"][n] = clean(h)
    gs = []
    for g in sorted(b.get("gfx") or [], key=lambda g: float(g["s"])):
        s, e = max(0.0, float(g["s"])), min(sec, float(g["e"]))
        if gs:
            s = max(s, gs[-1]["e"])
        if g.get("name") in R["html"] and g["name"] != "cta" and e - s >= .3:
            gs.append({"name": g["name"], "full": bool(g.get("full")), "s": round(s, 3), "e": round(e, 3), "snd": g.get("snd") or None, "file": ""})
    vids = R.get("vids") or {}
    cl = []
    for c in b.get("clips") or []:
        v = vids.get(str(c.get("v")))
        s, e = max(0.0, float(c["s"])), min(sec, float(c["e"]))
        if v and e - s > .2:
            cl.append({"path": v[0], "ss": max(0.0, float(c.get("ss") or 0)), "s": round(s, 3), "e": round(e, 3)})
    old = {(g.get("name"), g["s"], g["e"]): g["file"] for g in it["gfx"]}
    for g in gs:
        g["file"] = old.get((g["name"], g["s"], g["e"]), "")
    R["plan"]["say"] = str(b.get("say") or "")[:60]
    ws = _words(ctx)
    text = " ".join("".join(w[3] for w in _within(ws, [p])) for p in parts)
    fix = {str(k)[:60]: str(v)[:60] for k, v in (b.get("fix") or {}).items() if k != v}
    vol = b.get("bgm_vol") if b.get("bgm_vol") in ST.BGM_LUFS else "mid"
    title = re.sub(r'[\\/:*?"<>|\r\n]', "", str(b.get("title") or "")).strip()[:20] or it["title"]
    new = {**it, "title": title, "parts": parts, "gfx": gs, "clips": cl, "sfx": [{"t": g["s"], "p": g["snd"]} for g in gs if g["snd"]], "bgm": str(b.get("bgm") or ""), "bgm_vol": vol, "fix": fix,
           "dur": round(sec + RL.CTA, 1), "text": text[:600], "c0": parts[0][0], "s0": parts[0][1], "c1": parts[-1][0], "e1": parts[-1][2], "edited": True, "fresh": False}
    if it.get("cut") and isinstance(b.get("mute"), list):
        new["mute"] = _parts(ctx, b["mute"])
    sync(ctx, new, R)
    RL._store(RL.rdir(work, rid), {k: v for k, v in R.items() if k != "vids"}, vids)
    RL._put(work, new)
    return {"ok": True, "dur": new["dur"]}


def add_pic(job_path, rid, data):
    """使用者自己選的圖 → pic\\u1.png、u2.jpg…"""
    import io
    from PIL import Image, ImageOps
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    _get(work, rid)
    d = os.path.join(RL.rdir(work, rid), "pic")
    os.makedirs(d, exist_ok=True)
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
    im.thumbnail((2000, 2000))
    k = 1 + max([int(m.group(1)) for f in os.listdir(d) if (m := re.match(r"u(\d+)\.", f))] or [0])
    n = f"u{k}." + ("png" if im.mode == "RGBA" else "jpg")
    im.save(os.path.join(d, n), quality=92)
    return n


def thumb(work, c, t):
    """這一格的小圖（用剪輯器的工作檔，很快）→ jpg"""
    import subprocess
    t = round(max(0.0, t) * 5) / 5
    d = os.path.join(work, "reels", "_th")
    f = os.path.join(d, f"{c}_{t:.1f}.jpg")
    if not os.path.exists(f):
        os.makedirs(d, exist_ok=True)
        off = ST._read(os.path.join(work, "proxy.json"), {}).get("offsets") or [0]
        if not 0 <= c < len(off):
            raise RuntimeError("沒有這一支")
        subprocess.run([ST.FF, "-y", "-v", "error", "-ss", f"{off[c] + t:.2f}", "-i", os.path.join(work, "proxy.mp4"), "-frames:v", "1", "-vf", "scale=-2:120", f], stdin=subprocess.DEVNULL, timeout=20, creationflags=RL.NOWIN)
    return f


def orig(job_path, rid):
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    it, _ = _get(work, rid)
    o = ST._read(os.path.join(RL.rdir(work, rid), "orig.json"), None)
    if not o:
        raise RuntimeError("這支還沒有改過")
    ST._write(os.path.join(RL.rdir(work, rid), "plan.json"), o["R"])
    RL._put(work, {**o["it"], **{k: it[k] for k in ("file", "qc", "done") if k in it}, "edited": True, "fresh": False, "fix": o["it"].get("fix") or {}})      # 畫面檔可能被蓋過，輸出時再確認一次
    return {"ok": True}


def sync(ctx, it, R):
    """手動改過的片段和時間 → 計畫裡的行號，給 Claude 看。刪掉的字記在 R["trim"]（行號 → 留下的範圍）"""
    S, cut = sentences(ctx, it["parts"], _words(ctx), it), bool(it.get("cut"))
    parts, trim, at, w = [], {}, 0.0, []
    for x in S:
        d = sum(e - s for _, s, e in x["cur"])
        if x["i"] is not None:
            n = x["i"] + 1
            if parts and isinstance(parts[-1], list) and parts[-1][1] == n - 1:
                parts[-1][1] = n
            else:
                parts.append([n, n])
            if sum(e - s for _, s, e in x["base"]) - d > .2:
                trim[str(n)] = x["cur"]
        elif cut:                                            # 直接挑的鏡頭
            parts += [{"clip": c + 1, "s": round(s, 2), "e": round(e, 2), **({"mute": 1} if RL.ranges([[c, s, e]], it.get("mute")) else {}), **({"zoom": 1} if RL.zooms([[c, s, e]], it.get("zoom")) else {})} for c, s, e in x["cur"]]
        if x["i"] is not None:
            w.append((n, at, at + d, re.sub(r"\s", "", ctx["lines"][x["i"]]["text"])))
        at += d
    p = R["plan"]
    was = {str(g.get("name")): g for g in p.get("gfx") or []}
    gx = []
    for g in _names(it, R):
        if cut:
            gx.append({**{k: v for k, v in was.get(g["name"], {}).items() if k not in ("part", "in", "out", "from", "to", "on")}, "name": g["name"], "kind": "full" if g["full"] else "over", "at": [round(g["s"], 2), round(g["e"], 2)]})
            continue
        a = next((x for x in w if x[1] - .02 <= g["s"] < x[2]), None)
        b = next((x for x in w if x[1] < g["e"] - .02 <= x[2] + .02), None)
        if not a:
            continue
        f = (g["s"] - a[1]) / max(.1, a[2] - a[1])
        k = round(f * len(a[3]))
        gx.append({**was.get(g["name"], {}), "name": g["name"], "kind": "full" if g["full"] else "over", "from": a[0], "on": a[3][k:k + 4] if g["s"] - a[1] > .25 and k < len(a[3]) else "", "to": (b or a)[0]})
    R["plan"] = {**p, "title": it["title"], "parts": parts, "gfx": gx}
    if cut:
        vids = {x[0]: k for k, x in (R.get("vids") or {}).items()}
        R["plan"]["texts"] = [{"at": [round(x["o"], 2), round(x["oe"] + .1, 2)], "t": x["text"], "hl": x["hl"]} for x in RL.texts(it, it["parts"])]
        R["plan"]["clips"] = [{"v": vids[c["path"]], "at": [c["s"], c["e"]]} for c in it.get("clips") or [] if c["path"] in vids]
    R["trim"] = trim
    return R


def ready(work, it, k, say):
    """輸出前（finish.py）：手動改過的畫面重拍，拍過的不重拍。沒改過的原樣傳回"""
    if not it.get("edited") and all(os.path.exists(g["file"]) for g in it["gfx"]):
        return it
    _, R = _get(work, it["id"])
    d, wide = RL.rdir(work, it["id"]), bool(it.get("wide"))
    W, H = (1920, 1080) if wide else (1080, 1920)
    gs = [dict(g) for g in _names(it, R)]
    cta = RL.film(R, gs, d, W, H, k, say)
    snd = None
    n = RL._num(R["plan"].get("cta_snd"))
    if n:
        import claude_pack as CP
        al = CP.snd_list(work, [])
        snd = ST.sound_path(ST.library_root(), al[n - 1]["p"]) if n <= len(al) else None
    it = {**it, "gfx": gs, "cta": RL._mux(cta, RL._voice(R["plan"].get("say"), d, say), snd, d)}
    RL._put(work, {"id": it["id"], "gfx": gs, "cta": it["cta"]})
    return it
