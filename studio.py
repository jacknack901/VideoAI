"""AI 製作：分鏡總覽、AI 導演、一句話指揮、畫面風格、人聲處理、背景音樂、精華短片、成品檢查。
功能概念參考 OpenMontage 的製作流程（分鏡確認 → 製作 → 成品自我檢查）；程式是為 VideoAI 重新寫的，
判斷用規則和 AI（brain.py：登入 Claude 就是 Opus 5.6，沒有才用本機的）。

work/studio.json      設定（畫面風格、人聲、配樂、推近）
work/director.json    AI 導演的建議（你按「採用」才會放進影片）
work/shorts.json      精華短片清單
work/qc.json          成品檢查結果
"""
import copy
import json
import os
import re
import shutil
import subprocess
import threading
import time

import color

BASE = os.path.dirname(os.path.abspath(__file__))
FF = shutil.which("ffmpeg") or "ffmpeg"
FP = shutil.which("ffprobe") or "ffprobe"

AI_MUSIC, AI_PRE = os.path.join(BASE, "ai_music"), "AI配樂\\"          # AI 作曲的檔案放在 VideoAI 裡，所有專案共用


SETTINGS = os.path.join(BASE, "config", "settings.json")


def library_root():
    """音效、音樂、迷因放哪裡：工作台選的位置 → 設定檔裡的位置（要真的存在）→ VideoAI 裡的「素材庫」"""
    p = _read(SETTINGS, {}).get("library")
    if p:
        return p
    d = (_read(os.path.join(BASE, "config", "style_profile.json"), {}).get("audio") or {}).get("sfx_dir")
    if d and os.path.isdir(os.path.dirname(d)):
        return os.path.dirname(d)
    return os.path.join(BASE, "素材庫")


def set_library(p):
    p = os.path.abspath(p)
    for d in ("最常使用", "BGM", "迷因"):
        os.makedirs(os.path.join(p, d), exist_ok=True)
    _write(SETTINGS, {**_read(SETTINGS, {}), "library": p})
    return p


def sound_path(root, rel):
    """音效／配樂的路徑：素材庫裡的，或 AI 作曲的"""
    rel = (rel or "").replace("/", "\\")
    if rel.startswith(AI_PRE):
        return os.path.join(AI_MUSIC, os.path.basename(rel.replace("\\", "/")))
    return os.path.abspath(os.path.join(root, rel.replace("\\", os.sep)))


# ------------------------------------------------------------------ 設定
DEFAULT = {"look": "none", "voice": "none", "bgm": "", "bgm_segs": [], "bgm_vol": "mid", "bgm_skip": True, "bgm_lift": True, "bgm_mute": [], "flip": [], "punch": "off", "adj": {}, "beauty": {}}

LOOKS = {k: (v[0],) for k, v in color.LOOKS.items()}          # 風格都在 color.py
VOICES = {
    "none": ("原音", ""),
    "clear": ("人聲清晰", "highpass=f=80,afftdn=nr=8:nf=-40,equalizer=f=250:t=q:w=1.2:g=-2,equalizer=f=3400:t=q:w=1.2:g=2.5,"
                     "acompressor=threshold=-22dB:ratio=2.5:attack=8:release=140"),
    "store": ("店內吵雜降噪", "highpass=f=110,afftdn=nr=20:nf=-32,equalizer=f=3000:t=q:w=1.2:g=2,"
                       "acompressor=threshold=-22dB:ratio=3:attack=6:release=140"),
}
BGM_LUFS = {"low": ("小聲", -39), "mid": ("適中", -34), "high": ("明顯", -29)}
PUNCH = {"off": ("不要", 1.0), "light": ("輕微", 1.06), "strong": ("明顯", 1.12)}

MOODS = {
    "輕快": ["Spring in my step", "Merry Go", "Carefree", "Get Outside", "Splashing Around", "輕快"],
    "可愛": ["くるくるぽん", "ほんわか", "日曜の午後", "Cat life", "春のキッチン", "わくわく"],
    "搞笑": ["Monkeys Spinning", "Dog and pony", "If I Had a Chicken", "Payday", "追いかけっこ"],
    "神秘": ["Sneaky Snitch", "秘密行動", "偷偷摸摸", "Investigations"],
    "放鬆": ["Ikson", "Airport Lounge", "昼下がり", "Recollections", "Days are long"],
    "熱血": ["Nekozilla", "Prelude", "Adventures", "Empyrean", "8-bit"],
    "高級": ["Venice beach", "Airport Lounge", "Paradise", "the opening of a book"],
}

# 情緒 → (字卡樣式, 音效檔名關鍵字)
FEEL = {
    "money": ("c_yellow", ["進場聲 1", "登 登", "叮 1", "叮"], "價格"),
    "surprise": ("c_yg", ["驚訝", "WOW", "登 登", "突然", "叮"], "驚訝"),
    "win": ("c_yg", ["答對 1", "獲勝", "完成任務", "歡呼聲 1", "叮"], "中獎"),
    "fail": ("white", ["失敗 1", "失敗音效", "啊喔", "叮"], "失敗"),
    "question": ("c_brush", ["What 音效", "嗯_", "字幕卡音效 1", "叮"], "疑問"),
    "point": ("c_white", ["字幕卡音效 1", "叮 1", "叮"], "重點"),
    "title": ("c_tag", ["咻 1", "進場聲 2", "叮"], "段落"),
}


def _read(p, d):
    try:
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else d
    except ValueError:
        return d


def _write(p, o):
    tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    for _ in range(40):
        try:
            return os.replace(tmp, p)
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, p)


def settings(work):
    s = {**DEFAULT, **_read(os.path.join(work, "studio.json"), {})}
    for k, opts in (("look", LOOKS), ("voice", VOICES), ("bgm_vol", BGM_LUFS), ("punch", PUNCH)):
        if s[k] not in opts and not (k == "look" and str(s[k]).startswith("u:") and s[k] in color.user_luts()):
            s[k] = DEFAULT[k]
    s["bgm_skip"], s["bgm_lift"] = bool(s["bgm_skip"]), bool(s["bgm_lift"])
    s["flip"] = [[int(f[0]), float(f[1]), float(f[2])] for f in s["flip"] if isinstance(f, (list, tuple)) and len(f) == 3 and f[2] > f[1]] if isinstance(s["flip"], list) else []
    s["bgm_mute"] = [m for m in s["bgm_mute"] if isinstance(m, dict) and {"id", "c", "s", "e"} <= set(m) and m["e"] > m["s"]] if isinstance(s["bgm_mute"], list) else []
    import beauty
    s["adj"], s["beauty"] = color.adj_of(s["adj"]), beauty.clean(s["beauty"])
    return s


def save_settings(work, patch):
    s = settings(work)
    if "bgm" in patch and "bgm_segs" not in patch:             # 選了整支同一首，就不用分章節的
        patch = {**patch, "bgm_segs": []}
    s.update({k: v for k, v in patch.items() if k in DEFAULT})
    _write(os.path.join(work, "studio.json"), s)
    return settings(work)


def options():
    import beauty
    return {"looks": {**{k: {"n": v[0], "c": v[1], "d": v[2]} for k, v in color.LOOKS.items()}, **{k: {"n": n, "c": "mine", "d": ""} for k, n in color.user_luts().items()}},
            "cats": color.CATS, "beauty": {k: {"n": v[0], "v": v[1]} for k, v in beauty.PRESETS.items()}, "beautyK": {k: {"n": v[0], "c": v[1], "lo": v[2]} for k, v in beauty.KEYS.items()}, "beautyC": beauty.COLORS,
            "voices": {k: v[0] for k, v in VOICES.items()},
            "bgm_vols": {k: v[0] for k, v in BGM_LUFS.items()},
            "punches": {k: {"n": v[0], "z": v[1]} for k, v in PUNCH.items()},
            "moods": list(MOODS)}


# ------------------------------------------------------------------ 影片內容（剪後時間軸）
def out_time(spans, c, t):
    acc = 0.0
    for sc, s0, e0 in spans:                                     # 先找真的包含它的：打散重排的影片，這段的開頭常常剛好是別段的結尾
        if sc == c and s0 - 1e-6 <= t < e0 - 1e-6:
            return acc + t - s0
        acc += e0 - s0
    acc = 0.0
    for sc, s0, e0 in spans:
        if sc == c and s0 - 0.08 <= t < e0 + 0.02:
            return acc + max(0.0, min(t, e0) - s0)
        acc += e0 - s0
    return None


def mark_time(spans, c, t, snap=0.8):
    """字卡／音效／素材的時間：剛好落在剪接縫裡（字頭被修掉一點）就移到緊接著的片段開頭"""
    o = out_time(spans, c, t)
    if o is not None:
        return o
    acc, best = 0.0, None
    for sc, s0, e0 in spans:
        if sc == c and 0 <= s0 - t <= snap and (best is None or s0 - t < best[0]):
            best = (s0 - t, acc)
        acc += e0 - s0
    return best[1] if best else None


def src_time(spans, o):
    """剪後時間 → (clip, 原始時間)"""
    acc = 0.0
    for c, s, e in spans:
        if o < acc + (e - s):
            return c, s + max(0.0, o - acc)
        acc += e - s
    return (spans[-1][0], spans[-1][2]) if spans else (0, 0.0)


def context(job_path, raw=False):
    import roughcut as R
    import subtitles as SB
    import proofread as PR
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    job = _read(job_path, {})
    clips = _read(os.path.join(work, "clips.json"), [])
    phrases = _read(os.path.join(work, "phrases.json"), [])
    edl = _read(os.path.join(work, "edl_final.json"), {})
    if job.get("mode") == "nocut":
        edl = {**edl, "nocut": True}
    if raw:                                                      # 照風格剪：從頭挑，不管現在剪成什麼樣子
        edl = {"nocut": True}
        for p in phrases:
            p.update(status="K", wkeep=None)
    R.apply_edl(phrases, edl)
    spans = [list(x) for x in R.final_spans(copy.deepcopy(phrases), clips, work, edl)]
    PR.apply_to_phrases(phrases, work)
    import frame
    vert = frame.tall(clips, job)
    kind = frame.kind(job, clips)
    ch = SB.chunks(phrases, job, (SB.style_for(kind) or {}).get("max_chars_per_line", 16), spans, SB.breaks(work))
    lines = []
    for x in ch:
        o = x.get("o")
        if o is None:
            o = out_time(spans, x["c"], x["s"])
        if o is None:
            continue
        oe = x.get("oe") or o + (x["e"] - x["s"])
        ac, at = src_time(spans, o + 0.02)          # 這行在成品裡真正開始的位置
        lines.append({"i": len(lines), "c": x["c"], "s": x["s"], "e": x["e"], "o": round(o, 3), "oe": round(max(oe, o + .1), 3), "text": x["text"],
                      "ac": ac, "at": round(at, 2), "st": str(x.get("w0") or "").endswith(":0")})      # 一句話的開頭
    return {"job": job, "proj": proj, "work": work, "clips": clips, "phrases": phrases, "spans": spans,
            "lines": lines, "total": sum(e - s for _, s, e in spans), "kind": kind, "vertical": vert}


# ------------------------------------------------------------------ 本機 AI
OUTPUT = os.path.join(BASE, "config", "output.json")
SIZE_ZH, FPS_ZH = {"4k": "4K", "1080": "1080p", "auto": "照品牌設定"}, {"60": "60 格", "30": "30 格", "auto": "照品牌設定"}


def out_spec():
    """輸出規格：全部影片共用。4k 是短邊 2160。沒選過就照品牌和影片類型的設定"""
    d = _read(OUTPUT, {})
    return {"size": d["size"] if d.get("size") in SIZE_ZH else "auto", "fps": d["fps"] if d.get("fps") in FPS_ZH else "auto", "calm": bool(d.get("calm")), "dir": str(d.get("dir") or "")}


def set_out_spec(b):
    d = out_spec()
    d.update({k: str(b[k]) for k in ("size", "fps") if k in b})
    if "calm" in b:
        d["calm"] = bool(b["calm"])
    if "dir" in b:
        p = os.path.abspath(str(b["dir"])) if str(b["dir"] or "").strip() else ""
        if p:                                                     # 真的寫得進去才算數，不要輸出半小時才失敗
            t = os.path.join(p, f"_videoai_{os.getpid()}.tmp")
            try:
                with open(t, "w") as f:
                    f.write("ok")
                os.remove(t)
            except OSError:
                raise ValueError("這個資料夾不能存檔，請換一個") from None
        d["dir"] = p
    _write(OUTPUT, d)
    return out_spec()


def outdir(proj):
    """成品放哪裡：選過位置就是 <那個資料夾>\\<專案名稱>（一支影片一個資料夾，同名的不會互相蓋掉）；
    沒選過，或那顆硬碟現在沒接上，就放專案裡的 output。要找以前的成品用 outdirs"""
    d = out_spec()["dir"]
    return os.path.join(d, os.path.basename(os.path.abspath(proj))) if d and os.path.isdir(d) else os.path.join(proj, "output")


def outdirs(proj):
    """可能有成品的地方：現在的位置和專案裡的 output（換位置以前做的在那裡）"""
    return list(dict.fromkeys([outdir(proj), os.path.join(proj, "output")]))


def out_size(cfg=None, clip=None):
    """→ (短邊幾像素, 一秒幾格)"""
    o, cfg, clip = out_spec(), cfg or {}, clip or {}
    s = {"4k": 2160, "1080": 1080}.get(o["size"]) or (min(cfg["canvas"]) if cfg.get("canvas") else min(clip.get("w") or 1080, clip.get("h") or 1080))
    return s, int(o["fps"]) if o["fps"] != "auto" else (cfg.get("fps") or round(clip.get("fps") or 30))


def ai_ok():
    import proofread
    return proofread.ollama_ok()


def _big():
    import proofread
    return proofread.big()


def ask_json(prompt):
    """AI 的回答 → dict / list；看不懂就回 None"""
    import proofread
    out = re.sub(r"```(?:json)?", "", proofread.ask(prompt))
    m = re.search(r"[\{\[].*[\}\]]", out, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def as_list(d, *keys):
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if isinstance(d, dict):
        for k in keys + tuple(d):
            if isinstance(d.get(k), list):
                return [x for x in d[k] if isinstance(x, dict)]
        if d:
            return [d]
    return []


# ------------------------------------------------------------------ 音效 / 配樂
def find_sfx(sounds, feel):
    names = [s["p"] for s in sounds if s.get("kind") != "BGM"]
    for kw in FEEL[feel][1]:
        for p in names:
            if kw.lower() in os.path.basename(p.replace("\\", "/")).lower():
                return p
    return None


def usable_bgm(sounds):
    """標示有版權、太短的不列"""
    return [s for s in sounds if s.get("kind") == "BGM" and not re.search(r"有版權|無法使用|連環車禍|鐘聲|尖叫", s["p"])
            and (s.get("d") is None or s["d"] >= 15)]


def bgm_for(sounds, mood):
    al = usable_bgm(sounds)
    for kw in MOODS.get(mood, []):
        for s in al:
            if kw.lower() in s["p"].lower():
                return s["p"]
    return None


# ------------------------------------------------------------------ AI 導演
NUM = r"(?:\d[\d,\.]*|[一二兩三四五六七八九十百千萬]{2,})"
MONEY = re.compile(r"(?:日幣|日圓|台幣|臺幣|美金)?(?:是|就是|大概|大約)?" + NUM + r"\s*(?:萬|千)?\s*(?:日幣|日圓|日元|台幣|臺幣|美金|美元|元|塊)")
RULES = [
    ("money", MONEY),
    ("title", re.compile(r"第[一二三四五六七八九十\d]+名|最後賞|[A-H]\s?賞")),
    ("win", re.compile(r"抽到了|中了|一抽入魂|恭喜|太幸運|拿下")),
    ("fail", re.compile(r"沒中|槓龜|失敗|可惜|找不到|太難了|又沒有")),
    ("surprise", re.compile(r"哇塞|天啊|太誇張|超誇張|居然|竟然|不敢相信|嚇到|太貴|好貴|超貴")),
    ("question", re.compile(r"(?:為什麼|怎麼|到底|有沒有|是不是|多少|這麼難).{0,14}[嗎呢?？]?$")),
]
DIRECT_PROMPT = """你是繁體中文 YouTube 影片的後製導演。下面是影片字幕，每行前面是行號。
請挑出最值得做成「大字卡」的地方：價格數字、排名、驚訝、中獎、失敗、關鍵結論、吊胃口的問題。
規則：
- text 必須直接取自那一行的字，最多 10 個字，不可以自己編內容或數字
- 每 6 行最多挑 1 個，沒有值得的就不要挑
- feel 只能是：money、surprise、win、fail、question、point、title
只輸出 JSON：{"items":[{"line":行號,"text":"字卡文字","feel":"money","why":"不超過12字的理由"}]}

字幕：
%s"""


def _short_text(line, feel):
    t = line.strip()
    if feel == "money":
        m = MONEY.search(t)
        return re.sub(r"^(?:就是|是|大概|大約)", "", m.group(0).strip())
    if feel == "title":
        m = RULES[1][1].search(t)
        rest = t[m.start():]
        return rest if len(rest) <= 10 else m.group(0)
    if len(t) <= 10:
        return t
    parts = [p for p in re.split(r"\s+", t) if 2 <= len(p) <= 10]
    hit = [p for p in parts if RULES[[r[0] for r in RULES].index(feel)][1].search(p)]
    return (hit or [None])[0]


def grounded(text, line):
    """AI 給的字卡必須真的是那句話裡的字（避免 AI 亂編價格或名字）"""
    a = re.sub(r"[\s,，。！!？?、]", "", text)
    b = re.sub(r"[\s,，。！!？?、]", "", line)
    if not a or len(a) > 14:
        return False
    if any(n not in re.findall(r"\d+", b) for n in re.findall(r"\d+", a)):
        return False
    return a in b or (sum(ch in b for ch in a) / len(a) >= 0.9 and len(a) <= len(b))


def direct(ctx, sounds, progress=lambda f, m: None):
    lines, marks = ctx["lines"], _read(os.path.join(ctx["work"], "marks.json"), [])
    items = {}
    for ln in lines:
        for feel, rx in RULES:
            if rx.search(ln["text"]):
                tx = _short_text(ln["text"], feel)
                if tx:
                    items[ln["i"]] = {"line": ln["i"], "text": tx, "feel": feel, "why": FEEL[feel][2], "by": "規則",
                                      "score": {"money": 5, "win": 4, "title": 4, "surprise": 3, "fail": 3, "question": 2}[feel]}
                break
    used_ai = False
    import brain
    brain.need()
    if ai_ok():
        n = 400 if _big() else 45                            # Claude 一次讀得完，前後文也看得到
        parts = [lines[k:k + n] for k in range(0, len(lines), n)]
        for k, part in enumerate(parts):
            progress(k / max(1, len(parts)), f"AI 讀稿中 {k + 1}/{len(parts)}")
            try:
                d = ask_json(DIRECT_PROMPT % "\n".join(f"{x['i']} {x['text']}" for x in part))
                used_ai = True
            except brain.NoClaude:
                raise
            except Exception as e:  # noqa: BLE001
                print("AI 導演略過一段：", e, flush=True)
                continue
            for it in as_list(d, "items"):
                try:
                    i = int(it.get("line"))
                except (TypeError, ValueError):
                    continue
                tx = str(it.get("text") or "").strip(" 「」\"'")
                if not any(x["i"] == i for x in part) or not grounded(tx, lines[i]["text"]):
                    continue
                feel = it.get("feel") if it.get("feel") in FEEL else "point"
                sc = 6 if i in items else 3.5
                items[i] = {"line": i, "text": tx, "feel": feel, "why": str(it.get("why") or FEEL[feel][2])[:20], "by": "AI", "score": sc}
    # 密度控制：分數高的先選，太靠近或已經有字卡的地方不放
    gap = 4.0 if ctx["kind"] == "short" else 9.0
    taken = [t for t in (mark_time(ctx["spans"], m["c"], m["t"]) for m in marks if m.get("kind") == "text") if t is not None]
    out, seen = [], set()
    for it in sorted(items.values(), key=lambda x: (-x["score"], x["line"])):
        ln = lines[it["line"]]
        if any(abs(ln["o"] - t) < gap for t in taken) or it["text"] in seen:
            continue
        taken.append(ln["o"])
        seen.add(it["text"])
        sfx = find_sfx(sounds, it["feel"])
        out.append({**it, "id": f"d{ln['c']}_{int(ln['s'] * 1000)}", "c": ln["ac"], "t": ln["at"], "o": ln["o"],
                    "dur": round(min(3.5, max(1.4, ln["oe"] - ln["o"] + 0.3)), 1), "style": FEEL[it["feel"]][0], "sfx": sfx,
                    "s": ln["s"], "e": ln["e"], "src": ln["text"]})
    out.sort(key=lambda x: x["o"])
    res = {"items": out, "ai": used_ai, "time": time.strftime("%m-%d %H:%M")}
    _write(os.path.join(ctx["work"], "director.json"), res)
    return res


# ------------------------------------------------------------------ 分鏡總覽
def scenes(ctx, target=None):
    """每 5～8 秒一格：畫面、台詞、這段有什麼（字卡/音效/素材）、太久沒變化就提醒"""
    lines, spans = ctx["lines"], ctx["spans"]
    if not lines:
        return []
    target = target or (4.0 if ctx["kind"] == "short" else 7.0)
    limit = 6.0 if ctx["kind"] == "short" else 18.0
    marks = _read(os.path.join(ctx["work"], "marks.json"), [])
    pls = _read(os.path.join(ctx["work"], "placements.json"), [])
    names = {a["key"]: a.get("user_title") or a.get("title") or a.get("file") for a in _read(os.path.join(ctx["work"], "assets.json"), {}).values()}
    ev = []
    for m in marks:
        o = mark_time(spans, m["c"], m["t"])
        if o is None:
            continue
        lab = {"text": m.get("text"), "sfx": os.path.splitext(os.path.basename((m.get("p") or "").replace("\\", "/")))[0], "intro": "片頭"}.get(m["kind"], "品牌標籤")
        ev.append({"o": o, "d": m.get("dur", 0), "k": m["kind"], "n": lab})
    byid = {p["id"]: p for p in ctx["phrases"]}
    for p in pls:
        if p.get("source") == "removed":
            continue
        c, t = p.get("c"), p.get("t")
        if c is None or t is None:
            ph = byid.get(p.get("pid"))
            if not ph:
                continue
            c, t = ph["words"][0]["c"], ph["words"][0]["s"]
        o = mark_time(spans, c, t)
        if o is not None:
            ev.append({"o": o, "d": p.get("dur") or 4, "k": "asset", "n": names.get(p["key"], "素材")})
    ev.sort(key=lambda x: x["o"])
    out, cur = [], []
    for ln in lines:
        if cur and ln["oe"] - cur[0]["o"] > target:
            out.append(cur)
            cur = []
        cur.append(ln)
    if cur:
        out.append(cur)
    res, last_vis = [], 0.0
    for k, g in enumerate(out):
        a = g[0]["o"]
        b = out[k + 1][0]["o"] if k + 1 < len(out) else ctx["total"]
        inside = [e for e in ev if a - .05 <= e["o"] < b]
        for e in inside:
            if e["k"] in ("text", "asset", "image"):
                last_vis = max(last_vis, e["o"] + (e["d"] or 0))
        mid = g[len(g) // 2]
        res.append({"n": k + 1, "o": round(a, 2), "oe": round(b, 2), "c": g[0]["ac"], "t": g[0]["at"], "fc": mid["c"], "ft": round((mid["s"] + mid["e"]) / 2, 2),
                    "text": " ".join(x["text"] for x in g), "ev": inside, "quiet": round(b - last_vis, 1) if b - last_vis > limit else 0})
    return res


# ------------------------------------------------------------------ 精華短片
HOOK = re.compile(r"你知道|你們知道|居然|竟然|最貴|最便宜|第[一二三]名|沒想到|千萬不要|為什麼|到底|秘密|太誇張|哇塞|天啊|中了|只要|多少錢|免費")
SHORT_PROMPT = """你是短影音剪輯師。下面是從一支長片挑出的候選片段。
請幫每段評分（1-10：開頭夠不夠吸引人、內容能不能單獨看懂、有沒有驚喜），並寫一個吸睛標題。
標題規則：繁體中文，6 到 12 個字，只能用片段裡真的有講到的內容，數字不可以自己編。
只輸出 JSON：{"items":[{"id":編號,"score":8,"title":"標題","why":"不超過15字的理由"}]}

%s"""


def _windows(ctx, lo, hi):
    L = ctx["lines"]
    starts = [i for i, x in enumerate(L) if i == 0 or x["st"]]
    out = []
    for i in starts:
        best = None
        for j in range(i, len(L)):
            d = L[j]["oe"] - L[i]["o"]
            if d > hi:
                break
            if d < lo:
                continue
            gap = (L[j + 1]["o"] - L[j]["oe"]) if j + 1 < len(L) else 1.0
            sc = min(gap, 0.8) + (2.0 if j + 1 >= len(L) or L[j + 1]["st"] else 0) + (0.4 if re.search(r"[了吧啊哦喔嗎呢的]$", L[j]["text"]) else 0) - abs(d - (lo + hi) / 2) / 60
            if best is None or sc > best[0]:
                best = (sc, j)
        if not best:
            continue
        j = best[1]
        tx = " ".join(x["text"] for x in L[i:j + 1])
        head = " ".join(x["text"] for x in L[i:i + 3])
        d = L[j]["oe"] - L[i]["o"]
        score = 3.0 * len(HOOK.findall(head)) + 1.0 * len(HOOK.findall(tx)) + 1.2 * len(MONEY.findall(tx)) + best[0] + min(len(tx) / d, 7) * .4
        out.append({"i": i, "j": j, "score": score, "text": tx, "head": head, "d": d})
    return out


def find_shorts(ctx, n=5, lo=22, hi=55, progress=lambda f, m: None):
    if ctx["total"] < lo + 5:
        raise ValueError("影片太短，不用再切精華（適合 1 分鐘以上的影片）")
    hi = min(hi, ctx["total"] * .8)
    cand = sorted(_windows(ctx, lo, hi), key=lambda x: -x["score"])
    pick = []
    for c in cand:
        if all(min(c["j"], p["j"]) - max(c["i"], p["i"]) < 0.3 * (c["j"] - c["i"] + 1) for p in pick):
            pick.append(c)
        if len(pick) >= n * 2:
            break
    used_ai = False
    import brain
    brain.need()
    if pick and ai_ok():
        step = len(pick) if _big() else 5
        for k in range(0, len(pick), step):
            progress(k / len(pick), f"AI 評分中 {k + 1}/{len(pick)}")
            part = pick[k:k + step]
            try:
                d = ask_json(SHORT_PROMPT % "\n\n".join(f"編號 {k + q}（{p['d']:.0f} 秒）：{p['text'][:380]}" for q, p in enumerate(part)))
            except brain.NoClaude:
                raise
            except Exception as e:  # noqa: BLE001
                print("精華評分略過：", e, flush=True)
                continue
            for it in as_list(d, "items"):
                try:
                    q, s = int(it.get("id")), float(it.get("score"))
                except (TypeError, ValueError):
                    continue
                if not k <= q < k + len(part):
                    continue
                used_ai = True
                p = pick[q]
                p["ai"], p["why"] = max(1.0, min(10.0, s)), str(it.get("why") or "")[:30]
                t = str(it.get("title") or "").strip(" 「」\"'")[:16]
                if t and all(x in re.findall(r"\d+", p["text"].replace(",", "")) for x in re.findall(r"\d+", t.replace(",", ""))):
                    p["title"] = t
    mx = max((p["score"] for p in pick), default=1) or 1
    for p in pick:
        p["final"] = p["score"] / mx * 5 + p.get("ai", 5)
    pick = sorted(pick, key=lambda x: -x["final"])[:n]
    L, items = ctx["lines"], []
    for p in sorted(pick, key=lambda x: -x["final"]):
        a, b = L[p["i"]], L[p["j"]]
        title = p.get("title")
        if not title:
            hs = [x["text"] for x in L[p["i"]:p["j"] + 1] if HOOK.search(x["text"]) or MONEY.search(x["text"])] or [a["text"]]
            title = min(hs, key=lambda x: abs(len(x) - 10))[:14]
        items.append({"id": f"s{a['c']}_{int(a['s'] * 100)}_{int(b['e'] * 100)}", "c0": a["c"], "s0": a["s"], "c1": b["c"], "e1": b["e"],
                      "dur": round(p["d"], 1), "o": a["o"], "title": title, "why": p.get("why") or "開頭有吸引力的句子", "score": round(p["final"] / 1.5, 1),
                      "text": p["text"][:160], "frame": "face", "show_title": True})
    old = {x["id"]: x for x in _read(os.path.join(ctx["work"], "shorts.json"), {}).get("items", [])}
    for it in items:
        if it["id"] in old and old[it["id"]].get("file"):
            it.update({k: old[it["id"]][k] for k in ("file", "title", "frame", "show_title") if k in old[it["id"]]})
    items += [x for x in old.values() if x.get("reel")]          # Claude 剪的留著
    res = {"items": items, "ai": used_ai, "time": time.strftime("%m-%d %H:%M")}
    _write(os.path.join(ctx["work"], "shorts.json"), res)
    return res


def slice_spans(spans, it):
    """整支影片的片段 → 只留精華短片這一段"""
    if it.get("parts"):                                      # Claude 剪的精華（reel.py）：好幾段，順序可以跟原片不同
        return [list(x) for x in it["parts"]]
    a, b = mark_time(spans, it["c0"], it["s0"]), out_time(spans, it["c1"], it["e1"] - 0.02)
    if b is None:                                            # 句尾被修掉一點 → 用前一個片段的結尾
        acc = 0.0
        for c, s, e in spans:
            acc += e - s
            if c == it["c1"] and 0 <= it["e1"] - e <= 0.8:
                b = acc
    if a is None or b is None or b - a < 2:
        return []
    a, b = max(0.0, a - 0.05), b + 0.05
    out, acc = [], 0.0
    for c, s, e in spans:
        d = e - s
        x, y = max(a, acc), min(b, acc + d)
        if y - x > 0.04:
            out.append([c, round(s + x - acc, 3), round(s + y - acc, 3)])
        acc += d
    return out


def bsum(terms):
    """平衡的加總，片段很多時 ffmpeg 運算式才不會太深"""
    if not terms:
        return "0"
    if len(terms) == 1:
        return terms[0]
    m = len(terms) // 2
    return f"({bsum(terms[:m])}+{bsum(terms[m:])})"


def flip_filter(spans, flip, fps):
    """左右鏡像的地方（原片時間）→ 濾鏡，接在主體後面。沒有就是空字串"""
    on, at, b = [], 0.0, 0
    for c, s, e in spans:
        at += e - s
        a, b = b, max(b + 1, round(at * fps))
        if any(x[0] == c and x[1] <= (s + e) / 2 < x[2] for x in flip or []):
            if on and on[-1][1] == a:
                on[-1][1] = b
            else:
                on.append([a, b])
    if not on:
        return ""
    return ",hflip" if on == [[0, b]] else ",hflip=enable='" + "+".join(f"between(t,{(x - .5) / fps:.4f},{(y - .5) / fps - .0005:.4f})" for x, y in on) + "'"


def punch_expr(spans, level, min_len=1.2, fps=60, only=None):
    """每隔一個剪接點推近一次（跳接看起來像換鏡位）。回傳 (倍率, 啟用時間運算式) 或 None"""
    z, h = PUNCH.get(level, PUNCH["off"])[1], .5 / fps            # 片段從最近的那一格開始，時間可能早半格，不扣掉會有一格是上一段的大小
    if z <= 1:
        return None
    acc, on, terms = 0.0, False, []
    for k, (c, s, e) in enumerate(spans):
        d = e - s
        if only is not None:                                      # only：指定哪幾段（精華短影音）
            if k in only:
                terms.append(f"between(t,{max(0, acc - h):.4f},{acc + d - h - .001:.4f})")
        elif d >= min_len:
            if on:
                terms.append(f"between(t,{max(0, acc - h):.4f},{acc + d - h - .001:.4f})")
            on = not on
        acc += d
    return (z, bsum(terms)) if terms else None


def best_face(img):
    """最像臉的那個（不是最大的那個：安全帽、海報常被誤認成大臉）。回傳中心 x（0~1）或 None"""
    import cv2
    import numpy as np
    g = cv2.equalizeHist(cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY))
    if not hasattr(best_face, "det"):
        best_face.det = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    fs, _, wt = best_face.det.detectMultiScale3(g, 1.1, 6, minSize=(img.width // 30, img.width // 30), outputRejectLevels=True)
    if not len(fs):
        return None
    sc = [(float(w) * (f[2] ** 0.3), f) for f, w in zip(fs, np.ravel(wt)) if float(w) > 1.5]
    if not sc:
        return None
    f = max(sc, key=lambda x: x[0])[1]
    return (f[0] + f[2] / 2) / img.width


def face_x(ctx_work, clips, spans, progress=None):
    """直式裁切的水平中心（0~1）：每個片段取幾張畫面找臉，找不到就沿用前一段"""
    offs, acc = [], 0.0
    for c in clips:
        offs.append(acc)
        acc += c["duration"]
    meta = _read(os.path.join(ctx_work, "proxy.json"), {})
    if isinstance(meta, dict) and isinstance(meta.get("offsets"), list) and len(meta["offsets"]) == len(clips):
        offs = meta["offsets"]
    proxy = os.path.join(ctx_work, "proxy.mp4")
    out, last = [], None
    try:
        import io
        try:
            import cv2  # noqa: F401
        except ImportError:                       # 第一次用：安裝免費的人臉偵測
            import cover
            cover.need_libs()
        from PIL import Image
        for c, s, e in spans:
            xs = []
            src, base = (proxy, offs[c]) if os.path.exists(proxy) else (clips[c]["path"], 0.0)
            n = 1 if e - s < 1.5 else 2 if e - s < 5 else 3
            for k in range(n):
                t = base + s + (e - s) * (k + .5) / n
                r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", "scale=-2:540",
                                    "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True)
                if not r.stdout:
                    continue
                im = Image.open(io.BytesIO(r.stdout))
                x = best_face(im)
                if x is not None:
                    xs.append(x)
            if xs:
                xs.sort()
                x = xs[len(xs) // 2]
                last = x if last is None or abs(x - last) > 0.06 else last      # 小晃動不跟，畫面才穩
            out.append(last)
    except Exception as ex:  # noqa: BLE001
        print("  找臉略過（用畫面中間）：", ex, flush=True)
    first = next((x for x in out if x is not None), 0.5)
    out = [first if x is None else x for x in out]
    import frame
    out = [.5 if frame.odd(clips[c], False) else x for (c, _, _), x in zip(spans, out)]      # 直的素材在橫式畫面的正中間
    return out + [first] * (len(spans) - len(out))


def reframe_filter(it, spans, xs, W, H, src_ar, fps):
    """橫式主體 → 直式 W×H。回傳濾鏡（輸入標籤 [IN]，輸出 [OUT]）"""
    if it.get("frame") == "blur":
        return (f"[IN]split[rfa][rfb];[rfa]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
                f"boxblur=12:2,eq=brightness=-0.08,scale={W}:{H},setsar=1[rfbg];[rfb]scale={W}:-2,setsar=1[rffg];"
                f"[rfbg][rffg]overlay=0:(H-h)/2,fps={fps},format=yuv420p[OUT]")
    iw = int(round(H * src_ar / 2) * 2)
    acc, terms = 0.0, []
    pos = lambda x: int(min(max(x * iw - W / 2, 0), max(0, iw - W)))  # noqa: E731
    for (c, s, e), x in zip(spans, xs):
        if isinstance(x, list) and len(x) > 1:                   # 跟著人走（reel.track）：一小段一小段直線接起來
            for (ta, xa), (tb, xb) in zip(x, x[1:]):
                a, b = acc + ta, acc + min(tb, e - s)
                if a < acc + e - s:
                    terms.append(f"({pos(xa)}+{pos(xb) - pos(xa)}*(t-{a:.4f})/{tb - ta:.3f})*(gte(t,{a - .5 / fps:.4f})*lt(t,{b - .5 / fps:.4f}))")
            acc += e - s
            continue
        px = pos(x[0][1] if isinstance(x, list) else x)
        terms.append(f"{px}*(gte(t,{acc - .5 / fps:.4f})*lt(t,{acc + e - s - .5 / fps:.4f}))")
        acc += e - s
    return f"[IN]scale={iw}:{H},crop={W}:{H}:x='{bsum(terms)}':y=0,setsar=1,fps={fps},format=yuv420p[OUT]"


# ------------------------------------------------------------------ 檢查
def precheck(ctx, asset_root):
    """輸出前：找出會讓成品出問題的地方"""
    out, spans, work = [], ctx["spans"], ctx["work"]

    def add(lv, msg, c=None, t=None):
        out.append({"lv": lv, "msg": msg, "c": c, "t": t})
    marks = _read(os.path.join(work, "marks.json"), [])
    cards = []
    for m in marks:
        o = mark_time(spans, m["c"], m["t"])
        if m["kind"] == "sfx" and not os.path.exists(sound_path(asset_root, m.get("p"))):
            add("err", f"找不到音效檔：{m.get('p')}", m["c"], m["t"])
        if m["kind"] in ("sfx", "text") and o is None:
            add("warn", f"「{m.get('text') or m.get('label') or os.path.basename((m.get('p') or '').replace(chr(92), '/'))}」放在被剪掉的地方，成品不會出現", m["c"], m["t"])
        if m["kind"] == "text" and o is not None:
            cards.append((o, o + float(m.get("dur", 2)), m))
            if len(m.get("text") or "") > 16:
                add("warn", f"字卡太長，看不完：「{m['text'][:16]}…」（{len(m['text'])} 字）", m["c"], m["t"])
    cards.sort(key=lambda x: x[0])
    for a, b in zip(cards, cards[1:]):
        if b[0] < a[1] - 0.1 and a[2].get("cy") == b[2].get("cy") and a[2].get("cx") == b[2].get("cx"):
            add("warn", f"兩張字卡重疊：「{a[2]['text'][:8]}」和「{b[2]['text'][:8]}」", b[2]["c"], b[2]["t"])
    files = {a["key"]: a for a in _read(os.path.join(work, "assets.json"), {}).values()}
    for p in _read(os.path.join(work, "placements.json"), []):
        a = files.get(p.get("key"))
        if p.get("source") != "removed" and (not a or not os.path.exists(a["path"])):
            add("err", f"找不到素材檔：{(a or {}).get('file', p.get('key'))}", p.get("c"), p.get("t"))
    for i, c in enumerate(ctx["clips"]):
        if not os.path.exists(c["path"]):
            add("err", f"找不到原始影片：{c['path']}")
    st = settings(work)
    for g in st["bgm_segs"]:
        if g["p"] and not os.path.exists(sound_path(asset_root, g["p"])):
            add("err", f"找不到「{g.get('name') or '這一段'}」的配樂：{g['p']}", g["c"], g["t"])
    if not st["bgm_segs"] and st["bgm"] and not os.path.exists(sound_path(asset_root, st["bgm"])):
        add("err", f"找不到背景音樂：{st['bgm']}")
    for v in _read(os.path.join(work, "voice.json"), {"patches": []})["patches"]:
        if not os.path.exists(os.path.join(work, "voice", v["file"])):
            add("err", f"找不到配音檔：「{v['text'][:12]}」", v["c"], v.get("s", v.get("t")))
    fast = [x for x in ctx["lines"] if len(re.sub(r"\s", "", x["text"])) / max(.2, x["oe"] - x["o"]) > 13]
    for x in fast[:5]:
        add("warn", f"字幕閃太快：「{x['text']}」（{x['oe'] - x['o']:.1f} 秒）", x["c"], x["s"])
    sc = scenes(ctx)
    for s in [s for s, nx in zip(sc, sc[1:] + [{"quiet": 0}]) if s["quiet"] and nx["quiet"] < s["quiet"]][:6]:
        add("info", f"畫面已經 {s['quiet']:.0f} 秒沒有字卡或素材，可以加一點變化", s["c"], s["t"])
    return out


def level(path, target=-16.0, af="", ss=None, d=None, top=20.0):
    """量整段音量，算出固定要加幾 dB。不用 loudnorm 的即時模式：它在沒人講話時會自動拉大，底噪和環境音就變得很吵"""
    log = subprocess.run([FF, "-hide_banner", "-nostats", *(["-ss", f"{ss:.3f}"] if ss else []), *(["-t", f"{d:.3f}"] if d else []), "-i", path, "-vn", "-af", (af + "," if af else "") + "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", log[log.rfind("Integrated loudness"):])
    if not m or float(m.group(1)) < -55:
        return 0.0
    return round(max(-20.0, min(top, target - float(m.group(1)))), 2)


LIMIT = "alimiter=limit=0.84:attack=4:release=90:level=false"


def fix_loudness(path, target=-14.0, tol=1.0):
    """量一次成品音量，差太多就只調聲音（畫面不重新壓）。回傳調整的 dB"""
    log = subprocess.run([FF, "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", log[log.rfind("Integrated loudness"):])
    if not m or float(m.group(1)) < -45:
        return 0
    g = max(-12.0, min(12.0, target - float(m.group(1))))
    if abs(g) <= tol:
        return 0
    tmp = path + ".fix.mp4"
    r = subprocess.run([FF, "-y", "-v", "error", "-i", path, "-map", "0", "-c:v", "copy", "-af", f"volume={g:.2f}dB,alimiter=limit=0.80:attack=5:release=80:level=false",
                        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", tmp], capture_output=True)
    if r.returncode == 0 and os.path.getsize(tmp) > 1000:
        os.replace(tmp, path)
        return round(g, 1)
    if os.path.exists(tmp):
        os.remove(tmp)
    return 0


def qc(path, expect=None, spans=None, intro=0.0, vertical=None, quiet=(), files=None, snd=None, tick=None):
    """輸出後：真的把成品看過聽過一遍（黑畫面、沒聲音、音量、長度、直橫式）。files、snd：分段合成的檔案，可以同時看，快很多。tick：做到幾成。這時候影片已經存好了，檢查卡住或太久就略過，不可以讓使用者等"""
    import onejob
    pr = json.loads(subprocess.run([FP, "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate:format=duration", "-of", "json", path],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace").stdout or "{}")
    vs = next((s for s in pr.get("streams", []) if s["codec_type"] == "video"), None)
    au = next((s for s in pr.get("streams", []) if s["codec_type"] == "audio"), None)
    dur = float(pr.get("format", {}).get("duration") or 0)
    items = []

    def add(ok, msg, o=None):
        it = {"ok": ok, "msg": msg}
        if o is not None:
            it["o"] = round(o, 1)
            if spans and o - intro >= 0:
                it["c"], it["t"] = src_time(spans, o - intro)
        items.append(it)
    if not vs or not au:
        add(False, "成品缺少" + ("畫面" if not vs else "聲音"))
        return {"items": items, "file": path, "dur": dur}
    af, bd = ["-af", "ebur128=peak=true,silencedetect=n=-48dB:d=1.5"], "blackdetect=d=0.5:pix_th=0.08"
    from concurrent.futures import ThreadPoolExecutor
    parts, seen, lost = files or [(path, dur)], {}, []
    small = f"{320}:{max(2, round(vs['height'] * 160 / vs['width'])) * 2}"
    import roughcut
    nv = roughcut.hw()["use"] == "nvenc"

    def look(j):
        f, d = parts[j]

        def on(k):
            seen[j] = min(k / 10, d)
            if tick:
                tick(min(.95, sum(list(seen.values())) / max(1, sum(x for _, x in parts))))
        # 4K 的畫面先在顯示卡裡縮小再搬出來，不然光是搬就要好幾分鐘
        ways = ([(["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"], f"fps=10,scale_cuda={small}:format=yuv420p,hwdownload,format=yuv420p,{bd}")] if nv else []) + [(["-hwaccel", "auto"], f"fps=10,scale={small}:flags=fast_bilinear,{bd}")]
        for pre, vf in ways:
            code, log = onejob._run([FF, "-hide_banner", *pre, "-i", f, "-an", "-vf", vf, "-f", "null", "-"], max(120, d), on, 45)
            if code == 0:
                return log
        lost.append(f)
        return ""

    def hear(f):
        try:
            return subprocess.run([FF, "-hide_banner", "-nostats", "-i", f, "-vn", *af, "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=max(120, dur)).stderr
        except subprocess.TimeoutExpired:
            return ""
    with ThreadPoolExecutor(5) as ex:
        a_, b_ = ex.submit(hear, snd or path), [ex.submit(look, j) for j in range(len(parts))]
        log, black, at = a_.result(), [], 0.0
        for q, (_, d) in zip(b_, parts):
            black += [(at + float(a), at + float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", q.result())]
            at += d
    a_, b_ = (vs.get("avg_frame_rate") or "0/1").split("/")
    add(True, f"畫面 {vs['width']}×{vs['height']}，一秒 {float(a_) / max(1, float(b_)):.0f} 格，長度 {int(dur // 60)}:{int(dur % 60):02d}")
    if vertical is not None and (vs["height"] > vs["width"]) != vertical:
        add(False, "直式／橫式不對")
    if expect and abs(dur - expect) > max(1.0, expect * .01):
        add(False, f"長度和剪輯結果差 {abs(dur - expect):.1f} 秒")
    for k in range(10):                                       # 四邊有沒有一條純色的線（解碼補邊沒裁掉會這樣）
        t = dur * (k + .5) / 10
        d = subprocess.run([FF, "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", "split[a][b];[a]crop=iw:8:0:ih-8,scale=64:2[c];[b]crop=8:ih:iw-8:0,scale=64:2[d];[c][d]vstack", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=40).stdout
        px = [d[i:i + 3] for i in range(0, len(d) - 2, 3)]
        if len(px) == 256 and any(all(q[1] - max(q[0], q[2]) > 45 for q in e) for e in (px[:128], px[128:])):
            add(False, "畫面邊緣有一條綠線，請重新輸出", t)
            break
    blacks = []
    for a, b in black:                                        # 剛好跨在兩段中間的接成一個
        if blacks and a - blacks[-1][1] < .15:
            blacks[-1] = (blacks[-1][0], b)
        else:
            blacks.append((a, b))
    for a, b in blacks[:5]:
        add(False, f"黑畫面 {b - a:.1f} 秒", a)
    if lost:
        add(True, "黑畫面沒有檢查完，影片不受影響")
    elif not blacks:
        add(True, "沒有黑畫面")
    sil = [(float(a), float(b)) for a, b in re.findall(r"silence_start: ([\d.]+)[\s\S]*?silence_duration: ([\d.]+)", log)]
    sil = [(a, d) for a, d in sil if a + d < dur - 4]          # 結尾卡沒聲音是正常的
    sil = [(a, d) for a, d in sil if not any(a < y + .2 and a + d > x - .2 for x, y in quiet)]       # 插入的圖片、動畫沒聲音是正常的
    for a, d in sil[:5]:
        add(False, f"完全沒聲音 {d:.1f} 秒", a)
    if not log:
        add(True, "聲音沒有檢查完，影片不受影響")
    elif not sil:
        add(True, "聲音沒有中斷")
    tail = log[log.rfind("Integrated loudness"):]
    m, p = re.search(r"I:\s+(-?[\d.]+) LUFS", tail), re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    if m:
        v = float(m.group(1))
        add(-17 <= v <= -12, f"整體音量 {v:.1f} LUFS" + ("（YouTube 標準約 -14）" if -17 <= v <= -12 else "，標準約 -14，" + ("偏小聲" if v < -17 else "偏大聲")))
    if p and float(p.group(1)) > -0.3:
        add(False, f"聲音可能爆音（最高 {float(p.group(1)):.1f} dB）")
    return {"items": items, "file": path, "dur": round(dur, 1), "time": time.strftime("%m-%d %H:%M"), "bad": sum(not x["ok"] for x in items)}


# ------------------------------------------------------------------ 一句話指揮
ASK_PROMPT = """你是影片剪輯軟體的助手，把使用者的要求轉成動作。只能用下面的動作：
- {"do":"set","key":"look","value":"%s"}
- {"do":"set","key":"voice","value":"%s"}
- {"do":"mood","value":"%s"}   （選背景音樂）
- {"do":"set","key":"bgm","value":""}   （拿掉背景音樂）
- {"do":"set","key":"bgm_vol","value":"low|mid|high"}
- {"do":"set","key":"punch","value":"off|light|strong"}   （剪接點推近）
- {"do":"card","line":行號,"text":"字卡文字"}
- {"do":"sfx","line":行號,"feel":"%s"}
- {"do":"direct"}（AI 建議字卡音效） {"do":"shorts"}（切精華短片） {"do":"precheck"}（檢查） {"do":"proofread"}（校字幕） {"do":"cover"}（做封面） {"do":"finish"}（輸出成品）
畫面風格代號：%s
做不到的事不要硬湊，actions 給空陣列，在 reply 用一句繁體中文說明。
只輸出 JSON：{"reply":"一句繁體中文","actions":[...]}

影片字幕（行號 內容）：
%s

使用者說：%s"""


def _find_line(ctx, q):
    q = re.sub(r"[\s「」『』\"'，,。]", "", q)
    if not q:
        return None
    for x in ctx["lines"]:
        if q in re.sub(r"[\s,，]", "", x["text"]):
            return x
    try:
        import fuzzy
        if fuzzy.ready():
            sq = [fuzzy.sound(ch) for ch in q]
            for x in ctx["lines"]:
                sx = [fuzzy.sound(ch) for ch in re.sub(r"\s", "", x["text"])]
                if any(sx[k:k + len(sq)] == sq for k in range(len(sx) - len(sq) + 1)):
                    return x
    except Exception:  # noqa: BLE001
        pass
    return None


def label(a, ctx, sounds):
    """動作 → 給人看的一行字"""
    k = a["do"]
    if k == "set":
        t = {"look": ("畫面風格", {x: v[0] for x, v in LOOKS.items()}), "voice": ("人聲處理", {x: v[0] for x, v in VOICES.items()}),
             "bgm_vol": ("配樂音量", {x: v[0] for x, v in BGM_LUFS.items()}), "punch": ("剪接點推近", {x: v[0] for x, v in PUNCH.items()})}.get(a["key"])
        if t:
            return f"{t[0]}：{t[1][a['value']]}"
        return "拿掉背景音樂" if not a["value"] else "背景音樂：" + os.path.splitext(os.path.basename(a["value"].replace("\\", "/")))[0]
    if k in ("card", "sfx"):
        at = f"{int(a['o'] // 60)}:{int(a['o'] % 60):02d}"
        return f"{at} 加字卡「{a['text']}」" if k == "card" else f"{at} 加音效「{os.path.splitext(os.path.basename(a['p'].replace(chr(92), '/')))[0]}」"
    return {"direct": "AI 導演：建議字卡和音效", "shorts": "找出精華短片", "precheck": "檢查有沒有問題", "proofread": "AI 校字幕",
            "cover": "產生封面", "finish": "輸出成品"}[k]


def _rules(ctx, text, sounds):
    t, acts = text, []
    no = r"(?:不要|拿掉|關掉|取消|移除|去掉)"
    place = re.search(r"(?:在)?(?:講到|說到|提到)[「『\"]?(.+?)[」』\"]?(?:的時候|的地方|那裡|那邊|時|這裡|,|，)", t)
    if place:
        ln = _find_line(ctx, place.group(1))
        rest = t[place.end():]
        if ln:
            m = re.search(r"字卡[「『\"：: ]*(.*?)[」』\"]?$", rest)
            if m:
                acts.append({"do": "card", "line": ln["i"], "text": m.group(1).strip() or place.group(1).strip()})
            m = re.search(r"音效", rest)
            if m:
                q = re.sub(r"[加放上個一的「」『』]|音效|聲", "", rest).strip()
                p = next((s["p"] for s in sounds if s.get("kind") != "BGM" and q and q in s["p"]), None)
                acts.append({"do": "sfx", "line": ln["i"], "p": p} if p else {"do": "sfx", "line": ln["i"], "feel": "point"})
        return acts if acts else None
    if re.search(no + r".{0,4}(?:音樂|配樂|BGM)", t, re.I):
        acts.append({"do": "set", "key": "bgm", "value": ""})
    elif re.search(r"音樂|配樂|BGM", t, re.I):
        md = next((m for m in MOODS if m in t), None)
        if md:
            acts.append({"do": "mood", "value": md})
        elif re.search(r"小聲|太大聲|小一點", t):
            acts.append({"do": "set", "key": "bgm_vol", "value": "low"})
        elif re.search(r"大聲|太小聲|大一點", t):
            acts.append({"do": "set", "key": "bgm_vol", "value": "high"})
        else:
            acts.append({"do": "mood", "value": "輕快"})
    for rx, key, val in ((r"電影感", "look", "film"), (r"鮮豔|顏色.{0,4}(?:亮|飽和)", "look", "toy"), (r"明亮|亮一點|乾淨", "look", "clean"),
                         (r"溫暖|暖色|暖一點", "look", "warm"), (r"冷色|冷調", "look", "cool"), (r"太暗", "look", "dark"),
                         (r"原本.{0,2}顏色|不要調色", "look", "none"), (r"降噪|雜音|太吵|噪音", "voice", "store"), (r"(?:人聲|聲音|講話).{0,4}清楚|聲音清晰", "voice", "clear"),
                         (no + r".{0,4}(?:推近|放大|縮放)", "punch", "off"), (r"推近|鏡頭.{0,4}(?:變化|放大)|縮放", "punch", "light")):
        if re.search(rx, t) and not any(a.get("key") == key for a in acts):
            acts.append({"do": "set", "key": key, "value": val})
    for rx, d in ((r"精華|切.{0,4}短(?:片|影音)|剪.{0,4}短影音", "shorts"), (r"(?:幫我|自動|建議).{0,6}(?:字卡|音效|特效)|綜藝感|活潑一點", "direct"),
                  (r"檢查", "precheck"), (r"校.{0,2}字幕|錯字|校稿", "proofread"), (r"封面", "cover"), (r"輸出|匯出|出片", "finish")):
        if re.search(rx, t):
            acts.append({"do": d})
    return acts or None


def ask(ctx, text, sounds, rules_only=False):
    """使用者一句話 → {reply, actions[]}；只回計畫，按「執行」才會做"""
    text = text.strip()[:300]
    acts, reply = _rules(ctx, text, sounds), "照這樣做可以嗎？"
    if acts is None:
        if rules_only:                      # 聽不懂的交給 Claude
            return {"reply": "", "actions": [], "miss": True}
        if not ai_ok():
            return {"reply": "這句我聽不懂，要登入 Claude 才能交給它想。可以試試：「配樂輕快一點」「講到 36,500 的時候加字卡」「切成短影音」。", "actions": []}
        L = ctx["lines"]
        kw = set(re.findall(r"[\u4e00-\u9fff]{2}|\w+", text))
        if len(L) > 220:                                     # 太長就只給可能有關的行，本機 AI 才裝得下
            hit = {j for i, x in enumerate(L) if any(k in x["text"] for k in kw) for j in range(i - 2, i + 3)}
            L = [x for i, x in enumerate(L) if i in hit or i < 40][:220]
        d = ask_json(ASK_PROMPT % ("|".join(LOOKS), "|".join(VOICES), "|".join(MOODS), "|".join(FEEL), "、".join(f"{k}={v[0]}" for k, v in LOOKS.items()),
                                   "\n".join(f"{x['i']} {x['text']}" for x in L), text)) or {}
        if isinstance(d, list):
            d = {"actions": d}
        acts = [a for a in (d.get("actions") or []) if isinstance(a, dict)]
        reply = str(d.get("reply") or reply)[:120]
    ok = []
    for a in acts:
        k = a.get("do")
        if k == "mood":
            p = bgm_for(sounds, a.get("value"))
            if not p:
                reply = f"素材庫裡找不到「{a.get('value')}」的背景音樂，可以在下面自己選一首。"
                continue
            a = {"do": "set", "key": "bgm", "value": p}
        elif k == "set":
            opts = {"look": LOOKS, "voice": VOICES, "bgm_vol": BGM_LUFS, "punch": PUNCH}.get(a.get("key"))
            if not (opts and a.get("value") in opts) and not (a.get("key") == "bgm" and a.get("value") == ""):
                continue
            a = {"do": "set", "key": a["key"], "value": a["value"]}
        elif k in ("card", "sfx"):
            try:
                ln = ctx["lines"][int(a.get("line"))]
            except (TypeError, ValueError, IndexError):
                continue
            pos = {"c": ln["ac"], "t": ln["at"], "o": ln["o"]}
            if k == "card":
                tx = str(a.get("text") or "").strip()[:24]
                if not tx:
                    continue
                a = {"do": "card", "text": tx, "dur": round(min(3.5, max(1.5, ln["oe"] - ln["o"] + .3)), 1), **pos}
            else:
                p = a.get("p") if any(s["p"] == a.get("p") for s in sounds) else find_sfx(sounds, a.get("feel") if a.get("feel") in FEEL else "point")
                if not p:
                    continue
                a = {"do": "sfx", "p": p, **pos}
        elif k not in ("direct", "shorts", "precheck", "proofread", "cover", "finish"):
            continue
        else:
            a = {"do": k}
        a["label"] = label(a, ctx, sounds)
        ok.append(a)
    if not ok and reply == "照這樣做可以嗎？":
        reply = "我不確定你要做什麼，可以說得具體一點，例如「講到 36,500 的時候加字卡」。"
    return {"reply": reply, "actions": ok}
