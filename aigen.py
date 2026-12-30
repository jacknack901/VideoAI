"""把本機 AI 工具接進一個影片專案：產生的圖片、影片、配樂、動畫、配音都從這裡排隊製作。

work/ai/list.json     產生過的圖片和影片（還沒放進影片的草稿）
work/voice.json       配音：換掉口誤的那幾句（replace）和旁白（over）
VideoAI/ai_music/     AI 配樂，所有專案共用
"""
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import traceback

import ai_tools as T
import assets as AS
import hyper
import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
FF = shutil.which("ffmpeg") or "ffmpeg"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
JOBS, Q, LOCK = [], queue.Queue(), threading.RLock()
CTX = {}
_id = [int(time.time() * 1000)]


def new_id():
    with LOCK:
        _id[0] = max(_id[0] + 1, int(time.time() * 1000))
        return f"{_id[0]:x}"


def setup(proj, job_path, after_image=lambda: None, root=""):
    CTX.update(root=root or CTX.get("root", ""), proj=proj, work=os.path.join(proj, "work"), job=job_path, after=after_image)
    if not CTX.get("t"):
        CTX["t"] = threading.Thread(target=worker, daemon=True)
        CTX["t"].start()


def adir():
    d = os.path.join(CTX["work"], "ai")
    os.makedirs(d, exist_ok=True)
    return d


def gallery():
    return [x for x in ST._read(os.path.join(adir(), "list.json"), []) if os.path.exists(os.path.join(adir(), x["file"]))]


def add_item(it):
    with LOCK:
        ST._write(os.path.join(adir(), "list.json"), ([it] + gallery())[:120])


def voice_data():
    return ST._read(os.path.join(CTX["work"], "voice.json"), {"patches": []})


def save_voice(d):
    ST._write(os.path.join(CTX["work"], "voice.json"), d)


# ------------------------------------------------------------------ 排隊
def worker():
    while True:
        j = Q.get()
        if j["state"] != "wait":
            continue
        j.update(state="run", msg="準備中…", t0=time.time())
        try:
            j["result"] = FN[j["kind"]](j, j["p"], lambda m: j.update(msg=m)) or {}
            j.update(state="done", msg="完成")
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, (RuntimeError, ValueError)):
                traceback.print_exc()
            j.update(state="cancel" if j.get("stop") else "err", msg="" if j.get("stop") else (str(e)[:400] or type(e).__name__))


NAME = {"own": "切原片", "image": "圖片", "video": "影片", "music": "配樂", "anim": "動畫", "anim_edit": "動畫", "clone": "聲音樣本", "say": "配音"}


def push(kind, p):
    if kind not in FN:
        raise ValueError("不認識的工作")
    j = {"id": new_id(), "kind": kind, "name": NAME.get(kind, "工作"), "p": p, "state": "wait", "msg": "排隊中", "result": None}
    with LOCK:
        JOBS.append(j)
        del JOBS[:-40]
    Q.put(j)
    return j["id"]


def jobs():
    return [{k: v for k, v in j.items() if k in ("id", "kind", "name", "state", "msg", "result")} | {"sec": round(time.time() - j["t0"]) if j.get("t0") and j["state"] == "run" else 0} for j in JOBS]


def cancel(i):
    for j in JOBS:
        if j["id"] == i:
            j["stop"] = True
            if j["state"] == "wait":
                j["state"] = "cancel"


def dismiss():
    with LOCK:
        JOBS[:] = [j for j in JOBS if j["state"] in ("run", "wait")]


# ------------------------------------------------------------------ 產生
def do_image(j, p, say):
    i = new_id()
    data = T.make_image(p["prompt"], p.get("size", "wide"), p.get("style", "none"), progress=say, cancelled=lambda: j.get("stop"))
    f = f"img_{i}.png"
    with open(os.path.join(adir(), f), "wb") as h:
        h.write(data)
    add_item({"id": i, "kind": "image", "file": f, "prompt": p["prompt"][:300], "size": p.get("size", "wide"), "style": p.get("style", "none"), "time": time.time()})
    return {"id": i}


def image_path(ref):
    """'ai:<id>' 產生的圖，或素材的 key"""
    if not ref:
        return None
    if ref.startswith("ai:"):
        it = next((x for x in gallery() if x["id"] == ref[3:]), None)
        return os.path.join(adir(), it["file"]) if it else None
    a = ST._read(os.path.join(CTX["work"], "assets.json"), {}).get(ref)
    return a["path"] if a and a.get("type") == "image" and os.path.exists(a["path"]) else None


def do_video(j, p, say):
    src = image_path(p.get("image"))
    if p.get("image") and not src:
        raise ValueError("找不到這張圖片")
    if not src and not p.get("prompt", "").strip():
        raise ValueError("先選一張圖片，或寫想要的畫面")
    i = new_id()
    outs = T.make_video(p.get("prompt", ""), src, bool(p.get("vert")), float(p.get("sec") or 5), p.get("quality", "low"), progress=say, cancelled=lambda: j.get("stop"))
    n, data = next(((n, d) for n, d in outs if n.lower().endswith((".mp4", ".webm", ".mov"))), outs[0])
    f = f"vid_{i}{os.path.splitext(n)[1].lower()}"
    with open(os.path.join(adir(), f), "wb") as h:
        h.write(data)
    add_item({"id": i, "kind": "video", "file": f, "prompt": (p.get("prompt") or "圖片動起來")[:300], "size": "tall" if p.get("vert") else "wide", "time": time.time()})
    return {"id": i}


def do_music(j, p, say):
    data = T.make_music(p.get("mood", ""), p.get("extra", ""), float(p.get("sec") or 60), p.get("lyrics", ""), progress=say, cancelled=lambda: j.get("stop"))
    os.makedirs(ST.AI_MUSIC, exist_ok=True)
    nm = re.sub(r'[\\/:*?"<>|\s]+', "_", (p.get("name") or p.get("mood") or "配樂").strip())[:24]
    f = f"{nm}_{time.strftime('%m%d_%H%M%S')}.mp3"
    with open(os.path.join(ST.AI_MUSIC, f), "wb") as h:
        h.write(data)
    return {"p": ST.AI_PRE + f}


def unique(d, name, ext):
    name = re.sub(r'[\\/:*?"<>|\n\r\t]+', "_", name).strip(" ._")[:30] or "AI"
    p, k = os.path.join(d, name + ext), 2
    while os.path.exists(p):
        p, k = os.path.join(d, f"{name}_{k}{ext}"), k + 1
    return p


def place(key, pos, **kw):
    pp = os.path.join(CTX["work"], "placements.json")
    with LOCK:
        pls = [x for x in ST._read(pp, []) if x["key"] != key]
        pls.append({"key": key, "how": "手動", "source": "manual", **{k: pos[k] for k in ("c", "t", "pid") if pos.get(k) is not None}, **kw})
        ST._write(pp, pls)


def patch_asset(key, **kw):
    cp = os.path.join(CTX["work"], "assets.json")
    with LOCK:
        c = ST._read(cp, {})
        c[key].update(kw)
        ST._write(cp, c)
    return c[key]


def use(i, pos, title=""):
    """把產生的圖片或影片變成專案素材，並放在指定位置"""
    it = next((x for x in gallery() if x["id"] == i), None)
    if not it:
        raise ValueError("找不到這個檔案")
    dst = unique(AS.asset_dir(CTX["proj"]), "AI_" + (title or it["prompt"])[:20], os.path.splitext(it["file"])[1])
    shutil.copy(os.path.join(adir(), it["file"]), dst)
    vid, obj = it["kind"] == "video", it.get("size") == "object"
    a = AS.add_file(CTX["proj"], dst, (title or it["prompt"])[:24], "broll" if vid else "other")
    if not vid and not obj:
        patch_asset(a["key"], keep_bg=True)
    if pos.get("c") is not None:
        place(a["key"], pos, mode="pip" if obj else "full", dur=round(min(8, a.get("dur") or 4), 1))
    if obj:
        CTX["after"]()
    return a["key"]


def delete(i):
    with LOCK:
        it = next((x for x in gallery() if x["id"] == i), None)
        if it:
            os.remove(os.path.join(adir(), it["file"]))
            ST._write(os.path.join(adir(), "list.json"), [x for x in gallery() if x["id"] != i])


# ------------------------------------------------------------------ 動畫（HyperFrames）
def vertical():
    import frame
    return frame.tall(ST._read(os.path.join(CTX["work"], "clips.json"), [{}]), work=CTX["work"])


def hf_make(kind, p, sec):
    cmd = T.hyper_cmd()
    if not cmd:
        raise RuntimeError("HyperFrames 還沒有安裝")
    c = ST._read(os.path.join(CTX["work"], "clips.json"), [{}])[0]
    side, fps = ST.out_size(None, c)
    k = 1.0 if kind == "confetti" else 2.0 if side >= 2000 else 1.5 if min(c.get("w") or 0, c.get("h") or 0) > 1500 else 1.0      # 4K 要算大張才清楚
    d = os.path.join(CTX["work"], "motion")
    os.makedirs(d, exist_ok=True)
    fp = hyper.render(cmd, kind, p, sec, os.path.join(d, f"hf_{kind}_{new_id()}.webm"), k, 60 if fps >= 50 else 30)
    first = next((str(p.get(a) or "") for a, _, _ in hyper.T[kind][3] if p.get(a)), "")
    a = AS.add_file(CTX["proj"], fp, f"{hyper.T[kind][0]} {first}"[:24], "broll")
    patch_asset(a["key"], motion=True, alpha=True, hf={"kind": kind, "p": hyper.clean(kind, p), "sec": sec})
    return a["key"]


def do_anim(j, p, say):
    say("製作動畫中…")
    kind, sec = p["kind"], round(max(1.0, min(20.0, float(p.get("sec") or 3))), 1)
    key = hf_make(kind, p["p"], sec)
    x, y, w = hyper.T[kind][5 if vertical() else 4]
    hs = p.get("hide_sub")
    place(key, p, mode="pip", dur=sec, x=x, y=y, w=w, **({"hide_sub": {"c": int(hs["c"]), "s": float(hs["s"]), "e": float(hs["e"])}} if hs else {}))
    return {"key": key}


def do_anim_edit(j, p, say):
    """改字或改長度：重做一段，位置和動畫設定照舊"""
    say("更新動畫中…")
    a = ST._read(os.path.join(CTX["work"], "assets.json"), {}).get(p["key"])
    if not a or not a.get("hf"):
        raise ValueError("找不到這個動畫")
    h = a["hf"]
    sec = round(max(1.0, min(20.0, float(p.get("sec") or h["sec"]))), 1)
    key = hf_make(h["kind"], {**h["p"], **(p.get("p") or {})}, sec)
    pp = os.path.join(CTX["work"], "placements.json")
    with LOCK:
        pls = [x for x in ST._read(pp, []) if x["key"] != key]
        for x in pls:
            if x["key"] == p["key"]:
                x.update(key=key, dur=sec)
        ST._write(pp, pls)
    return {"key": key, "old": p["key"]}


# ------------------------------------------------------------------ 聲音
def run(*a, soft=False):
    """soft：優先順序放低（切 4K 很吃電，有的電腦滿載會當機）"""
    r = subprocess.run([FF, "-y", "-v", "error", *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN | (0x4000 if soft and os.name == "nt" else 0))
    if r.returncode:
        raise RuntimeError("聲音處理失敗：" + r.stderr.strip()[-200:])


def pcm(path, ss=None, t=None):
    import numpy as np
    a = [FF, "-v", "error", *(["-ss", f"{ss:.3f}"] if ss is not None else []), *(["-t", f"{t:.3f}"] if t else []), "-i", path, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    return np.frombuffer(subprocess.run(a, capture_output=True, creationflags=NOWIN).stdout, np.int16).astype("float32") / 32768


def loud(x):
    """說話那幾格的平均音量（不算停頓）"""
    import numpy as np
    n = len(x) // 320
    if not n:
        return 0.0
    r = np.sqrt((x[:n * 320].reshape(n, 320) ** 2).mean(1))
    r = r[r >= max(1e-4, r.max() * .2)]
    return float(np.sqrt((r ** 2).mean())) if len(r) else 0.0


def words():
    """改正錯字之後的逐字稿，一個字一格（含剪掉的）"""
    ctx = ST.context(CTX["job"])
    out = []
    for p in ctx["phrases"]:
        for w, k in zip(p["words"], p.get("wkeep") or [True] * len(p["words"])):
            out.append({"c": p["c"], "s": w["s"], "e": w["e"], "t": w["t"], "p": w.get("p", 1), "keep": p["status"] != "drop" and p["status"] != "D" and bool(k)})
    out.sort(key=lambda w: (w["c"], w["s"]))
    return out, ctx["clips"]


def samples(at=None, lo=7.0, hi=13.0):
    """找適合當聲音樣本的片段：連續、沒有長停頓、沒被剪掉、辨識有把握。at=(c,t) 時從那裡開始取"""
    ws, _ = words()
    best = []
    for i, a in enumerate(ws):
        if not a["keep"] or (at and (a["c"] != at[0] or a["e"] < at[1])):
            continue
        j, gap, pr = i, 0.0, 0.0
        while j < len(ws) and ws[j]["c"] == a["c"] and (at or ws[j]["keep"]) and ws[j]["e"] - a["s"] <= hi:
            if j > i:
                g = ws[j]["s"] - ws[j - 1]["e"]
                if g > (1.5 if at else .7):
                    break
                gap += max(0, g)
            pr += ws[j]["p"]
            j += 1
        if j == i:
            continue
        d = ws[j - 1]["e"] - a["s"]
        if d < (3 if at else lo):
            if at:
                raise ValueError("這裡說話不夠長，換一個地方")
            continue
        text = "".join(w["t"] for w in ws[i:j]).strip()
        best.append((pr / (j - i) - gap / d * .8 - (.15 if re.search(r"[0-9A-Za-z]", text) else 0) - (.1 if d < 9 else 0), a["c"], a["s"], ws[j - 1]["e"], text))
        if at:
            break
    if not best:
        raise ValueError("找不到夠長、夠乾淨的說話片段，請改用「從播放頭取樣」")
    best.sort(key=lambda x: -x[0])
    out = []
    for b in best:
        if all(b[1] != o["c"] or b[3] < o["s"] or b[2] > o["e"] for o in out):
            out.append({"c": b[1], "s": round(b[2], 2), "e": round(b[3], 2), "text": b[4]})
        if len(out) >= 5:
            break
    return out


def cut_ref(c, s, e, out):
    clips = ST._read(os.path.join(CTX["work"], "clips.json"), [])
    run("-ss", f"{max(0, s - .08):.3f}", "-t", f"{e - s + .2:.3f}", "-i", clips[c]["path"], "-vn", "-ac", "1", "-ar", "24000", "-af", "highpass=f=70,loudnorm=I=-20:TP=-2", out)


def do_clone(j, p, say):
    if not p.get("ok"):
        raise ValueError("要先確認這是你自己的聲音，或本人已經同意")
    say("擷取聲音樣本…")
    d = os.path.join(CTX["work"], "voice")
    os.makedirs(d, exist_ok=True)
    ref = os.path.join(d, f"ref_{new_id()}.wav")
    cut_ref(int(p["c"]), float(p["s"]), float(p["e"]), ref)
    say("建立聲音…")
    vid = T.voice_clone(p.get("name") or "我的聲音", ref, p["text"])
    set_voice(vid)
    return {"voice": vid}


def brand():
    return ST._read(CTX["job"], {}).get("brand") or "_"


def set_voice(vid):
    c = T._read(T.CONF, {})
    c.setdefault("voices", {})[brand()] = vid
    T._write(T.CONF, c)


def cur_voice(ids):
    v = T._read(T.CONF, {}).get("voices", {}).get(brand())
    return v if v in ids else None


def bounds(c, s, e):
    """要換掉的範圍：往外多吃一點點，但不碰到前後的字"""
    ws, clips = words()
    ws = [w for w in ws if w["c"] == c]
    a = max([w["e"] for w in ws if (w["s"] + w["e"]) / 2 < s] or [0.0])
    b = min([w["s"] for w in ws if (w["s"] + w["e"]) / 2 > e] or [clips[c]["duration"]])
    return max(0.0, s - min(.08, max(0, s - a) / 2)), min(clips[c]["duration"], e + min(.10, max(0, b - e) / 2))


def pieces(spans, c, s, e):
    """這段原始聲音在成品裡出現的時間範圍"""
    out, acc = [], 0.0
    for sc, a, b in spans:
        x, y = max(a, s), min(b, e)
        if sc == c and y - x > .01:
            out.append((acc + x - a, acc + y - a))
        acc += b - a
    return out


def do_say(j, p, say):
    st = T.voice_state()
    if not st["up"]:
        raise RuntimeError("VoiceStudio 沒有開")
    if not st["engine"]:
        raise RuntimeError("VoiceStudio 裡還沒有可以用的聲音引擎，請先在它的 Model Catalogue 安裝一個")
    vo = p.get("voice") or cur_voice(T.voice_profiles())
    if not vo:
        raise RuntimeError("還沒有建立聲音，請先按「建立我的聲音」")
    text, c = p["text"].strip(), int(p["c"])
    if not text:
        raise ValueError("沒有文字")
    d = os.path.join(CTX["work"], "voice")
    os.makedirs(d, exist_ok=True)
    i = p.get("id") or new_id()
    raw, out = os.path.join(d, f"raw_{i}.wav"), os.path.join(d, f"say_{i}_{new_id()}.wav")
    it = {"id": i, "mode": p.get("mode", "replace"), "c": c, "text": text, "voice": vo, "engine": st["engine"]}
    clips = ST._read(os.path.join(CTX["work"], "clips.json"), [])
    if it["mode"] == "replace":
        s, e = (float(p["s"]), float(p["e"])) if p.get("exact") else bounds(c, float(p["s"]), float(p["e"]))
        sp = pieces(ST.context(CTX["job"])["spans"], c, s, e)
        hole = sum(b - a for a, b in sp) or e - s
        it.update(s=round(s, 3), e=round(e, 3))
    else:
        hole = None
        it.update(t=round(float(p["t"]), 2), vol=1.0)
    say("產生聲音中（第一次要載入模型，會比較久）…")
    T.free_ollama()
    T.voice_say(text, vo, st["engine"], raw, sec=hole - .1 if hole else None, seed=int(p["seed"]) if p.get("seed") else None)
    if j.get("stop"):
        raise RuntimeError("已取消")
    say("對齊長度和音量…")
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse"
    mid = os.path.join(d, f"mid_{i}.wav")
    run("-i", raw, "-af", trim, "-ac", "1", "-ar", "48000", mid)
    L, warn, rate = AS.dur(mid), "", 1.0
    if L < .08:
        raise RuntimeError("產生的聲音是空的，請再試一次")
    if hole:
        rate = max(.85, min(1.3, L / hole))
        if L / rate > hole + .12:
            warn = f"新的聲音比原本長 {L / rate - hole:.1f} 秒，會蓋到後面一點。可以把字改短，或連下一句一起重講。"
        a = loud(pcm(clips[c]["path"], it["s"], it["e"] - it["s"]))
    else:
        a = 0
        m = [x for x in range(0, int(clips[c]["duration"]), max(1, int(clips[c]["duration"] // 8)))]
        lv = sorted(loud(pcm(clips[c]["path"], x, 1.5)) for x in m)
        a = lv[len(lv) * 2 // 3] if lv else 0
    g = max(.25, min(4.0, a / max(1e-4, loud(pcm(mid))))) if a > .003 else 1.0
    run("-i", mid, "-af", (f"atempo={rate:.4f}," if abs(rate - 1) > .01 else "") + f"volume={g:.3f},alimiter=limit=0.95:level=false,afade=t=in:d=0.01", "-ac", "1", "-ar", "48000", out)
    for f in (raw, mid):
        os.remove(f)
    it.update(file=os.path.basename(out), dur=round(AS.dur(out), 3), warn=warn)
    with LOCK:
        v = voice_data()
        v["patches"] = [x for x in v["patches"] if x["id"] != i and not (it["mode"] == "replace" and x["mode"] == "replace" and x["c"] == c and x["s"] < it["e"] - .05 and x["e"] > it["s"] + .05)] + [it]
        save_voice(v)
    return {"id": i, "warn": warn}


def voice_set(patches):
    """復原、刪除、調整：整份清單換掉（檔名只能是這個專案自己的）"""
    ok = [x for x in patches if re.fullmatch(r"say_[0-9a-z_]+\.wav", x.get("file", ""))]
    with LOCK:
        save_voice({**voice_data(), "patches": ok})


def do_own(j, p, say):
    """從這支影片的原檔切幾秒出來（原畫質，拿去做特效合成）；p = {c, s, e, name}，存在 work\\ai，不動原檔"""
    import frame
    c = ST._read(os.path.join(CTX["work"], "clips.json"), [])[int(p["c"])]
    s, e = max(0.0, float(p["s"])), min(c["duration"], float(p["e"]))
    if not 0.1 < e - s <= 60:
        raise ValueError("片段長度要在 60 秒以內")
    say("從原檔切片段…")
    out = unique(adir(), "own_" + (p.get("name") or new_id()), ".mp4")
    tmp = os.path.join(adir(), "_切到一半_" + os.path.basename(out))       # 切完才換名：電腦中途當掉也不會留下打不開的檔案
    run("-threads", "2", "-ss", f"{s:.3f}", "-i", c["path"], "-t", f"{e - s:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", "setsar=1" + frame.hdr(c) + ",format=yuv420p",
        "-filter_threads", "2", "-c:v", "libx264", "-preset", "fast", "-threads", "4", "-crf", "12", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", tmp, soft=True)
    os.replace(tmp, out)
    return {"file": os.path.basename(out)}


FN = {"image": do_image,"own": do_own,  "video": do_video, "music": do_music, "anim": do_anim, "anim_edit": do_anim_edit, "clone": do_clone, "say": do_say}


# ------------------------------------------------------------------ 輸出成品時用
def voice_filters(work, spans, src, nxt, extra=()):
    """配音 → (ffmpeg 輸入, 濾鏡, 最後的標籤, 用了幾段)。src：主體聲音的標籤"""
    inputs, fc, labs, gates, n = [], [], [], [], 0
    total = sum(b - a for _, a, b in spans)
    for p in ST._read(os.path.join(work, "voice.json"), {"patches": []})["patches"]:
        fp = os.path.join(work, "voice", p["file"])
        if not os.path.exists(fp):
            continue
        rate = 1.0
        if p["mode"] == "replace":
            sp = pieces(spans, p["c"], p["s"], p["e"])
            if not sp or sum(b - a for a, b in sp) < min(.15, (p["e"] - p["s"]) * .5):
                continue
            o = min(a for a, _ in sp)
            rate = max(1.0, min(1.35, p["dur"] / max(.1, max(b for _, b in sp) - o)))          # 後來又把這句剪短了 → 跟著變快
            gates += [(a, b, 0.0) for a, b in sp]
        else:
            o = ST.mark_time(spans, p["c"], p["t"])
            if o is None:
                continue
            gates.append((o, min(total, o + p["dur"]), float(p.get("duck", .15))))
        inputs += ["-i", fp]
        ms = int(o * 1000)
        fc.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,{f'atempo={rate:.4f},' if rate > 1.01 else ''}volume={float(p.get('vol', 1)):.2f},adelay={ms}|{ms}[vo{n}]")
        labs.append(f"[vo{n}]")
        nxt, n = nxt + 1, n + 1
    for o, d, fp, vol, duck in extra:                       # 蓋在畫面上的影片開了原音：(開始, 秒數, 檔案, 音量, 我的聲音剩多少)
        inputs += ["-t", f"{d:.3f}", "-i", fp]
        ms = int(o * 1000)
        fc.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,volume={ST.level(fp, -23.0, d=d, top=12.0)}dB,{ST.LIMIT},volume={vol:.2f},afade=t=out:st={max(0, d - .1):.3f}:d=0.1,adelay={ms}|{ms}[vo{n}]")
        labs.append(f"[vo{n}]")
        nxt, n = nxt + 1, n + 1
        if duck < .99:
            gates.append((o, min(total, o + d), duck))
    if not n:
        return [], [], src, 0
    ex = "*".join(f"(1-{1 - g:.2f}*clip((t-{a - .02:.3f})/0.02,0,1)*clip(({b + .02:.3f}-t)/0.02,0,1))" for a, b, g in gates) or "1"
    fc.append(f"{src}aresample=48000,aformat=channel_layouts=stereo,asetnsamples=n=240,volume='{ex}':eval=frame[vobase]")
    fc.append(f"[vobase]{''.join(labs)}amix=inputs={n + 1}:duration=first:normalize=0[vomix]")
    return inputs, fc, "[vomix]", n
