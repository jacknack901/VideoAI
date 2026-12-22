"""交給 Claude（最省用量）：整支影片只問一次。
export()  把逐字稿、素材清單、規則整理成一小段文字（不含影片、圖片、時間碼）
parse()   讀 Claude 的回答（一行一個修改，只寫要改的地方）
apply()   套用到這支影片；會先備份，restore() 可以整包還原
"""
import json
import os
import re
import shutil
import time

import ai_tools as AT
import motion
import studio as ST

FILES = ("edl_final.json", "corrections.json", "marks.json", "placements.json", "shorts.json", "studio.json", "assets.json", "subs.json")
STY = {"白": "white", "黃": "c_yellow", "綠": "c_yg", "斜": "c_white", "金": "c_gold", "藍": "c_cyan", "紅標": "c_tag", "紅刷": "c_brush", "黑底": "card"}
LOOK = {v[0]: k for k, v in ST.LOOKS.items()}
FEEL = {"錢": "money", "驚": "surprise", "贏": "win", "輸": "fail", "問": "question", "叮": "point", "咻": "title"}

HEAD = """下面是語音辨識的逐字稿（編號|內容），[ ]裡的字、編號後有 x 的行是已經剪掉的。
只輸出要改的地方，一行一個指令，用 ``` 包起來，不要解釋。沒列到的就是不用改。內容裡不要用 | 符號。
「原文」要照抄逐字稿裡連續的字，夠長到在那一行只出現一次。所有原文都以下面給的逐字稿為準（改錯字前的樣子）。
"""
RULE = {
    "cut": """剪輯{cut}
-12 刪整行　-12|原文 刪這幾個字　+12 救回整行　+12|原文 救回這幾個字""",
    "fix": """錯字（同音字、作品名、角色名、店名；用台灣繁體；不要改寫說法）
=12|錯的字|對的字（同一行重複的會一起改）　　G|正確名稱（以後常會出現的專有名詞，自動記住）
字幕斷句（只處理 30 字以上、中間沒標點的行：列出每個語意新句開頭的 2～4 個字，照順序）
/12|開頭字|開頭字|開頭字""",
    "card": """字卡（最多 {ncard} 張，10 字內，數字必須是影片講的）
C12|原文|字卡文字|樣式|音效　樣式：白 黃 綠 斜 金 藍 紅標 紅刷 黑底　音效：錢 驚 贏 輸 問 叮 咻 或空白
B 畫面動畫（最多 {nmot} 個，有數字、排名、比較、條列時才用，{cover}）
A12|原文|num|標題|日幣36,500元|補充　　A12|原文|rank|第三名|名稱|補充
A12|原文|bars|標題|名稱:數值;名稱:數值　　A12|原文|list|標題|重點;重點;重點{more}
放素材（只能用素材清單的編號）P12|原文|素材編號|全 或 小|秒數
缺的圖（觀眾會想看到但素材清單沒有）N12|搜尋關鍵字""",
    "short": """精華短片（挑 3～5 段，每段 25～50 秒約 130～280 字，要能單獨看懂）
S12|開頭原文|18|結尾原文|標題""",
    "look": """風格（各一次）
L|{looks}|配樂：{moods} 或 無|推近：不要 輕微 明顯""",
    "edit": """改時間軸上已經有的東西（編號看下面的「時間軸」清單）
X3 刪掉　E3|新文字|樣式|秒數（不改的留空；素材的樣式填 全 或 小）　M3|12|原文 移到第 12 行講這幾個字的時候
新增　Z12|原文|音效　I12|原文|素材編號|秒數（主影片停住，插進這段素材再繼續）""",
}
# 每個按鈕：名稱, 需要的規則, 允許的指令
TASKS = {
    "rough": ("粗剪", ("cut",), "-+"),
    "fix": ("修正字幕", ("fix",), "=G/"),
    "first": ("粗剪和修字幕", ("cut", "fix"), "-+=G/"),
    "card": ("字卡和動畫", ("card",), "CAPN"),
    "short": ("挑精華短片", ("short",), "S"),
    "full": ("全部一次做", ("cut", "fix", "card", "short", "look"), "-+=G/CAPNSL"),
    "ask": ("照你說的改", ("cut", "fix", "card", "edit", "short", "look"), "-+=G/CAPNSLXEMZI"),
}


def _dir(work):
    d = os.path.join(work, "claude")
    os.makedirs(d, exist_ok=True)
    return d


def load(job_path):
    import roughcut as R
    import proofread as PR
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    job = ST._read(job_path, {})
    ph = ST._read(os.path.join(work, "phrases.json"), [])
    edl = ST._read(os.path.join(work, "edl_final.json"), {})
    R.apply_edl(ph, edl)
    corr = PR.load_corr(work)
    m = PR.merged({k: corr.get(k, {}) for k in ("memory", "glossary", "manual")})     # 本機 AI 的改字不採用：Claude 會重新看原文
    for p in ph:
        p["wkeep"] = p.get("wkeep") or [True] * len(p["words"])
        for k, w in enumerate(p["words"]):
            w["x"] = m.get(str(p["id"]), {}).get(str(k), w["t"])
            mid = (w["s"] + w["e"]) / 2
            if any(c == w["c"] and a < mid < b for c, a, b in edl.get("cuts") or []):      # 時間軸上剪掉的
                p["wkeep"][k] = False
    return work, job, ph, edl, corr


def assets(work):
    out = []
    for a in ST._read(os.path.join(work, "assets.json"), {}).values():
        if a.get("motion") or re.search(r"不要用|別用", a.get("user_note") or ""):
            continue
        out.append(a)
    return out


def on_timeline(work, ph):
    """時間軸上現在有的東西 → [(參照, 類型, 第幾行, 內容)]，讓 Claude 能指定要改哪一個"""
    def near(c, t):
        w = [p for p in ph if p["words"] and p["words"][0]["c"] == c]
        b = [p for p in w if p["words"][0]["s"] <= t + .3]
        q = b[-1] if b else (w[0] if w else None)
        return q["id"] if q else 0
    al, out = ST._read(os.path.join(work, "assets.json"), {}), []
    nm = lambda k: (al.get(k) or {}).get("user_title") or (al.get(k) or {}).get("title") or "素材"  # noqa: E731
    byid = {p["id"]: p for p in ph}
    for m in ST._read(os.path.join(work, "marks.json"), []):
        if m["kind"] in ("text", "sfx", "insert"):
            txt = m.get("text") if m["kind"] == "text" else nm(m.get("key")) if m["kind"] == "insert" else os.path.splitext(os.path.basename((m.get("p") or "").replace("\\", "/")))[0]
            out.append((m["c"], m["t"], {"mk": m["id"]}, {"text": "字卡", "sfx": "音效", "insert": "插入"}[m["kind"]], near(m["c"], m["t"]), txt))
    for p in ST._read(os.path.join(work, "placements.json"), []):
        if p.get("source") == "removed" or p["key"] not in al:
            continue
        q = byid.get(p.get("pid"))
        c, t = (p["c"], p["t"]) if p.get("t") is not None else (q["words"][0]["c"], q["words"][0]["s"]) if q and q["words"] else (0, 0)
        out.append((c, t, {"pl": p["key"]}, "動畫" if al[p["key"]].get("hf") or al[p["key"]].get("motion") else "素材", near(c, t), nm(p["key"])))
    return [x[2:] for x in sorted(out, key=lambda x: (x[0], x[1]))][:150]


def tokens(t):
    han = len(re.findall(r"[\u3000-\u9fff\uff00-\uffef]", t))
    return int(han * 1.15 + (len(t) - han) / 3)


def export(job_path, task="full", say=""):
    work, job, ph, edl, _ = load(job_path)
    import proofread as PR
    lines = []
    for p in ph:
        if p["status"] != "K" and not {"cut"} & set(TASKS[task][1]):
            continue                                          # 不需要剪輯時，剪掉的行不用送（省用量）
        s, on = "", True
        for w, k in zip(p["words"], p["wkeep"]):
            if p["status"] == "K" and bool(k) != on:
                s += "]" if not on else "["
                on = bool(k)
            s += w["x"].replace("|", " ")
        lines.append(f"{p['id']}{'' if p['status'] == 'K' else 'x'}|{s}{'' if on else ']'}")
    clips = ST._read(os.path.join(work, "clips.json"), [])
    mins = sum(c["duration"] for c in clips) / 60
    short = job.get("type") == "short"
    nocut = job.get("mode") == "nocut" or edl.get("nocut")
    _, secs, _ = TASKS[task]
    secs = [x for x in secs if not (x == "short" and (short or mins < 1.5) and task != "short") and not (x == "cut" and nocut and task in ("first", "full"))]
    hf = AT.hyper_cmd()
    kv = {"cover": "疊在畫面上的透明動畫" if hf else "會蓋住整個畫面", "more": "\nA12|原文|vs|左邊|左邊補充|右邊|右邊補充　　A12|原文|title|段落大標|副標" if hf else "",
          "cut": "：這支已經剪好，不要用 - 和 +" if nocut else "（刪口誤重講只留最好的一次、贅詞、卡住、離題、拍攝對話；語意和語氣要完整，寧可少刪）",
          "ncard": max(4, min(25, round(mins * (5 if short else 1.8)))), "nmot": max(2, min(10, round(mins * .8))), "looks": " ".join(LOOK), "moods": " ".join(ST.MOODS)}
    rule = HEAD + "\n" + "\n".join(RULE[x].format(**kv) for x in secs)
    if task == "ask":
        rule += ("\n\n只做使用者要求的這件事，其他都不要動。要做出時間軸上看得到的修改：需要圖、但素材清單沒有時，先用 C 或 A 把那個名稱做成字，"
                 "再用 N 列出缺的圖（同一張圖用在好幾句時，搜尋關鍵字要寫得一模一樣）。最後在 ``` 外面用一句話說明做了什麼、哪些做不到。\n使用者說：" + say.strip()[:600])
    al, tl = assets(work), on_timeline(work, ph) if task == "ask" else []
    terms = [t for t in PR.glossary_terms(job, work) if 2 <= len(t) <= 16][:60]
    txt = (rule + f"\n\n影片：{job.get('title', '')}（{job.get('brand') or '未指定品牌'}，{'短影音' if short else '長片'}，{mins:.0f} 分鐘）"
           + "\n專有名詞：" + "、".join(terms)
           + ("" if "card" not in secs else "\n素材清單：" + ("；".join(f"{i + 1} {a.get('user_title') or a.get('title') or a['file']}" + (f"（{a['user_note']}）" if a.get("user_note") else "")
                                    for i, a in enumerate(al)) or "無"))
           + (("\n時間軸（編號|類型|第幾行|內容）\n" + ("\n".join(f"{i + 1}|{k}|{pid}|{str(x).replace('|', ' ')[:24]}" for i, (_, k, pid, x) in enumerate(tl)) or "還沒有放東西")) if task == "ask" else "")
           + "\n\n逐字稿\n" + "\n".join(lines) + "\n")
    d = _dir(work)
    if task == "ask":
        ST._write(os.path.join(d, "items_order.json"), [x[0] for x in tl])
    with open(os.path.join(d, "in.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    ST._write(os.path.join(d, "assets_order.json"), [a["key"] for a in al])
    return {"text": txt, "tokens": tokens(txt)}


def _find(p, sub):
    """原文 → (第一個字的 word index, 最後一個, 覆蓋每個 word 的比例)"""
    full, own = "", []
    for k, w in enumerate(p["words"]):
        full += w["x"]
        own += [k] * len(w["x"])
    keep = [i for i, c in enumerate(full) if not re.match(r"[\s,，。！!？?、]", c)]
    a, b = "".join(full[i] for i in keep), re.sub(r"[\s,，。！!？?、\[\]]", "", sub)
    j = a.find(b) if b else -1
    if j < 0:
        return None
    lo, hi = keep[j], keep[j + len(b) - 1]
    cov = {}
    for i in range(lo, hi + 1):
        cov[own[i]] = cov.get(own[i], 0) + 1
    return lo, hi, {k: n / max(1, len(p["words"][k]["x"])) for k, n in cov.items()}, a.count(b)


def parse(job_path, text, task="full"):
    """→ {ops:[...], bad:[...]}；每個 op 都有 label 可以先給你看"""
    work, job, ph, edl, _ = load(job_path)
    byid = {p["id"]: p for p in ph}
    order = ST._read(os.path.join(_dir(work), "assets_order.json"), None)
    al = {a["key"]: a for a in assets(work)}
    keys = order if order is not None else list(al)
    items = ST._read(os.path.join(_dir(work), "items_order.json"), []) if task == "ask" else []
    nocut = job.get("mode") == "nocut" or edl.get("nocut")
    ops, bad = [], []
    said = re.sub(r"[,，\s]", "", "".join(w["x"] for p in ph for w in p["words"]))
    m = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    for raw in ("\n".join(m) if m else text).splitlines():
        ln = raw.strip()
        if not ln:
            continue
        g = re.match(r"^([-+=/CAPNSGLXEMZI])\s*(\d*)\s*(?:\|(.*))?$", ln)
        if not g:
            if "|" in ln or re.match(r"^[-+=]\d", ln):
                bad.append((ln, "看不懂"))
            continue
        op, pid, f = g.group(1), g.group(2), [x.strip() for x in (g.group(3) or "").split("|")]
        many = [x for x in f if x]
        f += [""] * (6 - len(f))
        ref = None
        if op in "XEM":                                       # 編號是時間軸清單的，不是逐字稿的行
            if not pid or not 1 <= int(pid) <= len(items):
                bad.append((ln, "時間軸上沒有這個編號"))
                continue
            ref = items[int(pid) - 1]
            if op == "M":
                if not f[0].isdigit():
                    bad.append((ln, "沒有寫要移到哪一行"))
                    continue
                pid, f = f[0], f[1:] + [""]
        p = byid.get(int(pid)) if pid else None
        if op not in "GLXE" and p is None:
            bad.append((ln, "沒有這一行"))
            continue
        o = {"op": op, "id": int(pid) if pid else None, "f": f}
        if ref:
            o["ref"] = ref
        if op in "MZIP" and not f[0]:                          # 沒寫原文就用那一行開頭
            o["cov"] = {0: 1}
        elif op in "=CAPSMZI" or (op in "-+" and f[0]):
            hit = _find(p, f[0])
            if not hit:
                bad.append((ln, "逐字稿裡找不到這些字"))
                continue
            o["lo"], o["hi"], o["cov"] = hit[0], hit[1], hit[2]
        if op in "-+":
            if nocut:
                bad.append((ln, "這支是已剪好模式，不刪減"))
                continue
            o["label"] = ("刪掉" if op == "-" else "救回") + "「" + (f[0] or "".join(w["x"] for w in p["words"]))[:26] + "」"
        elif op == "/":
            full, own, pos, ws = "", [], 0, []
            for k, w in enumerate(p["words"]):
                full += w["x"]
                own += [k] * len(w["x"])
            for q in many:
                j = full.find(q, pos)
                if j < 0:
                    bad.append((f"/{pid}|{q}", "斷句位置找不到"))
                    continue
                pos = j + 1
                ws.append(own[j])
            o["ws"], o["label"] = ws, f"斷句 {len(ws)} 處"
        elif op == "=":
            if not f[1]:
                bad.append((ln, "沒有寫正確的字"))
                continue
            o["label"] = f"{f[0]} → {f[1]}"
        elif op == "C":
            nums = re.findall(r"\d+", f[1].replace(",", ""))
            if not f[1] or any(n not in said for n in nums):
                bad.append((ln, "字卡的數字影片裡沒講"))
                continue
            o["style"], o["feel"] = STY.get(f[2], "white"), FEEL.get(f[3])
            o["label"] = f"字卡「{f[1]}」"
        elif op == "A":
            kinds = {**motion.KINDS, **({"vs": "左右對決", "title": "大標題"} if AT.hyper_cmd() else {})}
            if f[1] not in kinds or not (f[2] if f[1] == "title" else f[4] if f[1] == "vs" else f[3]):
                bad.append((ln, "動畫格式不對"))
                continue
            o["label"] = f"{kinds[f[1]]}：{f[2]} {f[3]}"[:40]
        elif op == "P":
            i = int(f[1]) - 1 if f[1].isdigit() else -1
            if not 0 <= i < len(keys) or keys[i] not in al:
                bad.append((ln, "沒有這個素材編號"))
                continue
            o["key"] = keys[i]
            o["label"] = f"放素材「{al[keys[i]].get('user_title') or al[keys[i]]['file']}」"
        elif op == "X":
            o["label"] = f"刪掉時間軸第 {pid} 個"
        elif op == "E":
            if not many:
                bad.append((ln, "沒有寫要改什麼"))
                continue
            o["label"] = "修改" + (f"成「{f[0]}」" if f[0] else f"時間軸第 {pid} 個")
        elif op == "M":
            o["label"] = f"移到「{(f[0] or ''.join(w['x'] for w in p['words']))[:14]}」"
        elif op == "Z":
            if f[1] not in FEEL:
                bad.append((ln, "沒有這種音效"))
                continue
            o["feel"], o["label"] = FEEL[f[1]], f"音效「{f[1]}」"
        elif op == "I":
            i = int(f[1]) - 1 if f[1].isdigit() else -1
            if not 0 <= i < len(keys) or keys[i] not in al:
                bad.append((ln, "沒有這個素材編號"))
                continue
            o["key"], o["label"] = keys[i], f"插入「{al[keys[i]].get('user_title') or al[keys[i]]['file']}」"
        elif op == "N":
            if not f[0]:
                continue
            o["label"] = f"缺圖：{f[0]}"
        elif op == "S":
            q = byid.get(int(f[1])) if f[1].isdigit() else None
            h2 = _find(q, f[2]) if q else None
            if not h2:
                bad.append((ln, "短片結尾找不到"))
                continue
            o["id2"], o["cov2"] = q["id"], h2[2]
            o["label"] = f"精華「{f[3]}」"
        elif op == "G":
            if not f[0]:
                continue
            o["label"] = f"記住「{f[0]}」"
        elif op == "L":
            o["label"] = " ".join(re.sub(r"^.*?：", "", x) for x in f[:3] if x)
        if op not in TASKS[task][2]:
            continue
        ops.append(o)
    return {"ops": ops, "bad": [{"line": a, "why": b} for a, b in bad]}


def _stack(work):
    d = os.path.join(_dir(work), "undo")
    os.makedirs(d, exist_ok=True)
    return d, sorted(os.listdir(d))


def backup(work):
    root, old = _stack(work)
    for x in old[:-9]:                                        # 最多留 10 步
        shutil.rmtree(os.path.join(root, x), ignore_errors=True)
    d = os.path.join(root, f"{time.time():.3f}")
    os.makedirs(d)
    for f in FILES + ("claude/needs.json", "claude/applied.json"):
        s = os.path.join(work, f)
        if os.path.exists(s):
            shutil.copy(s, os.path.join(d, os.path.basename(f)))


def can_restore(work):
    return bool(_stack(work)[1])


def restore(job_path):
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    root, old = _stack(work)
    if not old:
        raise ValueError("沒有可以還原的備份")
    d = os.path.join(root, old[-1])
    for f in FILES + ("claude/needs.json", "claude/applied.json"):
        b, t = os.path.join(d, os.path.basename(f)), os.path.join(work, f)
        if os.path.exists(b):
            ST._write(t, ST._read(b, {}))                      # 寫完才換上去，剪輯器不會讀到一半
        elif os.path.exists(t):
            os.remove(t)
    shutil.rmtree(d, ignore_errors=True)


def run(job_path, task, sounds, say="", progress=lambda f, m: None, apply_now=True):
    """一次做完：整理文字 → 問 Claude → 套用。apply_now=False 只拿回答（剪輯器開著時用）"""
    import claude_call as CC
    e = export(job_path, task, say)
    progress(0.1, "Claude 處理中…")
    text, use = CC.call(e["text"], TASKS[task][0])
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    with open(os.path.join(_dir(work), "last_answer.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    if not apply_now:
        return text, use
    return apply(job_path, text, sounds, progress, task), use


def hf_params(kind, f):
    """Claude 的動畫指令 → HyperFrames 範本和欄位"""
    f = f + [""] * 4
    return {"num": ("price", {"label": f[0], "value": f[1], "note": f[2]}), "rank": ("rank", {"rank": f[0], "text": f[1], "note": f[2]}),
            "bars": ("bars", {"text": f[0], "rows": f[1]}), "list": ("list", {"text": f[0], "rows": f[1]}),
            "vs": ("vs", {"left": f[0], "lnote": f[1], "right": f[2], "rnote": f[3]}), "title": ("title", {"text": f[0], "sub": f[1]})}[kind]


def apply(job_path, text, sounds, progress=lambda f, m: None, task="full"):
    import assets as AS
    import proofread as PR
    r, can = parse(job_path, text, task), TASKS[task][2]
    ops, bad = r["ops"], r["bad"]
    if not ops:
        say = re.sub(r"```.*?```", "", text, flags=re.S).strip()
        if task == "ask" and say:
            raise ValueError(say[:200])
        if "```" in text or not bad:                         # 看過了，沒有要改的
            return {"count": {}, "bad": bad, "time": time.strftime("%m-%d %H:%M"), "none": True}
        raise ValueError("沒有讀到任何修改，請確認整段都有貼上")
    work, job, ph, edl, corr = load(job_path)
    proj = os.path.dirname(work)
    backup(work)
    byid = {p["id"]: p for p in ph}
    first = lambda cov: min(cov)  # noqa: E731
    # 1) 剪輯：先救回、再刪除
    for o in sorted((x for x in ops if x["op"] in "-+"), key=lambda x: x["op"] == "-"):
        p, cov = byid[o["id"]], o.get("cov")
        if o["op"] == "+":
            if cov is None:
                p["status"], p["wkeep"] = "K", [True] * len(p["words"])
            else:
                if p["status"] != "K":
                    p["status"], p["wkeep"] = "K", [False] * len(p["words"])
                for k in cov:
                    p["wkeep"][k] = True
            back = [p["words"][k] for k in (cov or range(len(p["words"])))]                 # 救回的字：時間軸的剪掉範圍也要讓開
            edl["cuts"] = [x for c, a, b in edl.get("cuts") or [] for x in ([[c, a, b]] if c != back[0]["c"] or b <= back[0]["s"] or a >= back[-1]["e"]
                           else [y for y in ([c, a, back[0]["s"] - .08], [c, back[-1]["e"] + .12, b]) if y[2] - y[1] > .02])]
        elif cov is None:
            p["status"] = "D"
        else:
            for k, v in cov.items():
                if v > .5:
                    p["wkeep"][k] = False
            if not any(p["wkeep"]):
                p["status"], p["wkeep"] = "D", [True] * len(p["words"])
    st = {"status": {str(p["id"]): p["status"] for p in ph}, "wkeep": {str(p["id"]): [int(bool(x)) for x in p["wkeep"]] for p in ph if not all(p["wkeep"])}}
    ST._write(os.path.join(work, "edl_final.json"), {**{k: v for k, v in edl.items() if k not in ("drop", "keep", "drop_words")}, "state": st,
                                                    "_saved_by": "claude", "_saved_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    # 2) 錯字：同一句一起換，再對回每個字的時間；改過的會記住，下一支自動改
    fix, terms = {}, PR.glossary_terms(job, work) + [o["f"][0] for o in ops if o["op"] == "G"]
    for o in ops:
        if o["op"] == "=":
            fix.setdefault(o["id"], []).append(o)
    for pid, lst in fix.items():
        p = byid[pid]
        full = "".join(w["x"] for w in p["words"])
        end, same = len(full) + 1, []
        for o in sorted(lst, key=lambda x: -x["lo"]):
            if o["hi"] >= end:
                bad.append({"line": o["label"], "why": "和別的修改重疊"})
                continue
            full, end = full[:o["lo"]] + o["f"][1] + full[o["hi"] + 1:], o["lo"]
            same.append((o["f"][0], o["f"][1]))
            known = any(o["f"][1] in t for t in terms)            # 兩個字的只有專有名詞才記（免得把一般用詞也改掉）
            if len(o["f"][1]) >= 2 and (3 <= len(o["f"][0]) <= 8 or len(o["f"][0]) == 2 and known):
                PR.remember(o["f"][0], o["f"][1])
        for a, b in sorted(same, key=lambda x: -len(x[0])):          # 同一行重複的同樣錯字（太短或會改到對的字就不動）
            if len(a) >= 2 and a not in b:
                full = full.replace(a, b)
        ch = PR.align(p["words"], full)
        corr.setdefault("manual", {})[str(pid)] = {str(k): v for k, v in ch.items()}
    if "=" in can and task != "ask":
        corr["ai"], corr["ai_time"] = {}, time.strftime("%Y-%m-%d %H:%M:%S")
    PR.save_corr(work, corr)
    br = [f"{o['id']}:{k}" for o in ops if o["op"] == "/" for k in o["ws"]]
    if br:
        ov = ST._read(os.path.join(work, "subs.json"), {})
        ov["_breaks"] = sorted(set(ov.get("_breaks", [])) | set(br))
        ov["_joins"] = [x for x in ov.get("_joins", []) if x not in br]
        ST._write(os.path.join(work, "subs.json"), ov)
    names = [o["f"][0] for o in ops if o["op"] == "G"]
    if names:
        PR.add_terms(names)
    # 3) 字卡、音效
    marks = [m for m in ST._read(os.path.join(work, "marks.json"), []) if task == "ask" or "C" not in can or not str(m.get("id", "")).startswith("cl")]
    seq = str(int(time.time()))[-6:]
    for i, o in enumerate(x for x in ops if x["op"] == "C"):
        w0, w1 = byid[o["id"]]["words"][min(o["cov"])], byid[o["id"]]["words"][max(o["cov"])]
        hide = {"hide_sub": {"c": w0["c"], "s": w0["s"], "e": w1["e"]}} if ST.grounded(o["f"][1], o["f"][0]) else {}
        marks.append({"id": f"cl{seq}{i}a", "kind": "text", "c": w0["c"], "t": round(w0["s"], 2), "dur": round(min(3.5, max(1.5, w1["e"] - w0["s"] + .5)), 1),
                      "text": o["f"][1], "style": o["style"], **hide})
        sfx = ST.find_sfx(sounds, o["feel"]) if o["feel"] else None
        if sfx:
            marks.append({"id": f"cl{seq}{i}b", "kind": "sfx", "c": w0["c"], "t": round(w0["s"], 2), "p": sfx, "vol": .6})
    cache = ST._read(os.path.join(work, "assets.json"), {})
    at = lambda o: byid[o["id"]]["words"][first(o["cov"])]  # noqa: E731
    num = lambda x: float(re.sub(r"[^\d.]", "", x) or 0)  # noqa: E731
    for i, o in enumerate(x for x in ops if x["op"] in "ZI"):
        w0 = at(o)
        base = {"id": f"cl{seq}{i}{o['op'].lower()}", "c": w0["c"], "t": round(w0["s"], 2)}
        if o["op"] == "Z":
            sfx = ST.find_sfx(sounds, o["feel"])
            if sfx:
                marks.append({**base, "kind": "sfx", "p": sfx, "vol": .6})
            else:
                bad.append({"line": o["label"], "why": "素材庫裡沒有這種音效"})
            continue
        a = cache[o["key"]]
        vid = a.get("type") == "video"
        full = int((a.get("dur") or 3) * 10) / 10 if vid else 30
        marks.append({**base, "kind": "insert", "t": max(0, round(w0["s"] - .04, 2)), "key": o["key"], "dur": max(.5, min(full, num(o["f"][2]) or (full if vid else 3))), "ss": 0, "vol": 1.0,
                      "label": a.get("user_title") or a.get("title") or a["file"], "video": vid, "alpha": bool(a.get("alpha"))})
    for o in ops:                                                # 改時間軸上原本就有的字卡、音效、插入
        mid = (o.get("ref") or {}).get("mk")
        m = next((x for x in marks if x["id"] == mid), None) if mid else None
        if not m:
            if mid:
                bad.append({"line": o["label"], "why": "這個已經不在時間軸上了"})
            continue
        if o["op"] == "X":
            marks.remove(m)
        elif o["op"] == "M":
            w0, old = at(o), m.pop("hide_sub", None)
            m.update(c=w0["c"], t=round(w0["s"], 2))
            m.pop("o", None)
            if old and m["kind"] == "text" and ST.grounded(m.get("text") or "", o["f"][0]):
                m["hide_sub"] = {"c": w0["c"], "s": w0["s"], "e": byid[o["id"]]["words"][max(o["cov"])]["e"]}
        else:
            if o["f"][0] and m["kind"] == "text":
                m["text"] = o["f"][0]
            if o["f"][0] in FEEL and m["kind"] == "sfx":
                m["p"] = ST.find_sfx(sounds, FEEL[o["f"][0]]) or m["p"]
            if o["f"][1] in STY and m["kind"] == "text":
                m["style"] = STY[o["f"][1]]
            if num(o["f"][2]) and m["kind"] != "sfx":
                m["dur"] = round(max(.3, min(60, num(o["f"][2]))), 1)
        if m.get("auto"):
            m["edited"] = True
    marks.sort(key=lambda m: (m["c"], m["t"]))
    ST._write(os.path.join(work, "marks.json"), marks)
    # 4) 素材、動畫
    gone = {k for k, a in cache.items() if a.get("motion") and (a.get("claude") or not a.get("hf"))} if "A" in can and task != "ask" else set()
    if gone:                                                    # 上一次 Claude 做的動畫換掉
        ST._write(os.path.join(work, "assets.json"), {k: a for k, a in cache.items() if k not in gone})
    pls = [p for p in ST._read(os.path.join(work, "placements.json"), []) if p["key"] not in gone and (p.get("source") != "claude" or "P" not in can or task == "ask")]
    clips = ST._read(os.path.join(work, "clips.json"), [])
    vert = (clips[0].get("h") or 0) > (clips[0].get("w") or 0)
    for o in ops:                                                # 改時間軸上原本就有的素材、動畫
        k = (o.get("ref") or {}).get("pl")
        q = next((x for x in pls if x["key"] == k and x.get("source") != "removed"), None) if k else None
        if not q:
            continue
        if o["op"] == "X":
            pls = [x for x in pls if x is not q] + [{"key": k, "source": "removed"}]
        elif o["op"] == "M":
            q.update(pid=o["id"], c=at(o)["c"], t=round(at(o)["s"], 2), source="manual")
        else:
            if o["f"][1] and o["f"][1][0] in "全小":
                q["mode"] = "full" if o["f"][1][0] == "全" else "pip"
            if num(o["f"][2]):
                q["dur"] = round(max(.5, min(60, num(o["f"][2]))), 1)
            q["source"] = "manual"
    mine = set()                                                 # 這次已經放過的：同一張圖放第二個地方要另外記一份
    acts = [o for o in ops if o["op"] in "PA"]
    for i, o in enumerate(acts):
        progress(i / max(1, len(acts)), o["label"])
        w0 = byid[o["id"]]["words"][first(o["cov"])]
        pos = {"pid": o["id"], "c": w0["c"], "t": round(w0["s"], 2), "source": "claude", "how": "Claude"}
        if o["op"] == "P":
            a = cache[o["key"]]
            sec = float(re.sub(r"[^\d.]", "", o["f"][3]) or 4)
            if o["key"] in mine or task == "ask" and any(p["key"] == o["key"] and p.get("source") != "removed" for p in pls):
                o["key"] = AS.duplicate(proj, o["key"])["key"]
            mine.add(o["key"])
            pls = [p for p in pls if p["key"] != o["key"]] + [{**pos, "key": o["key"], "mode": "full" if "全" in o["f"][2] else "pip",
                                                               "dur": min(12, max(1, min(sec, a.get("dur") or 99)))}]
            continue
        try:
            if AT.hyper_cmd():
                import aigen
                aigen.setup(proj, job_path)
                k, q = hf_params(o["f"][1], o["f"][2:])
                sec = 5.0 if k in ("bars", "list") else 3.6
                key = aigen.hf_make(k, q, sec)
                aigen.patch_asset(key, claude=True)
                x, y, w = aigen.hyper.T[k][5 if vert else 4]
                pls.append({**pos, "key": key, "mode": "pip", "dur": sec, "x": x, "y": y, "w": w})
                continue
            d = os.path.join(work, "motion")
            os.makedirs(d, exist_ok=True)
            sec = 5.0 if o["f"][1] in ("bars", "list") else 3.6
            fp = motion.make(o["f"][1], o["f"][2:], *((1080, 1920) if vert else (1920, 1080)), sec, os.path.join(d, f"動畫{i + 1}_{o['id']}_{int(time.time())}.mp4"))
            a = AS.add_file(proj, fp, "動畫 " + (o["f"][2] or o["f"][3])[:14], "broll")
            c2 = ST._read(os.path.join(work, "assets.json"), {})
            c2[a["key"]]["motion"] = True
            ST._write(os.path.join(work, "assets.json"), c2)
            pls.append({**pos, "key": a["key"], "mode": "full", "dur": sec})
        except Exception as e:  # noqa: BLE001
            bad.append({"line": o["label"], "why": f"動畫沒做成：{e}"})
    ST._write(os.path.join(work, "placements.json"), pls)
    # 5) 缺圖 → 素材分頁的建議
    need = [{"id": o["id"], "need": o["f"][0], "keywords": [o["f"][0]]} for o in ops if o["op"] == "N"]
    if "N" in can and (need or task != "ask"):
        had = [x for x in ST._read(os.path.join(_dir(work), "needs.json"), []) if x["id"] not in {n["id"] for n in need}] if task == "ask" else []
        ST._write(os.path.join(_dir(work), "needs.json"), had + need)
    # 6) 精華短片
    ss = [o for o in ops if o["op"] == "S"]
    if ss:
        ctx, items = ST.context(job_path), []
        for o in ss:
            a, b = byid[o["id"]]["words"][min(o["cov"])], byid[o["id2"]]["words"][max(o["cov2"])]
            it = {"id": f"s{a['c']}_{int(a['s'] * 100)}_{int(b['e'] * 100)}", "c0": a["c"], "s0": a["s"], "c1": b["c"], "e1": b["e"], "title": o["f"][3][:20] or "精華",
                  "why": "Claude 挑的", "score": 10, "frame": "face", "show_title": True}
            sp = ST.slice_spans(ctx["spans"], it)
            if not sp:
                bad.append({"line": o["label"], "why": "開頭或結尾被剪掉了"})
                continue
            A, B = ST.mark_time(ctx["spans"], a["c"], a["s"]), sum(e - s for _, s, e in sp)
            it.update(o=round(A, 1), dur=round(B, 1), text=" ".join(x["text"] for x in ctx["lines"] if A - .1 <= x["o"] < A + B)[:160])
            items.append(it)
        if items:
            ST._write(os.path.join(work, "shorts.json"), {"items": items, "ai": True, "time": time.strftime("%m-%d %H:%M")})
    # 7) 風格
    for o in ops:
        if o["op"] == "L":
            v = [re.sub(r"^.*?：", "", x) for x in o["f"][:3]]
            patch = {}
            if v[0] in LOOK:
                patch["look"] = LOOK[v[0]]
            if v[1] == "無":
                patch["bgm"] = ""
            elif ST.bgm_for(sounds, v[1]):
                patch["bgm"] = ST.bgm_for(sounds, v[1])
            pz = {n[0]: k for k, n in ST.PUNCH.items()}
            if v[2] in pz:
                patch["punch"] = pz[v[2]]
            ST.save_settings(work, patch)
    cnt = {}
    for o in ops:
        n = {"-": "刪減", "+": "救回", "=": "錯字", "/": "斷句", "C": "字卡", "A": "動畫", "P": "素材", "N": "缺圖建議", "S": "精華短片", "G": "專有名詞", "L": "風格", "X": "刪除", "E": "修改", "M": "移動", "Z": "音效", "I": "插入"}[o["op"]]
        cnt[n] = cnt.get(n, 0) + 1
    grp = {}
    for n in need:
        grp.setdefault(n["need"], []).append(n["id"])
    see = [o for o in ops if o["op"] in "CAPMZI"]
    res = {"count": cnt, "bad": bad, "time": time.strftime("%m-%d %H:%M"), "task": TASKS[task][0], "changed": any(o["op"] != "N" for o in ops),
           "needs": [{"q": q, "ids": ids} for q, ids in grp.items()], "say": re.sub(r"```.*?```", "", text, flags=re.S).strip()[:300] if task == "ask" else "",
           "go": ({"c": at(see[0])["c"], "t": at(see[0])["s"]} if see else None)}
    ST._write(os.path.join(_dir(work), "applied.json"), res)
    return res
