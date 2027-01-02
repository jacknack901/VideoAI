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
import hyper as HY
import motion
import safe
import studio as ST

FILES = ("edl_final.json", "corrections.json", "marks.json", "placements.json", "shorts.json", "studio.json", "assets.json", "subs.json")
STY = {"白": "white", "黃": "c_yellow", "綠": "c_yg", "斜": "c_white", "金": "c_gold", "藍": "c_cyan", "紅標": "c_tag", "紅刷": "c_brush", "黑底": "card",
       "火焰": "s_red", "橘": "s_orange", "粉": "s_pink", "紫": "s_purple", "紅框": "s_redline", "藍框": "s_blueline", "立體": "s_3d", "霓虹": "s_neon", "故障": "s_glitch", "螢光筆": "s_marker", "快訊": "s_news", "價格牌": "s_price",
       "對話框": "s_bubble", "內心話": "s_think", "爆炸框": "s_burst", "便利貼": "s_note", "票券": "s_ticket", "印章": "s_stamp", "漫畫": "s_manga", "警告": "s_warn"}
LOOK = {v[0]: k for k, v in ST.LOOKS.items()}
FEEL = {"錢": "money", "驚": "surprise", "贏": "win", "輸": "fail", "問": "question", "叮": "point", "咻": "title"}

# 位置、大小、進場動畫、秒數、音效：寫在最後一欄，@ 開頭
SPOT = {"左上": (0, 0), "上": (.5, 0), "右上": (1, 0), "左": (0, .5), "中": (.5, .5), "右": (1, .5), "左下": (0, 1), "下": (.5, 1), "右下": (1, 1)}
MOVE = {"淡入": "fade", "彈出": "pop", "放大": "zoom", "左滑入": "slide_l", "右滑入": "slide_r", "下滑入": "slide_u", "上滑入": "slide_d", "不動": "none"}
LOOP = {"漂浮": "float", "脈動": "pulse", "抖動": "shake"}
SIZE = {"小": .7, "大": 1.4, "特大": 1.9}


def extras(f):
    """欄位裡 @ 開頭的那一欄 → {spot, in, loop, size, sec, feel, again}，其他欄位照舊"""
    x = {}
    for s in [s for s in f if s.startswith("@")]:
        for w in re.split(r"[\s@、,，]+", s):
            if w in SPOT:
                x["spot"] = w
            elif w in MOVE:
                x["in"] = MOVE[w]
            elif w in LOOP:
                x["loop"] = LOOP[w]
            elif w in SIZE:
                x["size"] = SIZE[w]
            elif w in FEEL:
                x["feel"] = FEEL[w]
            elif re.fullmatch(r"音\d+", w):
                x["snd"] = int(w[1:])
            elif w == "重找":
                x["again"] = True
            elif re.fullmatch(r"\d+(\.\d+)?秒?", w):
                x["sec"] = max(.5, min(30, float(w.rstrip("秒"))))
    return [s for s in f if not s.startswith("@")], x


def style_of(x, kind, vert, ratio=1.0, base=None):
    """extras → 字卡（cx, cy, s）或素材（x, y, w）的欄位。ratio 是圖的高／寬"""
    o = {}
    if x.get("in"):
        o["anim_in"] = x["in"]
    if x.get("loop"):
        o["anim_loop"] = x["loop"]
    if x.get("sec"):
        o["dur"] = x["sec"]
    if kind == "text":
        if x.get("spot"):
            a, b = SPOT[x["spot"]]
            o.update(cx=.5 if vert else [.2, .5, .8][int(a * 2)], cy=([.225, .38, .53] if vert else [.12, .5, .86])[int(b * 2)])      # 直式要避開平台的按鈕
        if x.get("size"):
            o["s"] = x["size"]
        return o
    if x.get("spot") or x.get("size"):
        a, b = SPOT[x.get("spot") or "右上"]
        w = min(.96, (base or (.42 if vert else .24)) * x.get("size", 1))
        h = w * ratio * (9 / 16 if vert else 16 / 9)            # 高占畫面的比例
        if h > .8:
            w, h = w * .8 / h, .8
        if vert:
            w = min(w, safe.W)
            h = w * ratio * 9 / 16
            x_, y_, w = safe.box(safe.L + a * (safe.W - w), safe.T + b * (safe.SUB - safe.T - h), w, ratio)
            return {**o, "mode": "pip", "w": w, "x": x_, "y": y_}
        o.update(mode="pip", w=round(w, 4), x=round(min(.04, (1 - w) / 2) + a * (1 - w - 2 * min(.04, (1 - w) / 2)), 4), y=round(.05 + b * (.9 - h), 4))
    return o


HEAD = """下面是語音辨識的逐字稿（編號|內容），[ ]裡的字、編號後有 x 的行是已經剪掉的。
只輸出要改的地方，一行一個指令，用 ``` 包起來，不要解釋。沒列到的就是不用改。內容裡不要用 | 符號。
「原文」要照抄逐字稿裡連續的字，夠長到在那一行只出現一次。所有原文都以下面給的逐字稿為準（改錯字前的樣子）。
"""
HEAD_ASK = """下面是這支影片的資料。逐字稿是語音辨識的（編號|內容），[ ]裡的字、編號後有 x 的行是已經剪掉的。
要改影片時，把指令寫在一個 ``` 區塊裡，一行一個，沒列到的就是不改。內容裡不要用 | 符號。用不到指令時（使用者在問問題、要意見）就直接回答。
「原文」要照抄逐字稿裡連續的字，夠長到在那一行只出現一次。所有原文都以下面給的逐字稿為準（改錯字前的樣子）。
"""
PICK_OPT = """接著每行一個做法，種類盡量混著給（字卡、動畫、圖、插播），同一種也可以給兩個不同風格：
C|字卡文字（10 字內）|樣式|@位置 動畫 音23|%分數 理由
A|動畫代號|欄位|欄位|@音23|%分數 理由
P|素材編號|小|@位置 動畫 音23|%分數 理由　（素材清單裡真的對得上這句話的才用）
N|搜尋關鍵字|@位置 動畫 音23|%分數 理由　（上網找圖：作品 LOGO、角色、商品；不要真人照片）
I|素材編號|秒數|%分數 理由　（主影片停住插播這段素材影片，只用在需要笑點或示範的地方）
做法後面接音效，一行一個：S|音效編號|%分數 理由
分數 0～100，照這幾點打：跟這句話貼不貼、能不能讓人停下來看、清不清楚、會不會擋到臉或跟別題重複。要老實拉開差距：很適合 90 以上，不錯 75～89，可以考慮 60～74，低於 60 的不要給。理由 12 字內，講為什麼是這個分數。
@ 後面用空格分開。音23 是最搭這個做法的音效編號（沒有必要就不寫）。位置：左上 上 右上 左 中 右 左下 下 右下（臉通常在中間，盡量放兩側）。動畫：淡入 彈出 放大 左滑入 右滑入 下滑入 上滑入
字卡樣式：{stys}
數字一定要是影片裡講過的。原文要照抄逐字稿裡連續的字。音效不要每題都用一樣的，要配合情緒（驚訝、好笑、尷尬、揭曉、報價…），有 * 的是他常用的。
動畫代號（括號是欄位，照順序）：{anims}
音效清單：{sfxs}"""
RULE = {
    "cut": """剪輯{cut}
-12 刪整行　-12|原文 刪這幾個字　+12 救回整行　+12|原文 救回這幾個字
刪整行可以多寫理由（4～8 字）：-12||重講　-13||拍攝對話
?12|理由　這一行拿不準要不要刪：先留著，請剪輯師自己決定（最多 8 行，理由 12 字內）""",
    "fix": """錯字（同音字、作品名、角色名、店名；用台灣繁體；不要改寫說法）
=12|錯的字|對的字（同一行重複的會一起改）　　G|正確名稱（以後常會出現的專有名詞，自動記住）
字幕斷句（{brk}）
/12|開頭字|開頭字|開頭字""",
    "card": """字卡（最多 {ncard} 張，10 字內，數字必須是影片講的）
C12|原文|字卡文字|樣式|音效　樣式：白 黃 綠 斜 金 藍 紅標 紅刷 黑底　音效：錢 驚 贏 輸 問 叮 咻 或空白
　先判斷什麼是重點：別人沒有的特色、數量、專有名稱、跟一般想的不一樣的地方，他自己說「大特點」「重點是」「最特別」的一定要有，第一次講到就放。感想、形容詞、客套話不要放。最重要的幾張用「金」，其他用「白」，看得出輕重
B 畫面動畫（最多 {nmot} 個，有數字、排名、比較、條列時才用，{cover}）
A12|原文|num|標題|日幣36,500元|補充　　A12|原文|rank|第三名|名稱|補充
A12|原文|bars|標題|名稱:數值;名稱:數值　　A12|原文|list|標題|重點;重點;重點{more}
放素材（只能用素材清單的編號）P12|原文|素材編號|全 或 小|秒數
缺的圖（觀眾會想看到但素材清單沒有）N12|搜尋關鍵字""",
    "short": """精華短片（挑 3～5 段，每段 25～50 秒約 130～280 字，要能單獨看懂）
S12|開頭原文|18|結尾原文|標題""",
    "look": """風格（各一次）
L|{looks}|配樂：{moods} 或 無|推近：不要 輕微 明顯|美顏：不用 自然 上鏡 明顯 冷白皮 男生清爽 女生甜美 氣質淡妝（有提到才寫）""",
    "edit": """改時間軸上已經有的東西（編號看下面的「時間軸」清單）
X3 刪掉　E3|新文字|樣式|秒數（不改的留空；素材的樣式填 全 或 小）　M3|12|原文 移到第 12 行講這幾個字的時候
找圖　N12|原文|搜尋關鍵字　軟體會上網找到、去背、放在講到那幾個字的時候（素材清單沒有的 LOGO、作品圖、商品圖都用這個）
位置和動畫　C、P、N、E 最後可以多一欄 @ 開頭，用空格分開，例如 |@左上 彈出 小 3秒 叮
　位置：左上 上 右上 左 中 右 左下 下 右下　進場：淡入 彈出 放大 左滑入 右滑入 下滑入 上滑入 不動　持續：漂浮 脈動 抖動　大小：小 大 特大　音效同上
新增　Z12|原文|音效　I12|原文|素材編號|秒數（主影片停住，插進這段素材再繼續）
V3|50 時間軸第 3 個（音效、插入、素材影片）的音量改成 50%（0 是靜音）
K14|原文|黃 這幾個字的字幕變成黃色（重點）；填 白 就變回白色。原文留空是整行；K|| 後面填 白 是整支都變白
O57|31 第 57 行整句移到第 31 行後面講（調換順序）
J|設定名稱|值 改整支影片的設定，名稱和現在的值看下面的「設定」
自己設計動畫　H12|原文|名字|秒數　畫面用 HTML 和 CSS 自己畫，另外放一個區塊：
```html 名字
<style>…</style><div>…</div>
```
　現成的動畫（A）和字卡（C）做不到、或使用者要特別的設計、要有質感時才用。畫布就是整個畫面 {cw}×{ch} 像素、背景透明，蓋在影片上。
　只能用 HTML、CSS（@keyframes）、內嵌 SVG，不能用 JavaScript 和外部網址。position:absolute 直接排位置。進場 0.3～0.6 秒、結尾前 0.3 秒淡出，都用 animation 加 forwards，整段時間要對得上秒數（2～6 秒）。
　字型：超粗黑、粗明、饅頭黑、手寫、Anton（英文和數字）。字至少 {minpx}px。{area}""",
    "pick": """你要替剪輯師出「選擇題」：挑出 {nq} 個最值得加東西的地方（平均分散在整支影片，開頭 30 秒要有 2～3 個，時間軸已經有東西的地方不要）。每個地方給 5～8 個真的不一樣的做法和 4～6 個音效讓他選，全部都要打分數。
每題第一行：Q12|原文|這裡適合放什麼、為什麼（20 字內，講具體）|%重要度
""" + PICK_OPT,
}
# 每個按鈕：名稱, 需要的規則, 允許的指令
TASKS = {
    "rough": ("粗剪", ("cut",), "-+"),
    "fix": ("修正字幕", ("fix",), "=G/"),
    "first": ("粗剪和修字幕", ("cut", "fix"), "-+=G/"),
    "card": ("字卡和動畫", ("card",), "CAPN"),
    "short": ("挑精華短片", ("short",), "S"),
    "full": ("全部一次做", ("cut", "fix", "card", "short", "look"), "-+=G/CAPNSL"),
    "ask": ("照你說的改", ("cut", "fix", "card", "edit", "short", "look"), "-+=G/CAPNSLXEMZIHJVOKBT"),
    "pick": ("推薦選擇題", ("pick",), ""),
}


# ------------------------------------------------------------------ 選擇題用的音效清單
SND_CAT = [("驚訝懸疑", r"驚|突然|wow|surprise|dun|登 ?登|懸疑|緊張|心跳|inception|epic|what|ohh|shh|光明會|bad feeling|倒數"), ("歡呼得獎", r"歡呼|掌聲|鼓掌|獲勝|天使|aleluya|魔法|變身|打鼓|喇叭|完成|答對|monster|infinity"),
           ("失敗尷尬", r"失敗|悲傷|答錯|nope|denied|game over|oh no|aww|蟬|啊喔|尷尬|煞車|suck|慘叫|消音|烏鴉"), ("搞笑", r"笑|鴨|放屁|暈|咪|喂|嗯|啊|海豚|亂叫|吃_|haha|moments|say|hey|gay|quad|顫抖|滑倒|toasty|kobe"),
           ("打擊爆炸", r"拳|巴掌|槍|爆炸|刀|光劍|炸|墜落|kill|shot|斧|噴濺|fus|boxing"), ("出現轉場", r"咻|揮|滑|拋|掏|投擲|甩|射|倒帶|刷碟|轉場|whoosh"), ("提示重點", r"叮|咚|波|嗶|字幕|想到|拍|!|門鈴|簡訊|鈴聲|手機")]


def snd_name(p):
    return re.sub(r"\s+", " ", re.sub(r"^\d{2,3}[_ ]+", "", os.path.splitext(p.replace("\\", "/").split("/")[-1])[0]).replace("_", " ")).strip()


def snd_list(work, sounds):
    """音效 → [{p, n 名稱, c 分類, d 秒數, fav}]，編號就是順序。清單存在 claude\\sfx_order.json，新的只加在後面，編號不會變"""
    fp = os.path.join(_dir(work), "sfx_order.json")
    old = ST._read(fp, [])
    ok = {s["p"]: s for s in sounds if s.get("kind") == "SFX" and (s.get("d") or 0) <= 12}
    got = set(old)
    order = old + [p for p in sorted(ok, key=lambda p: snd_name(p).lower()) if p not in got]
    if order != old:
        ST._write(fp, order)
    n = {}
    for m in ST._read(os.path.join(work, "marks.json"), []):
        if m.get("kind") == "sfx":
            n[m.get("p")] = n.get(m.get("p"), 0) + 1
    cat = lambda t: next((c for c, rx in SND_CAT if re.search(rx, t, re.I)), "其他")  # noqa: E731
    return [{"p": p, "n": snd_name(p), "c": cat(snd_name(p)), "d": (ok.get(p) or {}).get("d"), "fav": bool((ok.get(p) or {}).get("fav") or n.get(p, 0) > 1), "gone": p not in ok} for p in order]


def snd_text(L):
    """給 Claude 看的清單：同一種只有編號不同的（拳頭聲 1、2、3）只列一個"""
    seen, out = set(), []
    for i, x in enumerate(L):
        k = re.sub(r"[#\s]*\d*$", "", x["n"]).lower()
        if not x["gone"] and k not in seen:
            seen.add(k)
            out.append(f"{i + 1}{'*' if x['fav'] else ''} {re.sub(r'[|;；]', ' ', x['n'])[:22]}")
    return "；".join(out[:260]) or "沒有音效，不用寫 S"


def quiz(work, sounds):
    """給畫面的題目＋整個音效清單。舊的題目（只有情緒音效）轉成新的格式"""
    q = ST._read(os.path.join(_dir(work), "quiz.json"), None) or {"items": [], "ans": {}}
    L = snd_list(work, sounds)
    at = {x["p"]: i + 1 for i, x in enumerate(L)}
    feel = {zh: at.get(ST.find_sfx(sounds, k), 0) for zh, k in FEEL.items()}
    for o in [o for x in q["items"] for o in x["opts"]] + [a for a in (q.get("ans") or {}).values() if a.get("o") != -1]:
        if "snd" not in o or not o["snd"] and o.get("feel"):
            o["snd"] = feel.get(o.get("feel"), 0)
        o["feel"] = ""
    for x in q["items"]:
        x["snds"] = x.get("snds") or [{"i": i, "sc": 0, "why": ""} for i in dict.fromkeys(feel.values()) if i]
    return {**q, "snds": L, "cats": [c for c, _ in SND_CAT] + ["其他"], "sty": STY}


def snd_path(work, ex, sounds, feel=None):
    """@ 欄的 音23 或情緒 → 音效檔"""
    k, L = (ex or {}).get("snd"), ST._read(os.path.join(_dir(work), "sfx_order.json"), [])
    if k and 1 <= k <= len(L):
        return L[k - 1]
    f = feel or (ex or {}).get("feel")
    return ST.find_sfx(sounds, f) if f else None


def anim_list():
    """所有動畫的代號和欄位，給 Claude 挑"""
    if not AT.hyper_cmd():
        return "num 數字(標題,數字,補充)；rank 排名(名次,名稱,補充)；bars 長條(標題,名稱:數值;名稱:數值)；list 條列(標題,重點;重點)"
    return "；".join(f"{k} {v[0]}({','.join(re.sub('（.*?）', '', f[1]) for f in v[3])})" for k, v in HY.T.items()) + "。有「分號隔開」的欄位用 ; 分開多個項目，長條比較寫成 名稱:數值"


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
        if a.get("motion") or a.get("dup_of") or re.search(r"不要用|別用", a.get("user_note") or ""):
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
            if m["kind"] != "text":
                txt = f"{str(txt)[:16]}（音量 {round((m.get('vol') if m.get('vol') is not None else 1) * 100)}%）"
            out.append((m["c"], m["t"], {"mk": m["id"]}, {"text": "字卡", "sfx": "音效", "insert": "插入"}[m["kind"]], near(m["c"], m["t"]), txt))
    for p in ST._read(os.path.join(work, "placements.json"), []):
        if p.get("source") == "removed" or p["key"] not in al:
            continue
        q = byid.get(p.get("pid"))
        c, t = (p["c"], p["t"]) if p.get("t") is not None else (q["words"][0]["c"], q["words"][0]["s"]) if q and q["words"] else (0, 0)
        out.append((c, t, {"pl": p["key"]}, "動畫" if al[p["key"]].get("hf") or al[p["key"]].get("motion") else "素材", near(c, t), nm(p["key"])))
    return [x[2:] for x in sorted(out, key=lambda x: (x[0], x[1]))][:150]


def SB_most():
    import subtitles
    return subtitles.most()


def tokens(t):
    han = len(re.findall(r"[\u3000-\u9fff\uff00-\uffef]", t))
    return int(han * 1.15 + (len(t) - han) / 3)


def export(job_path, task="full", say="", sounds=None):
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
    kv = {"cw": 1080 if short else 1920, "ch": 1920 if short else 1080, "minpx": 56 if short else 48,
          "area": "重要的東西放在 x 120～888、y 288～1248 之間，外面會被短影音平台的按鈕蓋住；字幕在 y 1100 左右，要避開。" if short else "字幕在最下面 y 900 以下，要避開。", "brk": "這支是短影音，字幕一行最多 {m} 個字、只有一行。{m} 個字以上的行都要處理：切成 4～{m} 個字的小句，不要留一兩個字自己一行，唸起來要通順、語意完整，不要把一個詞、數字和單位、「很」「蠻」「的」和後面的詞拆開；列出每個小句開頭的 2～4 個字，照順序".replace("{m}", str(SB_most())) if short else "只處理 30 字以上、中間沒標點的行：列出每個語意新句開頭的 2～4 個字，照順序",
          "cover": "疊在畫面上的透明動畫" if hf else "會蓋住整個畫面", "more": "\nA12|原文|vs|左邊|左邊補充|右邊|右邊補充　　A12|原文|title|段落大標|副標" if hf else "",
          "cut": "：這支已經剪好，不要用 - 和 +" if nocut else "（刪口誤重講只留最好的一次、贅詞、卡住、離題、拍攝對話；語意和語氣要完整，寧可少刪）\n想好之後，把每個接點前後兩句連起來唸一遍：話講到一半就斷掉、只剩回答沒有問題、「他」「那個」不知道在講誰，就把需要的字留下來。開場第一個字前面多出來的「好」「OK」要刪",
          "ncard": max(4, min(25, round(mins * (5 if short else 1.8)))), "nmot": max(2, min(10, round(mins * .8))), "nq": max(5, min(30, round(mins * (7 if short else 1.8)))), "anims": anim_list() if "pick" in secs else "",
          "stys": " ".join(STY), "sfxs": snd_text(snd_list(work, sounds or [])) if "pick" in secs else "", "looks": " ".join(LOOK), "moods": " ".join(ST.MOODS)}
    rule = HEAD + "\n" + "\n".join(RULE[x].format(**kv) for x in secs)
    if task == "pick":
        import taste
        rule += taste.text(job.get("brand"))
    if task == "ask":
        rule = rule.replace(HEAD, HEAD_ASK, 1) + "\n所有動畫（A 的第三欄可以用這些代號，欄位照順序，最後可加 @位置 秒數 音效）：" + anim_list() + "\n\n設定（J）：" + set_text(work)
    al, tl = [a for a in assets(work) if not re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-", a.get("user_title") or a.get("title") or a["file"])], on_timeline(work, ph) if task in ("ask", "pick") else []
    terms = [t for t in PR.glossary_terms(job, work) if 2 <= len(t) <= 16][:60]
    if "cut" in secs and task != "ask":                          # 他的喜好和他改過的例子（ask 由 edit_ai 加）
        import learn
        import taste
        rule += taste.text(job.get("brand")) + learn.text(job.get("brand"))
    txt = (rule + f"\n\n影片：{job.get('title', '')}（{job.get('brand') or '未指定品牌'}，{'短影音' if short else '長片'}，{mins:.0f} 分鐘）"
           + "\n專有名詞：" + "、".join(terms)
           + ("" if not {"card", "pick"} & set(secs) else "\n素材清單：" + ("；".join(f"{i + 1} {a.get('user_title') or a.get('title') or a['file']}" + (f"（{a['user_note']}）" if a.get("user_note") else "")
                                    for i, a in enumerate(al)) or "無"))
           + (("\n時間軸（編號|類型|第幾行|內容）\n" + ("\n".join(f"{i + 1}|{k}|{pid}|{str(x).replace('|', ' ')[:24]}" for i, (_, k, pid, x) in enumerate(tl)) or "還沒有放東西")) if task in ("ask", "pick") else "")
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
    real, tot = set(keep), {}                                    # 標點不算字，不然「週、」只算到一半，會刪不掉
    for i in keep:
        tot[own[i]] = tot.get(own[i], 0) + 1
    for i in range(lo, hi + 1):
        cov[own[i]] = cov.get(own[i], 0) + (i in real)
    return lo, hi, {k: n / tot[k] if tot.get(k) else 1 for k, n in cov.items()}, a.count(b)


def _sets():
    """Claude 可以改的設定：名稱 → (讀, 可以填什麼)"""
    import beauty
    import color
    pick = lambda d: {(v[0] if isinstance(v, tuple) else v): k for k, v in d.items()}  # noqa: E731
    out = {"調色風格": (("look",), pick(color.LOOKS)), "風格強度": (("adj", "amt"), (0, 100)), "亮度": (("adj", "ev"), (-100, 100)), "對比": (("adj", "con"), (-100, 100)), "飽和度": (("adj", "sat"), (-100, 100)),
           "色溫": (("adj", "temp"), (-100, 100)), "人聲處理": (("voice",), pick(ST.VOICES)), "配樂音量": (("bgm_vol",), pick(ST.BGM_LUFS)), "剪接點推近": (("punch",), pick(ST.PUNCH)),
           "配樂避開原本有音樂的地方": (("bgm_skip",), {"開": True, "關": False}), "展示段音樂變大聲": (("bgm_lift",), {"開": True, "關": False}), "左右鏡像": (("flip",), {"整支": [[c, 0.0, 99999.0] for c in range(60)], "不要": []})}
    out.update({"美顏 " + v[0]: (("beauty", k), (v[2], 100)) for k, v in beauty.KEYS.items()})
    return out


def set_text(work):
    s, L = ST.settings(work), []
    for n, (p, r) in _sets().items():
        v = s
        for k in p:
            v = v.get(k) if isinstance(v, dict) else None
        if isinstance(r, dict):
            L.append(f"{n}={next((a for a, b in r.items() if b == v), '無')}（{' '.join(r)}）")
        else:
            L.append(f"{n}={v or 0}" + (f"（{r[0]}～{r[1]}）" if p[0] != "beauty" else ""))
    return "；".join(L) + "。美顏每項 0～100。"


def set_patch(cur, name, val):
    n = name.replace("美顏：", "美顏 ").strip()
    if n not in _sets():
        raise ValueError("沒有這個設定")
    p, r = _sets()[n]
    if isinstance(r, dict):
        if val.strip() not in r:
            raise ValueError("這個設定沒有這個選項")
        v = r[val.strip()]
    else:
        g = re.search(r"-?\d+", val)
        if not g:
            raise ValueError("要填數字")
        v = max(r[0], min(r[1], int(g.group())))
    return (p, v)


def parse(job_path, text, task="full"):
    """→ {ops:[...], bad:[...]}；每個 op 都有 label 可以先給你看"""
    work, job, ph, edl, _ = load(job_path)
    byid = {p["id"]: p for p in ph}
    order = ST._read(os.path.join(_dir(work), "assets_order.json"), None)
    al = {a["key"]: a for a in assets(work)}
    keys = order if order is not None else list(al)
    items = ST._read(os.path.join(_dir(work), "items_order.json"), []) if task == "ask" else []
    nocut = job.get("mode") == "nocut" or edl.get("nocut")
    ops, bad, doubt = [], [], {}
    said = re.sub(r"[,，\s]", "", "".join(w["x"] for p in ph for w in p["words"]))
    htm = {n.strip(): b for n, b in re.findall(r"```html[ \t]*([^\n]*)\n(.*?)```", text, re.S)}      # 自己設計的動畫
    text = re.sub(r"```html.*?```", "", text, flags=re.S)
    m = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    for raw in ("\n".join(m) if m else text).splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if (q := re.match(r"^[?？]\s*(\d+)\s*(?:\|(.*))?$", ln)):        # 拿不準的：不改，列進「檢查剪接」
            doubt[q.group(1)] = (q.group(2) or "").strip()[:24]
            continue
        sec = None
        if task == "ask" and (q := re.match(r"^([CAPHZI])\s*@\s*(?:(\d+):)?(\d+(?:\.\d+)?)\s*秒?\s*(\|.*)$", ln)):      # 指定成品秒數，沒人講話的地方也能放
            sec = int(q[2] or 0) * 60 + float(q[3])
            ln = q[1] + q[4]
        g = re.match(r"^([-+=/CAPNSGLXEMZIHJVOKBT])\s*(\d*)\s*(?:\|(.*))?$", ln)
        if not g:
            if "|" in ln or re.match(r"^[-+=]\d", ln):
                bad.append((ln, "看不懂"))
            continue
        op, pid, f = g.group(1), g.group(2), [x.strip() for x in (g.group(3) or "").split("|")]
        f, ex = extras(f) if op in "CAPNEI" and task == "ask" else (f, {})
        many = [x for x in f if x]
        f += [""] * (6 - len(f))
        ref = None
        if op in "XEMV":                                       # 編號是時間軸清單的，不是逐字稿的行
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
        if sec is not None:
            import media
            c0, t0 = media.spot(job_path, sec)
            p = min((x for x in ph if x["words"]), key=lambda x: (x["words"][0]["c"] != c0, abs(x["words"][0]["s"] - t0)), default=None)
            if p is None:
                bad.append((raw.strip(), "這支影片沒有逐字稿，還不能放"))
                continue
            pid, f[0] = str(p["id"]), ""
        if op not in "GLXEVJBT" and p is None and not (op == "K" and not pid):
            bad.append((ln, "沒有這一行"))
            continue
        o = {"op": op, "id": int(pid) if pid else None, "f": f}
        if sec is not None:
            o["at"] = {"c": c0, "s": round(t0, 2), "e": round(t0, 2)}
        if ref:
            o["ref"] = ref
        if ex:
            o["ex"] = ex
        if op == "K" and (p is None or f[0] in ("黃", "白", "黃色", "白色")):      # 沒寫原文就是整行（沒寫行號就是整支）
            f = o["f"] = [""] + [x for x in f if x][-1:] + [""] * 5
        if op == "N":                                          # N12|關鍵字　或　N12|原文|關鍵字
            hit = _find(p, f[0]) if f[1] and f[0] else None
            o["cov"], o["f"] = hit[2] if hit else {0: 1}, [f[1] or f[0]] + [""] * 5
            f = o["f"]
        if op in "CAMZIPH" and not f[0]:                          # 沒寫原文就用那一行開頭
            o["cov"] = {0: 1}
        elif op in "=CAPSMZIH" or op == "K" and f[0] or (op in "-+" and f[0]):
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
            if AT.hyper_cmd() and f[1] in HY.T and f[1] not in kinds:
                nums = re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", " ".join(f[2:])))
                if not any(f[2:]) or f[1] in ("price", "hang", "sale", "slot", "trend", "poll", "progress", "donut") and any(n not in said for n in nums):
                    bad.append((ln, "動畫沒有內容，或數字影片裡沒講"))
                    continue
                o["label"] = f"{HY.T[f[1]][0]}：{f[2]} {f[3]}"[:40]
            elif f[1] not in kinds or not (f[2] if f[1] == "title" else f[4] if f[1] == "vs" else f[3]):
                bad.append((ln, "動畫格式不對"))
                continue
            else:
                o["label"] = f"{kinds[f[1]]}：{f[2]} {f[3]}"[:40]
        elif op == "P":
            i = int(f[1]) - 1 if f[1].isdigit() else keys.index(f[1][1:]) if f[1][1:] in keys else -1      # 編號，或 #素材代號
            if not 0 <= i < len(keys) or keys[i] not in al:
                bad.append((ln, "沒有這個素材編號"))
                continue
            o["key"] = keys[i]
            o["label"] = f"放素材「{al[keys[i]].get('user_title') or al[keys[i]]['file']}」"
        elif op == "X":
            o["label"] = f"刪掉時間軸第 {pid} 個"
        elif op == "E":
            if not many and not ex:
                bad.append((ln, "沒有寫要改什麼"))
                continue
            o["label"] = "修改" + (f"成「{f[0]}」" if f[0] else f"時間軸第 {pid} 個")
        elif op == "M":
            o["label"] = f"移到「{(f[0] or ''.join(w['x'] for w in p['words']))[:14]}」"
        elif op == "Z":
            if (q := re.fullmatch(r"#\w+|素材\d+", f[1])):             # 用素材的聲音當音效：素材7|從第幾秒|幾秒
                import media
                if not media.find(work, f[1]):
                    bad.append((ln, "沒有這個素材編號"))
                    continue
                o["feel"], o["cut"], o["label"] = None, f[1:4], f"音效「{f[1]}」"
                ops.append(o)
                continue
            if f[1] not in FEEL and not re.fullmatch(r"音\d+", f[1]):
                bad.append((ln, "沒有這種音效"))
                continue
            o["feel"], o["label"] = FEEL.get(f[1]), f"音效「{f[1]}」"
            if not o["feel"]:
                o["ex"] = {"snd": int(f[1][1:])}
        elif op == "I":
            i = int(f[1]) - 1 if f[1].isdigit() else keys.index(f[1][1:]) if f[1][1:] in keys else -1      # 編號，或 #素材代號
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
        elif op == "H":
            if not htm.get(f[1]):
                bad.append((ln, "沒有附上這個動畫的畫面"))
                continue
            o["html"], o["label"] = htm[f[1]], f"設計動畫「{f[1]}」"
        elif op == "K":
            v = next((x for x in f if x in ("黃", "白", "黃色", "白色")), "")
            if not v:
                bad.append((ln, "字幕顏色只有黃和白"))
                continue
            o["on"], o["label"] = v[0] == "黃", f"字幕變{v[0]}色"
        elif op == "V":
            if not re.search(r"\d", f[0]):
                bad.append((ln, "沒有寫音量"))
                continue
            o["label"] = f"音量改成 {f[0].rstrip('%')}%"
        elif op == "O":
            q = byid.get(int(f[0])) if f[0].isdigit() else None
            if not q or q is p or p["status"] != "K":
                bad.append((ln, "不能移到那裡"))
                continue
            o["to"], o["label"] = q["id"], "「" + "".join(w["x"] for w, k in zip(p["words"], p["wkeep"]) if k)[:12] + "」調換順序"
        elif op in "BT":
            import media
            if op == "B" and f[0] in ("無", "不要", "拿掉"):
                o["label"] = "拿掉配樂"
            elif not media.find(work, f[0]):
                bad.append((ln, "找不到這個聲音"))
                continue
            else:
                o["label"] = ("配樂換成「" if op == "B" else "取出聲音「") + f[0] + "」"
        elif op == "J":
            try:
                o["set"] = set_patch(ST.settings(work), f[0], f[1])
            except ValueError as e:
                bad.append((ln, str(e)))
                continue
            o["label"] = f"{f[0]}：{f[1]}"
        elif op == "L":
            o["label"] = " ".join(re.sub(r"^.*?：", "", x) for x in f[:4] if x)
        if op not in TASKS[task][2]:
            continue
        ops.append(o)
    return {"ops": ops, "bad": [{"line": a, "why": b} for a, b in bad], "doubt": doubt}


def _stack(work):
    """完整的備份，舊到新。Windows 有時刪不乾淨，剩下的空殼不可以拿來還原（以前會把剪接、字卡整個還原不見）"""
    d = os.path.join(_dir(work), "undo")
    os.makedirs(d, exist_ok=True)
    return d, sorted(x for x in os.listdir(d) if not x.startswith("_") and (os.path.exists(os.path.join(d, x, "_ok")) or os.path.exists(os.path.join(d, x, "edl_final.json"))))


BACK = FILES + ("phrases.json", "claude/needs.json", "claude/applied.json")


def _drop(d):
    """刪一個備份：先改名（改了名就不會再被當成備份），再刪"""
    t = os.path.join(os.path.dirname(d), "_del_" + os.path.basename(d))
    try:
        os.rename(d, t)
    except OSError:                                              # 有檔案被鎖住，先把認得出來的檔案拿掉
        for n in ("_ok", "edl_final.json"):
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
        t = d
    shutil.rmtree(t, ignore_errors=True)


def backup(work, why=""):
    try:                                                         # AI 要改了：使用者到目前為止改過的先收起來
        import learn
        learn.things(work, "keep")
    except Exception:  # noqa: BLE001
        pass
    root, old = _stack(work)
    for x in os.listdir(root):                                   # 上次沒刪乾淨的
        if x.startswith("_del_"):
            shutil.rmtree(os.path.join(root, x), ignore_errors=True)
    for x in old[:-24]:                                       # 最多留 25 步
        _drop(os.path.join(root, x))
    d = os.path.join(root, f"{time.time():.3f}")
    os.makedirs(d)
    for f in BACK:
        s = os.path.join(work, f)
        if os.path.exists(s):
            shutil.copy(s, os.path.join(d, os.path.basename(f)))
    with open(os.path.join(d, "_ok"), "w", encoding="utf-8") as f:       # 最後才寫：有這個才算完整
        f.write(why[:200])
    return d


def merge_undo(work):
    """把最後兩次修改併成一步：丟掉後面那份備份"""
    root, old = _stack(work)
    if len(old) > 1:
        _drop(os.path.join(root, old[-1]))


def merge_top(work):
    """丟掉最新的一份備份"""
    root, old = _stack(work)
    if old:
        _drop(os.path.join(root, old[-1]))


def versions(work):
    """可以回去的版本，新到舊 → [(代號, 什麼時候, 說明, 成品幾秒)]"""
    root, old = _stack(work)
    out = []
    for x in reversed(old):
        d = os.path.join(root, x)
        a, e = ST._read(os.path.join(d, "applied.json"), {}), ST._read(os.path.join(d, "edl_final.json"), {})
        sec = sum(q[2] - q[1] for q in e.get("seq") or [])
        out.append((x, time.strftime("%m-%d %H:%M", time.localtime(float(x))), (a.get("task") or "") + " " + "、".join(f"{k} {v}" for k, v in (a.get("count") or {}).items()), round(sec, 1), len(ST._read(os.path.join(d, "marks.json"), [])), len(ST._read(os.path.join(d, "placements.json"), []))))
    return out


def snapshot(work):
    """現在的樣子（放在記憶體裡）"""
    return {f: ST._read(os.path.join(work, f), None) if os.path.exists(os.path.join(work, f)) else None for f in BACK}


def put_back(work, snap):
    for f, v in snap.items():
        t = os.path.join(work, f)
        if v is not None:
            ST._write(t, v)                                      # 寫完才換上去，剪輯器不會讀到一半
        elif os.path.exists(t):
            os.remove(t)


def can_restore(work):
    return bool(_stack(work)[1])


def restore(job_path, which=None):
    """回到上一個版本；which 是指定的版本（會先把現在的留一份，後悔了還能回來）"""
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    root, old = _stack(work)
    if not old or which and which not in old:
        raise ValueError("沒有可以還原的備份")
    d, full = os.path.join(root, which or old[-1]), None
    full = os.path.exists(os.path.join(d, "_ok"))
    snap = {f: ST._read(os.path.join(d, os.path.basename(f)), {}) if os.path.exists(os.path.join(d, os.path.basename(f))) else None for f in BACK}
    if not full:
        snap.pop("phrases.json")                                 # 舊的備份沒有存逐字稿
    if which:
        backup(work, "回到舊版本之前")
    put_back(work, snap)
    try:
        import learn
        learn.things(work, "drop")                              # 還原不算使用者自己改的
    except Exception:  # noqa: BLE001
        pass
    if not which:
        _drop(d)


def web_images(job_path, text, use, progress=lambda f, m: None):
    """回答裡的 N：上網把圖找好，放在 claude\\web.json，apply 時才進素材庫"""
    work, task = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work"), "ask"
    ST._write(os.path.join(_dir(work), "web.json"), {})
    ns = [o for o in parse(job_path, text, task)["ops"] if o["op"] == "N"]
    if ns:
        import webimg
        try:
            got, uses, note = webimg.find([o["f"][0] for o in ns], ST._read(job_path, {}).get("title", ""), {o["f"][0] for o in ns if (o.get("ex") or {}).get("again")},
                                          lambda m: progress(.5, m))
            ST._write(os.path.join(_dir(work), "web.json"), got)
        except Exception as err:  # noqa: BLE001              找圖失敗，其他修改照樣套用
            uses, note = [], f"上網找圖沒有成功：{err}"
        for u in uses:
            use = {**use, **{k: use[k] + u[k] for k in ("in", "out", "sec")}}
        use["note"] = note
    return use


def run(job_path, task, sounds, say="", progress=lambda f, m: None, apply_now=True, url=None):
    """一次做完：整理文字 → 問 Claude → 套用。apply_now=False 只拿回答（剪輯器開著時用）"""
    import claude_call as CC
    if task == "picked":                                         # 選擇題選好的答案：不用再問 Claude，只有要上網找圖時才會用到
        text, use, task = "```\n" + say + "\n```", {"in": 0, "out": 0, "sec": 0, "model": CC.conf()["model"]}, "ask"
        al = [a["key"] for a in assets(os.path.join(os.path.dirname(os.path.abspath(job_path)), "work"))]
        ST._write(os.path.join(_dir(os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")), "assets_order.json"), al)
    else:
        e = export(job_path, task, say, sounds)
        kw = {}
        if url and task in ("card", "full", "pick"):             # 要放東西的：讓它看到畫面，才知道哪裡空著、臉在哪
            import edit_ai
            progress(0.05, "Claude 正在看你的影片…")
            d = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work", "claude", "see")
            files, info, _ = edit_ai.see(job_path, url, d)
            if files:
                e["text"] += "\n\n畫面（先用 Read 打開看，再決定放什麼、放哪裡）：" + "、".join(files) + "。每一格上面是成品時間和第幾行。" + edit_ai.times(info)
                kw = {"cwd": d, "images": [os.path.join(d, f) for f in files][:14]}
                e["text"] = e["text"].replace("畫面（先用 Read 打開看，再決定放什麼、放哪裡）", "畫面（圖附在下面，看完再決定放什麼、放哪裡）")
        progress(0.1, "Claude 處理中…")
        text, use = CC.call(e["text"], TASKS[task][0], **kw)
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    with open(os.path.join(_dir(work), "last_answer.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    if task == "pick":
        save_quiz(job_path, text)
        return text, use
    if task == "ask":                                           # 缺的圖上網找；找到的先放在 claude\web.json，套用時才進素材庫
        use = web_images(job_path, text, use, progress)
    if not apply_now:
        return text, use
    return apply(job_path, text, sounds, progress, task), use


def _score(f):
    """最後一欄的 %92 理由 → (其他欄位, 分數, 理由)"""
    x = next((v for v in f if re.match(r"^[%％]\s*\d", v)), None)
    if x is None:
        return f, 0, ""
    g = re.match(r"^[%％]\s*(\d+)\s*分?[\s，,:：]*(.*)$", x)
    return [v for v in f if v is not x], max(0, min(100, int(g.group(1)))), g.group(2).strip()[:30]


def _options(job_path, text, items, n_snd):
    """Claude 寫的 Q、做法、音效 → 題目。items 給了就是替同一題補做法（沒有 Q 行）"""
    work, _, ph, _, _ = load(job_path)
    byid = {p["id"]: p for p in ph}
    order = ST._read(os.path.join(_dir(work), "assets_order.json"), [])
    al = {a["key"]: a for a in assets(work)}
    m = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    qs, cur = ([], None) if items is None else (items, items[0])
    new = []
    for raw in ("\n".join(m) if m else text).splitlines():
        ln = raw.strip()
        g = re.match(r"^Q\s*(\d+)\s*\|([^|]*)\|(.*)$", ln)
        if g:
            if items is not None:
                continue
            p = byid.get(int(g.group(1)))
            hit = _find(p, g.group(2)) if p and g.group(2).strip() else None
            rest, sc, _ = _score([x.strip() for x in g.group(3).split("|")])
            cur = None
            if p and p["words"]:
                cov = hit[2] if hit else {0: 1}
                a, b = p["words"][min(cov)], p["words"][max(cov)]
                cur = {"id": p["id"], "quote": g.group(2).strip() if hit else "", "say": "".join(w["x"] for w, k in zip(p["words"], p["wkeep"]) if k), "why": (rest or [""])[0][:60], "sc": sc,
                       "c": a["c"], "t": round(a["s"], 2), "e": round(b["e"], 2), "opts": [], "snds": []}
                qs.append(cur)
            continue
        g = re.match(r"^(?:\d+[.、)]\s*)?([CAPNIS])\s*\|(.+)$", ln)
        if not g or cur is None:
            continue
        op, (f, sc, why) = g.group(1), _score([x.strip() for x in g.group(2).split("|")])
        if op == "S":
            i = int(re.sub(r"\D", "", f[0]) or 0) if f else 0
            if 1 <= i <= n_snd and len(cur["snds"]) < 16 and all(x["i"] != i for x in cur["snds"]):
                cur["snds"].append({"i": i, "sc": sc, "why": why})
            continue
        if len(cur["opts"]) >= (10 if items is None else 30):
            continue
        words = [w for s in f if s.startswith("@") for w in re.split(r"[\s@、,，]+", s) if w]
        f = [s for s in f if not s.startswith("@")]
        if not f:
            continue
        if op in "PI":
            i = int(f[0]) - 1 if f[0].isdigit() else -1
            if not 0 <= i < len(order) or order[i] not in al or op == "I" and al[order[i]].get("type") != "video":
                continue
            f[0] = "#" + order[i]
        if op == "C" and len(f) > 2:                            # 音效寫成第四欄也收
            words += f[2:]
            f = f[:2]
        snd = next((int(w[1:]) for w in words if re.fullmatch(r"音\d+", w)), 0)
        keep = [w for w in words if w in SPOT or w in MOVE or w in LOOP or w in SIZE or re.fullmatch(r"\d+(\.\d+)?秒", w)]
        if any(o["op"] == op and o["f"] == f for o in cur["opts"]):
            continue
        o = {"op": op, "f": f, "w": keep, "snd": snd if snd <= n_snd else 0, "feel": next((w for w in words if w in FEEL), ""), "sc": sc, "why": why, "line": "|".join([f"{op}{cur['id']}", cur["quote"], *f])}
        cur["opts"].append(o)
        new.append(o)
    no = {b["line"] for b in parse(job_path, "```\n" + "\n".join(o["line"] for o in new) + "\n```", "ask")["bad"]} if new else set()
    for q in qs:
        q["opts"] = [o for o in q["opts"] if o.pop("line", None) not in no]
    return qs, sum(1 for q in qs for o in q["opts"] if any(o is x for x in new))


def save_quiz(job_path, text):
    """推薦選擇題的回答 → claude\\quiz.json。每個選項先用 parse 檢查過，不能用的直接拿掉；分數高的排前面"""
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    qs, _ = _options(job_path, text, None, len(ST._read(os.path.join(_dir(work), "sfx_order.json"), [])))
    qs = sorted((q for q in qs if q["opts"]), key=lambda q: (q["c"], q["t"]))
    if not qs:
        raise ValueError("Claude 這次沒有給出可以用的題目，請再按一次")
    for q in qs:
        q["opts"].sort(key=lambda o: -o["sc"])
        q["snds"].sort(key=lambda o: -o["sc"])
    ST._write(os.path.join(_dir(work), "quiz.json"), {"time": time.strftime("%m-%d %H:%M"), "items": qs, "ans": {}})
    return len(qs)


def more_quiz(job_path, k, say, sounds):
    """同一題再多給幾個做法和音效。已經有的不重複，新的加在後面（前面的順序不變，選好的答案才不會跑掉）"""
    import claude_call as CC
    work, job, ph, _, _ = load(job_path)
    fp = os.path.join(_dir(work), "quiz.json")
    qz = ST._read(fp, {})
    q = (qz.get("items") or [])[k]
    al = [a for a in assets(work) if not re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-", a.get("user_title") or a.get("title") or a["file"])]
    ST._write(os.path.join(_dir(work), "assets_order.json"), [a["key"] for a in al])
    L = snd_list(work, sounds)
    near = [p for p in ph if p["status"] == "K" and abs(p["id"] - q["id"]) <= 5]
    has = "；".join(f"{o['op']} {' '.join(o['f'])}" for o in q["opts"]) + "；音效 " + "、".join(L[x["i"] - 1]["n"] for x in q.get("snds", []) if x["i"] <= len(L))
    txt = (f"你是資深影片剪輯師。下面這一句要加東西，剪輯師想看更多選擇。給 8 個新的做法和 6 個新的音效，要和已經有的不一樣，換個方向想（更誇張、更好笑、更簡潔、更有質感都可以）。只輸出指令，用 ``` 包起來。\n"
           + (f"他想要的感覺：{say.strip()[:120]}（這個最重要）\n" if say.strip() else "") + PICK_OPT.format(stys=" ".join(STY), anims=anim_list(), sfxs=snd_text(L))
           + f"\n\n影片：{job.get('title', '')}\n要加東西的地方：第 {q['id']} 行的「{q['quote'] or q['say']}」\n已經有的：{has}\n素材清單：" + ("；".join(f"{i + 1} {a.get('user_title') or a.get('title') or a['file']}" for i, a in enumerate(al)) or "無")
           + "\n前後文\n" + "\n".join(f"{p['id']}|" + "".join(w["x"] for w, on in zip(p["words"], p["wkeep"]) if on) for p in near))
    text, use = CC.call(txt, "選擇題再多一點")
    qz = ST._read(fp, {})                                        # 等的時候可能又選了別題，重新讀
    q = qz["items"][k]
    n0, s0 = len(q["opts"]), len(q.setdefault("snds", []))
    _options(job_path, text, [q], len(L))
    if len(q["opts"]) == n0 and len(q["snds"]) == s0:
        raise ValueError("這次沒有新的做法，換個說法再試一次")
    q["opts"][n0:] = sorted(q["opts"][n0:], key=lambda o: -o["sc"])
    q["snds"].sort(key=lambda o: -o["sc"])
    ST._write(fp, qz)
    return {"item": q, "n": len(q["opts"]) - n0, "use": use}


def _ratio(work, a, AS):
    """圖的高／寬（去背後會裁掉空白，以去背的為準）"""
    from PIL import Image
    for p in (AS.cut_path(work, a.get("key", "")), a.get("path") if a.get("type") == "image" else None):
        try:
            with Image.open(p) as im:
                return im.height / im.width
        except Exception:  # noqa: BLE001
            continue
    return 9 / 16


def _take_web(proj, work, ops, web, AS):
    """上網找到的圖 → 複製到這支影片的素材、去背，N 改成 P。回傳 [{q, src, n}]"""
    import webimg
    done, out = {}, []
    for o in ops:
        q = o["f"][0] if o["op"] == "N" else None
        w = web.get(q) if q else None
        if not w or not os.path.exists(w["path"]):
            continue
        if q not in done:
            name, d = webimg.clean(q), AS.asset_dir(proj)
            p = os.path.join(d, name + ".png")
            if not os.path.exists(p) or (o.get("ex") or {}).get("again"):
                n = 2
                while os.path.exists(p):
                    p, n = os.path.join(d, f"{name}_{n}.png"), n + 1
                shutil.copyfile(w["path"], p)
            cur = ST._read(os.path.join(work, "assets.json"), {})
            a = next((x for x in cur.values() if os.path.normcase(x.get("path") or "") == os.path.normcase(p)), None) or AS.add_file(proj, p, name)
            try:
                AS.make_cutout(work, dict(a))
            except Exception:  # noqa: BLE001                      去背失敗就用原圖
                pass
            done[q] = a["key"]
            out.append({"q": q, "src": w["src"], "n": 0})
        next(x for x in out if x["q"] == q)["n"] += 1
        o.update(op="P", key=done[q], label=f"放上「{q}」", f=["", "", "小", ""] + [""] * 2)
        if webimg.is_logo(q) and not (o.get("ex") or {}).get("spot"):
            o["ex"] = {**(o.get("ex") or {}), "spot": "左上"}       # LOGO 預設左上角，不擋商品
    return out


def hf_params(kind, f):
    """Claude 的動畫指令 → HyperFrames 範本和欄位"""
    f = f + [""] * 4
    return {"num": ("price", {"label": f[0], "value": f[1], "note": f[2]}), "rank": ("rank", {"rank": f[0], "text": f[1], "note": f[2]}),
            "bars": ("bars", {"text": f[0], "rows": f[1]}), "list": ("list", {"text": f[0], "rows": f[1]}),
            "vs": ("vs", {"left": f[0], "lnote": f[1], "right": f[2], "rnote": f[3]}), "title": ("title", {"text": f[0], "sub": f[1]})}.get(kind) or (kind, {a[0]: v for a, v in zip(HY.T[kind][3], f)})


def apply(job_path, text, sounds, progress=lambda f, m: None, task="full"):
    import assets as AS
    import proofread as PR
    r, can = parse(job_path, text, task), TASKS[task][2]
    ops, bad = r["ops"], r["bad"]
    if not ops:
        say = re.sub(r"```.*?```", "", text, flags=re.S).strip()
        if task == "ask" and say:
            raise ValueError(say[:200])
        if r["doubt"]:
            import learn
            wk, _, ph, *_ = load(job_path)
            ST._write(os.path.join(_dir(wk), "why.json"), {"sig": learn.sig(ph), "cut": {}, "doubt": r["doubt"]})
        if "```" in text or not bad:                         # 看過了，沒有要改的
            return {"count": {}, "bad": bad, "time": time.strftime("%m-%d %H:%M"), "none": True}
        raise ValueError("沒有讀到任何修改，請確認整段都有貼上")
    work, job, ph, edl, corr = load(job_path)
    proj = os.path.dirname(work)
    backup(work)
    byid = {p["id"]: p for p in ph}
    if r["doubt"] or any(o["op"] == "-" for o in ops):           # 給「檢查剪接」看的理由
        import learn
        wy, sg = ST._read(os.path.join(_dir(work), "why.json"), {}), learn.sig(ph)
        wy = wy if wy.get("sig") == sg else {}
        ST._write(os.path.join(_dir(work), "why.json"), {"sig": sg, "cut": {**(wy.get("cut") or {}), **{str(o["id"]): o["f"][1][:16] for o in ops if o["op"] == "-" and o["f"][1]}}, "doubt": {**(wy.get("doubt") or {}), **r["doubt"]}})
    first = lambda cov: min(cov)  # noqa: E731
    clips = ST._read(os.path.join(work, "clips.json"), [])
    import frame
    vert = frame.tall(clips, work=work)
    web = ST._read(os.path.join(_dir(work), "web.json"), {}) if task == "ask" else {}
    found = _take_web(proj, work, ops, web, AS)                   # 找到圖的 N 變成放素材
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
    for o in ops:                                                # 調換順序
        if o["op"] == "O":
            ia = {str(k): [i for i in v if i != o["id"]] for k, v in (edl.get("insert_after") or {}).items()}
            anc = next((k for k, v in ia.items() if o["to"] in v), None)                 # 目標自己也被移過：接在它後面
            if str(o["id"]) in ia and ia[str(o["id"])]:
                bad.append({"line": o["label"], "why": "有別的句子接在這句後面，先移開那句"})
                continue
            if anc:
                ia[anc].insert(ia[anc].index(o["to"]) + 1, o["id"])
            else:
                ia.setdefault(str(o["to"]), []).insert(0, o["id"])
            edl["insert_after"] = {k: v for k, v in ia.items() if v}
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
    import subtitles as SB_
    now_, tx_ = PR.merged(corr), {p["id"]: p for p in ST._read(os.path.join(work, "phrases.json"), [])}
    br = [f"{o['id']}:{k}" for o in ops if o["op"] == "/" for k in (SB_.whole([now_.get(str(o["id"]), {}).get(str(n), w["t"]) for n, w in enumerate(tx_[o["id"]]["words"])], o["ws"]) if o["id"] in tx_ else o["ws"])]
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
        w0, w1 = (o["at"], o["at"]) if o.get("at") else (byid[o["id"]]["words"][min(o["cov"])], byid[o["id"]]["words"][max(o["cov"])])
        hide = {"hide_sub": {"c": w0["c"], "s": w0["s"], "e": w1["e"]}} if ST.grounded(o["f"][1], o["f"][0]) else {}
        marks.append({"id": f"cl{seq}{i}a", "kind": "text", "c": w0["c"], "t": round(w0["s"], 2), "dur": round(min(3.5, max(1.5, w1["e"] - w0["s"] + .5)), 1),
                      "text": o["f"][1], "style": o["style"], **hide, **style_of(o.get("ex") or {}, "text", vert)})
        sfx = snd_path(work, o.get("ex"), sounds, o["feel"])
        if sfx:
            marks.append({"id": f"cl{seq}{i}b", "kind": "sfx", "c": w0["c"], "t": round(w0["s"], 2), "p": sfx, "vol": .6})
    cache = ST._read(os.path.join(work, "assets.json"), {})
    at = lambda o: o.get("at") or byid[o["id"]]["words"][first(o["cov"])]  # noqa: E731
    num = lambda x: float(re.sub(r"[^\d.]", "", x) or 0)  # noqa: E731
    for i, o in enumerate(x for x in ops if x["op"] in "PA" and ((x.get("ex") or {}).get("feel") or (x.get("ex") or {}).get("snd"))):
        sfx = snd_path(work, o["ex"], sounds)
        if sfx:
            marks.append({"id": f"cl{seq}{i}p", "kind": "sfx", "c": at(o)["c"], "t": round(at(o)["s"], 2), "p": sfx, "vol": .6})
    for i, o in enumerate(x for x in ops if x["op"] in "ZI"):
        w0 = at(o)
        base = {"id": f"cl{seq}{i}{o['op'].lower()}", "c": w0["c"], "t": round(w0["s"], 2)}
        if o["op"] == "Z":
            if o.get("cut"):
                try:
                    import media
                    a_, nm_, _ = media.find(work, o["cut"][0])
                    s_ = num(o["cut"][1]) if re.search(r"\d", o["cut"][1]) else None
                    s_ = media.lead(a_) if s_ is None else s_
                    sfx = media.take(a_, nm_, s_, s_ + (num(o["cut"][2]) or 2), music=False)[0]
                except Exception as e:  # noqa: BLE001
                    bad.append({"line": o["label"], "why": str(e)[:80]})
                    continue
            else:
                sfx = snd_path(work, o.get("ex"), sounds, o["feel"])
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
        elif o["op"] == "V":
            if m["kind"] != "text":
                m["vol"] = round(max(0, min(200, num(o["f"][0]))) / 100, 2)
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
            if m["kind"] == "text":
                m.update(style_of(o.get("ex") or {}, "text", vert))
        if m.get("auto"):
            m["edited"] = True
    marks.sort(key=lambda m: (m["c"], m["t"]))
    ST._write(os.path.join(work, "marks.json"), marks)
    ks = [o for o in ops if o["op"] == "K"]
    if ks:                                                       # 字幕顏色
        import roughcut as R
        import subtitles as SB
        ph2 = load(job_path)[2]
        PR.apply_to_phrases(ph2, work)
        e2 = ST._read(os.path.join(work, "edl_final.json"), {})
        ch = SB.apply_overrides(SB.chunks(ph2, job, SB.style_for("short" if vert else "long").get("max_chars_per_line", 16), R.final_spans(ph2, clips, work, e2), SB.breaks(work)), work)
        ov = ST._read(os.path.join(work, "subs.json"), {})
        for o in ks:
            ws = [byid[o["id"]]["words"][k] for k in (o.get("cov") or range(len(byid[o["id"]]["words"])))] if o["id"] is not None else None
            for x in ch:
                if ws is None or x["c"] == ws[0]["c"] and x["s"] < ws[-1]["e"] - .02 and x["e"] > ws[0]["s"] + .02:
                    ov.setdefault(x["id"], {})["key"] = o["on"]
        ST._write(os.path.join(work, "subs.json"), ov)
    # 4) 素材、動畫
    gone = {k for k, a in cache.items() if a.get("motion") and (a.get("claude") or not a.get("hf"))} if "A" in can and task != "ask" else set()
    if gone:                                                    # 上一次 Claude 做的動畫換掉
        ST._write(os.path.join(work, "assets.json"), {k: a for k, a in cache.items() if k not in gone})
    pls = [p for p in ST._read(os.path.join(work, "placements.json"), []) if p["key"] not in gone and (p.get("source") != "claude" or "P" not in can or task == "ask")]
    for o in ops:                                                # 改時間軸上原本就有的素材、動畫
        k = (o.get("ref") or {}).get("pl")
        q = next((x for x in pls if x["key"] == k and x.get("source") != "removed"), None) if k else None
        if not q:
            continue
        if o["op"] == "X":
            pls = [x for x in pls if x is not q] + [{"key": k, "source": "removed"}]
        elif o["op"] == "V":
            q["vol"] = round(max(0, min(200, num(o["f"][0]))) / 100, 2)
        elif o["op"] == "M":
            q.update(pid=o["id"], c=at(o)["c"], t=round(at(o)["s"], 2), source="manual")
        else:
            if o["f"][1] and o["f"][1][0] in "全小":
                q["mode"] = "full" if o["f"][1][0] == "全" else "pip"
            if num(o["f"][2]):
                q["dur"] = round(max(.5, min(60, num(o["f"][2]))), 1)
            q.update(style_of(o.get("ex") or {}, "pl", vert, _ratio(work, cache.get(k) or {}, AS)))
            q["source"] = "manual"
    was = {p["key"] for p in pls}
    mine = set()                                                 # 這次已經放過的：同一張圖放第二個地方要另外記一份
    acts, big = [o for o in ops if o["op"] in "PAH"], set()
    for i, o in enumerate(acts):
        progress(i / max(1, len(acts)), o["label"])
        w0 = at(o)
        pos = {"pid": o["id"], "c": w0["c"], "t": round(w0["s"], 2), "source": "claude", "how": "Claude"}
        if o["op"] == "P":
            a = cache[o["key"]]
            sec = float(re.sub(r"[^\d.]", "", o["f"][3]) or 4)
            if o["key"] in mine or task == "ask" and any(p["key"] == o["key"] and p.get("source") != "removed" for p in pls):
                o["key"] = AS.duplicate(proj, o["key"])["key"]
            mine.add(o["key"])
            pls = [p for p in pls if p["key"] != o["key"]] + [{**pos, "key": o["key"], "mode": "full" if "全" in o["f"][2] else "pip",
                                                               "dur": min(12, max(1, min(sec, a.get("dur") or 99))),
                                                               **style_of(o.get("ex") or {}, "pl", vert, _ratio(work, a, AS))}]
            continue
        try:
            if o["op"] == "H":
                import aigen
                import eyes
                aigen.setup(proj, job_path)
                sec = max(1.0, min(8.0, num(o["f"][2]) or (o.get("ex") or {}).get("sec") or 3.5))
                d = os.path.join(work, "motion")
                os.makedirs(d, exist_ok=True)
                fp = eyes.film(o["html"], *((1080, 1920) if vert else (1920, 1080)), sec, os.path.join(d, f"cl_{seq}{i}.webm"), ST.FF, *((60, 2.0) if ST.out_size()[0] >= 2000 else (30, 1.0)))
                with open(fp[:-5] + ".html", "w", encoding="utf-8") as f:
                    f.write(o["html"])
                a = AS.add_file(proj, fp, o["f"][1][:24], "broll")
                aigen.patch_asset(a["key"], motion=True, alpha=True, claude=True, html=fp[:-5] + ".html")
                big.add(a["key"])
                w1 = o.get("at") or byid[o["id"]]["words"][max(o["cov"])]
                tx = re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", re.sub(r"(?is)<style.*?</style>", "", o["html"])))
                hide = {"hide_sub": {"c": w0["c"], "s": w0["s"], "e": w1["e"]}} if len(o["f"][0]) >= 3 and ST.grounded(tx, o["f"][0]) else {}
                pls.append({**pos, "key": a["key"], "x": 0, "y": 0, "w": 1, **hide, "mode": "pip", "dur": sec})
                continue
            if AT.hyper_cmd():
                import aigen
                aigen.setup(proj, job_path)
                k, q = hf_params(o["f"][1], o["f"][2:])
                ex = o.get("ex") or {}
                sec = ex.get("sec") or max(3.0 if k != "swipe" else 2.2, HY.T[k][2])
                key = aigen.hf_make(k, q, sec)
                aigen.patch_asset(key, claude=True)
                x, y, w = aigen.hyper.T[k][5 if vert else 4]
                sz, w1 = HY.T[k][1], o.get("at") or byid[o["id"]]["words"][max(o["cov"])]
                hide = {"hide_sub": {"c": w0["c"], "s": w0["s"], "e": w1["e"]}} if ST.grounded(" ".join(str(v) for a, v in q.items() if a != "color"), o["f"][0]) else {}
                pls.append({**pos, "key": key, "x": x, "y": y, "w": w, **hide, **style_of({a: v for a, v in ex.items() if a in ("spot", "size")}, "pl", vert, sz[1] / sz[0], w), "mode": "pip", "dur": sec})
                continue
            d = os.path.join(work, "motion")
            os.makedirs(d, exist_ok=True)
            sec = 5.0 if o["f"][1] in ("bars", "list") else 3.6
            fp = motion.make(o["f"][1], o["f"][2:], *((1080, 1920) if vert else (1920, 1080)), sec, os.path.join(d, f"動畫{i + 1}_{o['id']}_{int(time.time())}.mp4"))
            a = AS.add_file(proj, fp, "動畫 " + (o["f"][2] or o["f"][3])[:14], "broll")
            c2 = ST._read(os.path.join(work, "assets.json"), {})
            c2[a["key"]].update(motion=True, mo={"k": o["f"][1], "f": o["f"][2:], "size": [1080, 1920] if vert else [1920, 1080], "sec": sec})      # 留著內容，輸出 B 站版時要重做成簡體
            ST._write(os.path.join(work, "assets.json"), c2)
            pls.append({**pos, "key": a["key"], "mode": "full", "dur": sec})
        except Exception as e:  # noqa: BLE001
            bad.append({"line": o["label"], "why": f"動畫沒做成：{e}"})
    try:
        import fixed
        jb = ST._read(job_path, {})
        fixed.dodge(pls, jb.get("brand"), work, ST._read(os.path.join(work, "clips.json"), []), jb, {p["key"] for p in pls} - was - big)
    except Exception as e:  # noqa: BLE001  （移不開不影響套用）
        print("避開固定圖示略過：", e, flush=True)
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
            items += [x for x in ST._read(os.path.join(work, "shorts.json"), {}).get("items", []) if x.get("reel")]
            ST._write(os.path.join(work, "shorts.json"), {"items": items, "ai": True, "time": time.strftime("%m-%d %H:%M")})
    for o in ops:                                                # 整支的設定
        if o["op"] == "J":
            (a, *b), v = o["set"]
            ST.save_settings(work, {a: {**(ST.settings(work).get(a) or {}), b[0]: v} if b else v})
    for o in ops:                                                # 配樂、取出聲音
        if o["op"] in "BT":
            import media
            try:
                sec_ = lambda x, no=None: (lambda g: int(g[1] or 0) * 60 + float(g[2]) if g else no)(re.search(r"(?:(\d+):)?(\d+(?:\.\d+)?)", x))  # noqa: E731
                progress(1, o["label"] + "…")
                if o["op"] == "T":
                    a_, nm_, _ = media.find(work, o["f"][0])
                    o["label"] = "取出聲音「" + os.path.basename(media.take(a_, o["f"][1] or nm_, sec_(o["f"][2], 0.0 if o["f"][2] in ("頭", "0") else None), sec_(o["f"][3]), music="效" not in o["f"][4])[0].replace("\\", "/")) + "」"
                elif o["label"] == "拿掉配樂":
                    ST.save_settings(work, {"bgm": "", "bgm_segs": []})
                else:
                    o["label"] = "配樂" + media.put_music(job_path, o["f"][0], 0.0 if not o["f"][1] else sec_(o["f"][1]), sec_(o["f"][2], 0.0))
            except Exception as e:  # noqa: BLE001
                bad.append({"line": o["label"], "why": str(e)[:120]})
                o["no"] = True
    # 7) 風格
    for o in ops:
        if o["op"] == "L":
            v = [re.sub(r"^.*?：", "", x) for x in o["f"][:4]]
            patch = {}
            import beauty
            be = {n[0]: n[1] for n in beauty.PRESETS.values()}
            if len(v) > 3 and v[3].strip() in be:
                patch["beauty"] = be[v[3].strip()]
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
        if o.get("no"):
            continue
        n = {"-": "刪減", "+": "救回", "=": "錯字", "/": "斷句", "C": "字卡", "A": "動畫", "P": "素材", "N": "缺圖建議", "S": "精華短片", "G": "專有名詞", "L": "風格", "X": "刪除", "E": "修改", "M": "移動", "Z": "音效", "H": "設計動畫", "K": "字幕顏色", "J": "設定", "V": "音量", "O": "調換順序", "I": "插入", "B": "配樂", "T": "取出聲音"}[o["op"]]
        cnt[n] = cnt.get(n, 0) + 1
    grp = {}
    for n in need:
        grp.setdefault(n["need"], []).append(n["id"])
    see = [o for o in ops if o["op"] in "CAPMZIH"]
    if found:
        cnt["找到的圖"] = len(found)
    res = {"found": found, "count": cnt, "bad": bad, "time": time.strftime("%m-%d %H:%M"), "task": TASKS[task][0], "changed": any(o["op"] != "N" for o in ops),
           "needs": [{"q": q, "ids": ids} for q, ids in grp.items()], "say": re.sub(r"```.*?```", "", text, flags=re.S).strip()[:1500] if task == "ask" else "",
           "go": ({"c": at(see[0])["c"], "t": at(see[0])["s"]} if see else None)}
    ST._write(os.path.join(_dir(work), "applied.json"), res)
    return res
