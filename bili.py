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
TALK = re.compile(r"(?<![a-z])(?:ig|line|fb|qr\s*code)(?![a-z])|instagram|tiktok|抖音|臉書|粉專|賣場|官網|官方網站|網站|網址|社群|蝦皮|私訊|掃碼|掃描|加\s*賴|連結|下單", re.I)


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
    ctx = ST.context(job_path)
    L, d = ctx["lines"], ST._read(os.path.join(ctx["work"], "bili.json"), {})
    cut, talk = skips(ctx["work"]), []
    if "ads" in d:                                               # Claude 找過的。存的是原片時間，之後再剪也對得上
        for x in d["ads"]:
            ls = [y for y in L if any(y["ac"] == c and s - .1 <= y["at"] < e - .05 for c, s, e in x["r"])]
            if ls:
                talk.append({**_talk(ls), "r": x["r"], "why": x["why"]})
    else:
        runs = []
        for x in L:                                              # 一口氣講完的算一段
            if x["st"] or not runs:
                runs.append([])
            runs[-1].append(x)
        for i, g in enumerate(runs):
            t = "".join(x["text"] for x in g)
            if TALK.search(t):
                talk.append({**_talk(g), "r": _src(ctx["spans"], g[0]["o"], runs[i + 1][0]["o"] if i + 1 < len(runs) else ctx["total"]), "why": "、".join(dict.fromkeys(m.group(0) for m in TALK.finditer(t)))})
    gone = drops(ctx["work"])
    clips = [{**x, "keep": x["id"][2:] not in gone} for x in _clips(ctx)]
    for x in talk:
        x["off"] = bool(x["r"]) and all(any(c == q[0] and s <= q[1] + .05 and e >= q[2] - .05 for c, s, e in cut) for q in x["r"])
    return {"items": choices(ctx["job"].get("brand"), ctx["work"], ctx["kind"]), "clips": clips, "talk": talk[:12], "ai": "ads" in d}


def drops(work):
    """B 站版不放的插入片段和影片素材（素材代號），記在 work\\bili.json"""
    return set(ST._read(os.path.join(work, "bili.json"), {}).get("drop", []))


def drop(work, key, v):
    p = os.path.join(work, "bili.json")
    s = drops(work)
    (s.discard if v else s.add)(str(key))
    ST._write(p, {**ST._read(p, {}), "drop": sorted(s)})


def _clips(ctx):
    al, out = ST._read(os.path.join(ctx["work"], "assets.json"), {}), {}
    ms = [m for m in ST._read(os.path.join(ctx["work"], "marks.json"), []) if m.get("kind") == "insert"]
    ms += [p for p in ST._read(os.path.join(ctx["work"], "placements.json"), []) if p.get("source") != "removed" and p.get("c") is not None]
    for m in ms:
        a = al.get(m.get("key")) or {}
        if a.get("type") != "video" or a.get("alpha") or a.get("motion") or m["key"] in out:
            continue
        o = ST.mark_time(ctx["spans"], m["c"], m["t"])
        out[m["key"]] = {"id": "k:" + m["key"], "n": a.get("user_title") or a.get("title") or a.get("file") or "影片", "c": m["c"], "t": m["t"], "o": ctx["total"] if o is None else o, "sec": round(float(m.get("dur") or 0))}
    return sorted(out.values(), key=lambda x: x["o"])


def _talk(ls):
    t = "".join(x["text"] for x in ls)
    return {"c": ls[0]["ac"], "t": ls[0]["at"], "o": ls[0]["o"], "sec": round(ls[-1]["oe"] - ls[0]["o"]), "text": t if len(t) < 64 else t[:34] + "…" + t[-26:]}


ASK = """這支影片要另外剪一個 B 站（中國大陸）版本。B 站會處罰導流：叫觀眾去站外的網站、賣場、實體店，加社群、追蹤別的平台帳號，或掃碼、私訊。
找出逐字稿裡整段都在做這件事的地方（自家店的廣告、結尾叫人追蹤 IG…），這些在 B 站版會整段剪掉。
- 從頭到尾要完整，剪掉之後前後要接得起來。前後跟主題有關的話不要一起剪；「影片就到這邊」「拜拜」這種收尾要留著。
- 只是提到商品、價格、別的店，沒有叫人去買或去加，不算。
- 沒有就給空的清單。

逐字稿（行號 時間 內容）
{text}

只輸出 ```json 區塊：[[從第幾行, 到第幾行, "10 字內的說明"], …]"""


def find(job_path, say=lambda m: None):
    """請 Claude 找出業配和導流的段落"""
    import claude_call as CC
    import music
    ctx = ST.context(job_path)
    L = ctx["lines"]
    if not L:
        raise RuntimeError("影片裡還沒有字幕")
    say("Claude 正在找導流的段落…")
    ans, use = CC.call(ASK.format(text="\n".join(f"{i + 1} {music.mmss(x['o'])} {x['text']}" for i, x in enumerate(L))), "B 站版找導流", system="你是影片剪輯師。只輸出使用者要求的 JSON，不要解釋。")
    m = re.search(r"\[.*\]", re.sub(r"```(?:json)?", "", ans), re.S)
    try:
        al = json.loads(m.group(0))
        al = [(int(a), int(b), str(w)[:20]) for a, b, w in al]
    except (AttributeError, ValueError, TypeError):
        raise RuntimeError("Claude 的回答格式不對，請再按一次") from None
    ads = []
    for a, b, w in al:
        if 1 <= a <= b <= len(L):
            r = _src(ctx["spans"], L[a - 1]["o"], L[b]["o"] if b < len(L) else ctx["total"])
            if r:
                ads.append({"r": r, "why": w})
    p = os.path.join(ctx["work"], "bili.json")
    ST._write(p, {**ST._read(p, {}), "ads": ads})
    return {"n": len(ads), "use": use}


def _src(spans, a, b):
    """成品時間 a～b → 原片的範圍 [[第幾段, 開始, 結束]]"""
    out, at = [], 0.0
    for c, s, e in spans:
        x, y = max(a, at), min(b, at + e - s)
        if y - x > .02:
            out.append([c, round(s + x - at, 3), round(s + y - at, 3)])
        at += e - s
    return out


def skips(work):
    """只有 B 站版要剪掉的範圍（原片時間），記在 work\\bili.json"""
    return [x for x in ST._read(os.path.join(work, "bili.json"), {}).get("skip", []) if len(x) == 3]


def skip(work, r, off):
    r = [[int(c), float(s), float(e)] for c, s, e in r]
    old = [x for x in skips(work) if not any(x[0] == c and x[1] < e - .02 and x[2] > s + .02 for c, s, e in r)]
    p = os.path.join(work, "bili.json")
    ST._write(p, {**ST._read(p, {}), "skip": old + (r if off else [])})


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
