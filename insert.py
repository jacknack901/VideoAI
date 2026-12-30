"""插入片段：迷因、動畫、圖片。插進去（主影片停住，播完再繼續）或蓋在畫面上（可以開原音）。

來源：自己找（檔案、貼上、網址、迷因庫、專案素材）或 AI 處理（讀前後幾句，提 3 個點子，使用者選了才放）。
插進去的存成 marks.json 的 kind=insert；蓋上去的存成 placements.json。
"""
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import ai_tools as T
import aigen as G
import assets as AS
import hyper
import studio as ST
import vcut

EXT = AS.IMG | AS.VID
NOWIN = G.NOWIN
ANIM = {"title": "text,sub", "badge": "text,sub", "bubble": "name,text", "confetti": "text", "price": "label,value,note", "vs": "left,lnote,right,rnote"}


def lib_dir():
    return os.path.join(G.CTX["root"], "迷因")


def library():
    out = []
    for r, _, fs in os.walk(lib_dir()):
        for f in fs:
            if os.path.splitext(f)[1].lower() in EXT:
                p = os.path.join(r, f)
                out.append({"f": os.path.relpath(p, lib_dir()).replace("\\", "/"), "n": os.path.splitext(f)[0], "v": os.path.splitext(f)[1].lower() in AS.VID, "m": os.path.getmtime(p)})
    return sorted(out, key=lambda x: -x["m"])


def lib_path(f):
    p = os.path.realpath(os.path.join(lib_dir(), f))
    if not p.startswith(os.path.realpath(lib_dir()) + os.sep) or not os.path.isfile(p):
        raise ValueError("迷因庫裡找不到這個檔案")
    return p


# ------------------------------------------------------------------ 從網路拿
def _public(u):
    h = urllib.parse.urlparse(u)
    if h.scheme not in ("http", "https") or not h.hostname:
        raise ValueError("這不是網址")
    if not urllib.request.getproxies().get(h.scheme):
        for a in socket.getaddrinfo(h.hostname, None):
            if not ipaddress.ip_address(a[4][0].split("%")[0]).is_global:
                raise ValueError("這個網址不能下載")


def fetch(u, say=lambda m: None, depth=0):
    """圖片／影片的直接網址，或有附影片的網頁（GIPHY 等）→ 存成暫存檔"""
    u = u.strip()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
    u = q.get("imgurl", [u])[0]
    if re.search(r"(youtube\.com|youtu\.be|tiktok\.com|instagram\.com|facebook\.com|bilibili\.com)", u):
        raise ValueError("這個網站不能直接下載影片。請自己存成檔案，再拖進來選片段。")
    _public(u)
    say("下載中…")
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%~")
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "video/mp4,image/*,text/html;q=0.8,*/*;q=0.5"}), timeout=30)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("下載不到這個網址。請把它存成檔案，再拖進來。") from e
    with r:
        ct = r.headers.get("Content-Type", "").split(";")[0].lower()
        if ct.startswith("text/html"):
            if depth:
                raise RuntimeError("這個網頁裡找不到可以下載的影片或圖片")
            t = r.read(3_000_000).decode("utf-8", "replace")
            for k in ("og:video:secure_url", "og:video:url", "og:video", "twitter:player:stream", "og:image"):
                for tag in re.findall(r"<meta[^>]+>", t):
                    if re.search(rf"""(?:property|name)=["']{re.escape(k)}["']""", tag):
                        m = re.search(r"""content=["']([^"']+)""", tag)
                        if m and (k == "og:image" or re.search(r"\.(mp4|webm|mov|gif)", m.group(1))):
                            import html
                            return fetch(urllib.parse.urljoin(u, html.unescape(m.group(1))), say, 1)
            raise RuntimeError("這個網頁裡找不到可以下載的影片或圖片。請把它存成檔案，再拖進來。")
        ext = {"video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov", "image/gif": ".gif", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(ct) or os.path.splitext(urllib.parse.urlparse(u).path)[1].lower()
        if ext not in EXT:
            raise RuntimeError("這個網址不是圖片或影片")
        out, n = os.path.join(G.adir(), f"dl_{G.new_id()}{ext}"), 0
        with open(out, "wb") as f:
            for b in iter(lambda: r.read(1 << 20), b""):
                n += len(b)
                if n > 300_000_000:
                    f.close()
                    os.remove(out)
                    raise RuntimeError("檔案太大（超過 300 MB）")
                f.write(b)
    return out


def normal(p):
    """會動的 GIF 轉成影片；檔案壞掉就在這裡擋下來"""
    ext = os.path.splitext(p)[1].lower()
    if ext == ".gif":
        out = p[:-4] + f"_{G.new_id()}.mp4"
        G.run("-i", p, "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "18", out)
        return out
    if ext in AS.VID:
        if AS.dur(p) <= 0:
            raise ValueError("這個影片打不開")
    else:
        from PIL import Image
        try:
            Image.open(p).verify()
        except Exception as e:  # noqa: BLE001
            raise ValueError("這張圖片打不開") from e
    return p


def whole_len(d, cap=None):
    """影片放進去的秒數。cap=None 是整支放"""
    d = max(.5, int(float(d) * 10 + 1e-6) / 10)                  # 往下取，結尾才不會多一格定格
    return min(cap, d) if cap else d


def do_fetch(j, p, say):
    """先把網址的檔案抓下來，影片比較長時讓使用者決定整支放還是選片段"""
    path = fetch(p["url"], say)
    if os.path.splitext(path)[1].lower() == ".gif":              # 沒有動的 GIF 也照影片處理
        g, path = path, normal(path)
        if os.path.exists(g):
            os.remove(g)
    ext, name = os.path.splitext(path)[1].lower(), urllib.parse.unquote(os.path.splitext(os.path.basename(urllib.parse.urlparse(p["url"]).path))[0])[:24]
    f = f"up_{G.new_id()}{ext}"
    for k in range(20):                                          # 防毒軟體剛好在掃描時會被鎖住，等一下再試
        try:
            os.replace(path, os.path.join(G.adir(), f))
            break
        except PermissionError:
            if k == 19:
                raise
            time.sleep(.5)
    vid = ext in AS.VID
    return {"f": f, "name": name or "網路素材", "video": vid, "dur": round(AS.dur(os.path.join(G.adir(), f)), 2) if vid else 0}


# ------------------------------------------------------------------ 放進影片
def do_insert(j, p, say):
    src, title, tmp, kw, key = p["src"], (p.get("title") or "").strip(), None, {}, None
    ty = src["type"]
    if ty == "url":
        path = tmp = fetch(src["url"], say)
        title = title or urllib.parse.unquote(os.path.splitext(os.path.basename(urllib.parse.urlparse(src["url"]).path))[0])[:24]
    elif ty == "file":
        if not re.fullmatch(r"up_[0-9a-f]+\.\w+", src["f"]):
            raise ValueError("檔案不對")
        path = tmp = os.path.join(G.adir(), src["f"])
    elif ty == "lib":
        path = lib_path(src["f"])
        title = title or os.path.splitext(os.path.basename(path))[0]
    elif ty == "seg":                                            # 從長影片選出來的片段
        import pick
        path, nm = pick.for_insert(j, p, say)
        tmp, title = path, title or nm
    elif ty == "asset":
        a = ST._read(os.path.join(G.CTX["work"], "assets.json"), {}).get(src["key"])
        if not a:
            raise ValueError("找不到這個素材")
        path, title = a["path"], title or a.get("user_title") or a["title"]
        used = any(x["key"] == src["key"] and x.get("source") != "removed" for x in ST._read(os.path.join(G.CTX["work"], "placements.json"), []))
        if p["mode"] == "insert" or not used:
            key = src["key"]
    elif ty == "image":
        i = G.do_image(j, {"prompt": src["prompt"], "size": "tall" if G.vertical() else "wide", "style": src.get("style", "none")}, say)["id"]
        path = G.image_path("ai:" + i)
        title = title or src["prompt"][:20]
    elif ty == "anim":
        say("製作動畫中…")
        kind = src["kind"] if src.get("kind") in ANIM else "title"
        q = {k: str(v)[:60] for k, v in (src.get("p") or {}).items()}
        if T.hyper_cmd():
            key = G.hf_make(kind, q, 3.0)
            kw = {"dur": 3.0}
        else:                                                    # 還沒裝 HyperFrames：先用大字卡代替
            import finish
            txt = next((q[k] for k in ("text", "value", "left", "label") if q.get(k)), "")[:16]
            path = tmp = os.path.join(G.adir(), f"card_{G.new_id()}.png")
            finish.text_card_png(txt, "c_yg", 1920, 1080, False, path, 1.6)
            title, kw = txt, {"dur": 2.0}
    else:
        raise ValueError("沒有這種來源")
    if j.get("stop"):
        raise RuntimeError("已取消")
    if not key:
        say("放進影片…")
        path = normal(path)
        ext = os.path.splitext(path)[1].lower()
        if p.get("keep") and ty in ("url", "file") and not (ext in AS.VID and AS.dur(path) > 60):   # 存進迷因庫，下一支影片也能用（1 分鐘以上的不存，太占空間）
            os.makedirs(lib_dir(), exist_ok=True)
            shutil.copy(path, G.unique(lib_dir(), title or "迷因", ext))
        dst = G.unique(AS.asset_dir(G.CTX["proj"]), title or "插入", ext)
        (shutil.move if tmp else shutil.copy)(path, dst)         # 暫存檔直接搬過去，長影片不用再複製一次
        a = AS.add_file(G.CTX["proj"], dst, title or "插入", "broll" if ext in AS.VID else "other")
        key = a["key"]
        G.patch_asset(key, keep_bg=True)
        for x in {tmp, path} if tmp else ():
            if x and os.path.exists(x):
                os.remove(x)
    a = ST._read(os.path.join(G.CTX["work"], "assets.json"), {})[key]
    vid = a["type"] == "video"
    dur = kw.get("dur") or (whole_len(a.get("dur") or 3, None if p.get("whole") else 120.0 if ty == "seg" else 6.0) if vid else 2.0)
    if p["mode"] == "cover":
        box = {}
        if a.get("alpha"):
            x, y, w = hyper.T[a["hf"]["kind"]][5 if G.vertical() else 4]
            box = {"x": x, "y": y, "w": w}
        G.place(key, p, mode="pip" if a.get("alpha") else "full", dur=dur, **({"vol": 1.0, "duck": .15} if vid and not a.get("alpha") else {}), **box)
        return {"key": key, "mode": "cover"}
    m = {"id": "in" + G.new_id(), "kind": "insert", "c": int(p["c"]), "t": round(float(p["t"]), 2), "key": key, "dur": dur, "ss": 0, "vol": 1.0, "label": title or a["title"], "video": vid, "alpha": bool(a.get("alpha"))}
    fx = ST.find_sfx(G.CTX["sounds"](), p["feel"]) if p.get("feel") in ST.FEEL and G.CTX.get("sounds") else None
    if fx:
        m["sfx"] = fx
    return {"mark": m, "mode": "insert"}


# ------------------------------------------------------------------ 幫我處理：看前後幾句，提點子
PROMPT = """你是台灣 YouTube 搞笑剪輯師。影片在【這裡】要插入 1~3 秒的笑點或反應畫面。看前後文，提 3 個不同的點子，要接得上前一句、好笑或加強情緒，文字用台灣口語、每欄 12 字內，數字只能用影片講過的。
點子有三種：
{{"type":"lib","n":迷因庫編號,"why":"15字內"}}{nolib}
{{"type":"anim","kind":"種類","p":{{欄位}},"feel":"音效","why":"15字內"}}　種類與欄位：title(text,sub) badge(text,sub) bubble(name,text) confetti(text) price(label,value,note) vs(left,lnote,right,rnote)　音效：money surprise win fail question point
{{"type":"image","prompt":"要畫的畫面，50字內，不要出現真實人物或知名角色","feel":"音效","why":"15字內"}}
另外給 2 個上網找迷因圖或影片的搜尋字。只輸出 JSON：{{"ideas":[...],"search":["",""]}}
{want}{lib}
前後文：
{ctx}"""


def do_ideas(j, p, say):
    import claude_call as CC
    ctx = ST.context(G.CTX["job"])
    o = ST.mark_time(ctx["spans"], int(p["c"]), float(p["t"])) or 0
    L = ctx["lines"]
    k = next((i for i, x in enumerate(L) if x["o"] >= o - .3), len(L))
    txt = "\n".join([x["text"] for x in L[max(0, k - 7):k]] + ["【這裡】"] + [x["text"] for x in L[k:k + 2]])
    lib = library()[:80]
    pr = PROMPT.format(nolib="" if lib else "（迷因庫是空的，不要用這種）", want=f"使用者想要：{p['say'].strip()[:200]}\n" if (p.get("say") or "").strip() else "",
                       lib="迷因庫：" + "；".join(f"{i + 1} {x['n'][:24]}" for i, x in enumerate(lib)) if lib else "", ctx=txt)
    d, by, note = None, "", ""
    import brain
    brain.need()
    if brain.only():
        say("Claude 想點子中…")
        try:
            out, _ = CC.call(pr, "插入點子")
            m = re.search(r"\{.*\}", out, re.S)
            import json
            d, by = json.loads(m.group(0)) if m else None, "Claude"
        except Exception as e:  # noqa: BLE001
            raise brain.NoClaude("Claude 沒有完成：" + str(e)[:160]) from e
    elif ST.ai_ok():
        say("本機 AI 想點子中…")
        try:
            d, by = ST.ask_json(pr), "AI"
        except Exception as e:  # noqa: BLE001
            note = note or str(e)[:120]
    ideas = [c for c in (check(x, lib, txt) for x in ST.as_list(d or {}, "ideas")) if c][:4]
    if not ideas and brain.only():
        raise brain.NoClaude("Claude 這次給的點子不能用，請再按一次")
    if not ideas:                                                # 都沒有 AI：用規則，至少有東西可以選
        prev = next((x["text"] for x in reversed(L[:k])), "")
        hit = next(((f, m.group(0)) for f, rx in ST.RULES if (m := rx.search(prev))), ("surprise", re.sub(r"[，。！？,.!?\s]", "", prev)[-8:]))
        ideas, by = [{"type": "anim", "kind": x, "p": {"text": hit[1][:10], "sub": ""}, "feel": hit[0], "why": "用前一句的重點"} for x in ("badge", "title", "confetti")], "規則"
    se = [str(s)[:30] for s in (d or {}).get("search", []) if s][:3] if isinstance(d, dict) else []
    return {"ideas": ideas, "search": se, "by": by, "note": note}


def check(x, lib, said):
    f, w = x.get("feel") if x.get("feel") in ST.FEEL else None, str(x.get("why") or "")[:30]
    if x.get("type") == "lib":
        n = int(x["n"]) - 1 if str(x.get("n", "")).isdigit() else -1
        return {"type": "lib", "f": lib[n]["f"], "n": lib[n]["n"], "v": lib[n]["v"], "why": w} if 0 <= n < len(lib) else None
    if x.get("type") == "image" and x.get("prompt"):
        return {"type": "image", "prompt": str(x["prompt"])[:200], "feel": f, "why": w}
    if x.get("type") == "anim" and x.get("kind") in ANIM and isinstance(x.get("p"), dict):
        p = {k: str(x["p"].get(k) or "")[:20] for k in ANIM[x["kind"]].split(",")}
        nums = re.findall(r"\d+", " ".join(p.values()).replace(",", ""))
        if not any(p.values()) or any(n not in said.replace(",", "") for n in nums):
            return None
        return {"type": "anim", "kind": x["kind"], "p": p, "feel": f, "why": w}
    return None


G.FN.update(insert=do_insert, ideas=do_ideas, ins_fetch=do_fetch)
G.NAME.update(ins_fetch="下載")
G.NAME.update(insert="插入片段", ideas="點子")
vcut.register(G)


# ------------------------------------------------------------------ 輸出成品時用
def render_clip(m, a, body, at, W, H, fps, root, out):
    """插入的那段先做成跟成品一樣大的影片：定格畫面模糊當底，素材放中間。body：[(片段, 秒數)]。跟上次一樣就不重做"""
    d, ss, vol, vid, alpha = max(.3, float(m.get("dur") or 2)), float(m.get("ss") or 0), float(m.get("vol", 1)), a["type"] == "video", bool(a.get("alpha"))
    cutv = bool(a.get("cutv"))                    # 去背過的影片：畫面透明，但一樣有原音、可以選從第幾秒開始
    import finish as F
    w0, h0 = F.media_size(a["path"])
    at = max(0, min(at, sum(x for _, x in body) - .2) - .04)
    for seg, x in body:                                      # 底圖在哪一個片段
        if at < x or seg == body[-1][0]:
            break
        at -= x
    at = max(0, min(at, x - .1))
    fx = ST.sound_path(root, m["sfx"]) if m.get("sfx") else None
    st = lambda f: (f, os.path.getsize(f), int(os.path.getmtime(f))) if f and os.path.exists(f) else f  # noqa: E731
    if fx and os.path.exists(fx):
        import sfx as FX
        fx = FX.get(fx)["file"]
    key = hashlib.md5(repr((3, d, ss, vol, a["type"], alpha, cutv, st(a["path"]), st(seg), round(at, 3), W, H, fps, st(fx))).encode()).hexdigest()
    if os.path.exists(out) and ST._read(out + ".json", {}).get("k") == key:
        return out
    inp = ["-ss", f"{at:.3f}", "-i", seg]
    if cutv:
        inp += ["-c:v", "libvpx-vp9", "-ss", f"{ss:.3f}", "-t", f"{d:.3f}", "-i", a["path"]]
    elif alpha:
        inp += ["-c:v", "libvpx-vp9", "-i", a["path"]]
    elif vid:
        inp += ["-ss", f"{ss:.3f}", "-t", f"{d:.3f}", "-i", a["path"]]
    else:
        inp += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.3f}", "-i", a["path"]]
    fc = [f"[0:v]trim=end_frame=1,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},scale={W // 8}:-2,gblur=sigma=5,scale={W}:{H},eq=brightness=-0.18,setsar=1,format=yuv420p,"
          f"loop=loop=-1:size=1:start=0,setpts=N/{fps}/TB,fps={fps},trim=duration={d:.3f}[bg]"]
    ar, AR = w0 / max(1, h0), W / H
    png = False                                   # 真的有透明的圖才縮小置中
    if not vid:
        from PIL import Image
        im = Image.open(a["path"])
        png = (im.mode in ("RGBA", "LA") or "transparency" in im.info) and im.convert("RGBA").getchannel("A").getextrema()[0] < 250
    if not alpha and not cutv and not png and .86 < ar / AR < 1.16:
        size = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    else:
        k = .9 if alpha or cutv or png else 1
        size = f"scale={int(W * k)}:{int(H * k)}:force_original_aspect_ratio=decrease"
    pop = ",scale=w='max(2,trunc(iw*(0.6+0.4*min(1,t/0.14))/2)*2)':h=-2:eval=frame" if not vid else ""
    fc.append(f"[1:v]setpts=PTS-STARTPTS,fps={fps},{size},setsar=1,format=yuva420p{pop},tpad=stop_mode=clone:stop_duration={d:.2f},trim=duration={d:.3f}[fg]")
    fc.append(f"[bg][fg]overlay=x='(W-w)/2':y='(H-h)/2':eval=frame:shortest=0,trim=duration={d:.3f},format=yuv420p[v]")
    labs, n = [], 2
    if vid and not alpha and vol > 0 and F.has_audio(a["path"]):
        fc.append(f"[1:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,volume={ST.level(a['path'], -17.0, ss=ss, d=d, top=12.0)}dB,{ST.LIMIT},volume={vol:.2f},afade=t=out:st={max(0, d - .08):.3f}:d=0.08[am]")
        labs.append("[am]")
    if fx and os.path.exists(fx):
        inp += ["-i", fx]
        fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume={.7 * vol:.2f}[ax]")
        labs.append("[ax]")
    fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{d:.3f}[as]")
    fc.append(f"[as]{''.join(labs)}amix=inputs={len(labs) + 1}:duration=first:normalize=0,atrim=0:{d:.3f}[a]")
    import roughcut as R
    go = lambda enc: G.run(*inp, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{d:.3f}", *enc, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", out)  # noqa: E731
    soft = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16"]
    enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "17", "-b:v", "0"] if R.hw()["use"] == "nvenc" else soft
    try:
        go(enc)
    except RuntimeError:
        if enc is soft:
            raise
        go(soft)
    ST._write(out + ".json", {"k": key})
    return out


def clips_for(work, spans, body, W, H, fps, root, say=print, full=True, skip=(), over=None):
    """→ [(成品時間, 檔案, 秒數, 標記)]"""
    cache, out, jobs = vcut.live_all(ST._read(os.path.join(work, "assets.json"), {}), work), [], []
    for i, m in enumerate(x for x in ST._read(os.path.join(work, "marks.json"), []) if x.get("kind") == "insert" and x.get("key") not in skip):
        t, a = sum(e - s for _, s, e in spans) if m.get("end") else ST.mark_time(spans, m["c"], m["t"]), cache.get(m.get("key"))      # end：品牌的結尾畫面，永遠在最後
        if t is None and full:                                   # 插入點被剪掉了：跟剪輯器一樣，接在後面第一個留下的地方，沒有就放最後
            acc, best = 0.0, None
            for sc, s0, e0 in spans:
                if (sc, s0) >= (m["c"], m["t"]) and (best is None or (sc, s0) < best[0]):
                    best = ((sc, s0), acc)
                acc += e0 - s0
            t = best[1] if best else acc
        if t is None or not a or not os.path.exists(a["path"]):
            say(f"  插入片段「{m.get('label', '')}」略過（{'放在被剪掉的地方' if t is None else '找不到檔案'}）")
            continue
        if (over or {}).get(m.get("id")):                        # 開頭預告：輸出用的那一份（有美顏、調色）
            a = {**a, "path": over[m["id"]]}
        jobs.append((t, m, a, os.path.join(work, f"_ins{i}.mp4")))
    with ThreadPoolExecutor(3) as ex:                                              # 同時做 3 個
        for (t, m, a, _), f in zip(jobs, ex.map(lambda j: render_clip(j[1], j[2], body, j[0], W, H, fps, root, j[3]), jobs)):
            out.append((t, f, float(m.get("dur") or 2), m))
    return sorted(out, key=lambda x: (round(x[0], 2), x[3].get("o") or 0))          # o：插在同一個位置時的先後
