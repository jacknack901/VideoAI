# -*- coding: utf-8 -*-
"""輸出 B 站版影片（finish.py --bili）：同一份剪輯，只換畫面上的字和拿掉導流的東西。原版的成品不動。
- 字幕、字卡、動畫的字換成簡體。只換字、不換詞：字幕要跟講的一樣（講「影片」不能變成「视频」）
- 角落的帳號、有二維碼的結尾卡、IG 圖片先不放。要不要放依品牌記在 config\\bili.json（True 是照樣放）
- 圖片和影片素材裡面本來就有的字換不掉"""
import hashlib
import json
import os
import re

import cover
import studio as ST

CONF = os.path.join(ST.BASE, "config", "bili.json")
FONT, FAMILY = "NotoSansSC-Black.ttf", "Noto Sans SC Black"      # 饅頭黑體缺簡體字。這個字型的字級算法和饅頭黑體一樣，大小不會變
TALK = re.compile(r"(?<![a-z])(?:ig|line|fb|qr\s*code)(?![a-z])|instagram|臉書|粉專|賣場|官網|網址|社群|蝦皮|私訊|掃碼|掃描|加\s*賴|連結", re.I)


def begin():
    """之後畫的字都用簡體字型"""
    zh("測試")
    if hasattr(cover.sc, "bad"):
        raise RuntimeError("簡體轉換工具沒有裝好，請在工作台按一次更新")
    cover.LOC.sc = "c"


def on():
    return getattr(cover.LOC, "sc", 0) == "c"


def zh(t):
    return cover.chars(t)


# ------------------------------------------------------------------ 要不要放
def _marks(work):
    seen = {}
    for m in ST._read(os.path.join(work, "marks.json"), []):
        if m.get("kind") == "image" and m.get("file") and re.search(r"(?<![a-z])(ig|fb|line|qr|yt)(?![a-z])|instagram|facebook|youtube|tiktok|帳號|社群", f"{m['file']} {m.get('label') or ''}", re.I):
            seen["m:" + m["file"]] = m.get("label") or "帳號圖片"
    return seen


def choices(name, work, kind, brand=None):
    """這支影片會用到、可能導流的東西 → [{id, n, why, keep}]"""
    import fixed
    b = brand if brand is not None else fixed.bread(name) or {}
    say = (ST._read(CONF, {}) or {}).get(name or "_", {})
    out = []
    for x in fixed.active(name, work, kind, b):
        logo = x["id"] == "logo" or "logo" in x["name"].lower()
        out.append({"id": "f:" + x["id"], "n": f"角落的{x['name']}", "keep": logo})
    e = (b.get("endcard") or {}).get(kind)
    if name and e and os.path.exists(os.path.join(fixed.bdir(name), e)):
        out.append({"id": "end", "n": "結尾卡", "keep": False})
    out += [{"id": k, "n": f"「{n}」圖片", "keep": False} for k, n in _marks(work).items()]
    for x in out:
        x["keep"] = bool(say.get(x["id"], x["keep"]))
    return out


def keep(name, i, v):
    al = ST._read(CONF, {}) or {}
    al.setdefault(name or "_", {})[str(i)[:120]] = bool(v)
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    ST._write(CONF, al)


def state(job_path):
    """輸出視窗要的：會拿掉什麼、講話有沒有提到帳號或賣場"""
    import music
    ctx = ST.context(job_path)
    talk = [{"c": s["c"], "t": s["t"], "o": s["o"], "w": "、".join(dict.fromkeys(m.group(0) for m in TALK.finditer(s["text"])))} for s in music.sentences(ctx) if TALK.search(s["text"])]
    return {"items": choices(ctx["job"].get("brand"), ctx["work"], ctx["kind"]), "talk": talk[:8]}


# ------------------------------------------------------------------ 動畫裡的字
def motion(a, work, say=print):
    """動畫素材 → 簡體版的檔案。做過的留著，沒有字要換就用原本的"""
    p = a["path"]
    if not (a.get("hf") or a.get("html") or a.get("mo")):
        return p
    d = os.path.join(work, "motion", "bili")
    try:
        if a.get("hf"):
            import ai_tools
            import hyper
            h = a["hf"]
            q = {k: v if k == "color" else zh(v) for k, v in h["p"].items()}
            if h["kind"] == "confetti" or q == h["p"] and all(str(v).strip() for v in q.values()):
                return p
            cmd = ai_tools.hyper_cmd()
            if not cmd:
                raise RuntimeError("動畫工具沒有裝")
            out = _name(d, p, q)
            if not os.path.exists(out):
                say(f"  動畫換成簡體：{next((v for k, v in q.items() if k != 'color' and v), h['kind'])}")
                w, fps = _probe(p)
                hyper.render(cmd, h["kind"], q, h["sec"], out, w / hyper.T[h["kind"]][1][0], 60 if fps > 45 else 30, sc=True)
            return out
        if a.get("mo"):
            import motion as MO
            m = a["mo"]
            f = [zh(x) for x in m["f"]]
            out = _name(d, p, f)
            if not os.path.exists(out):
                say(f"  動畫換成簡體：{f[1] if len(f) > 1 else f[0]}")
                os.makedirs(d, exist_ok=True)
                MO.make(m["k"], f, *m["size"], m["sec"], out)
            return out
        import eyes
        with open(a["html"], encoding="utf-8") as fh:
            src = fh.read()
        new = zh(src)
        if new == src:
            return p
        out = _name(d, p, new)
        if not os.path.exists(out):
            say(f"  動畫換成簡體：{a.get('user_title') or a.get('title') or ''}")
            os.makedirs(d, exist_ok=True)
            w, fps, h, sec = _probe(p, True)
            k = 2.0 if max(w, h) > 2000 else 1.0
            tmp = out[:-5] + "_t.webm"
            eyes.film(new, round(w / k), round(h / k), sec, tmp, ST.FF, round(fps), k, sc=True)
            os.replace(tmp, out)
        return out
    except Exception as e:  # noqa: BLE001
        say(f"  （有一段動畫的字還是繁體：{e}）")
        return p


def _name(d, p, x):
    return os.path.join(d, hashlib.md5((p + json.dumps(x, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()[:14] + os.path.splitext(p)[1])


def _probe(p, full=False):
    import subprocess
    o = json.loads(subprocess.run([ST.FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", p], capture_output=True, text=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout)
    s = o["streams"][0]
    n, m = map(float, s["r_frame_rate"].split("/"))
    return (s["width"], n / m, s["height"], float(o["format"]["duration"])) if full else (s["width"], n / m)
