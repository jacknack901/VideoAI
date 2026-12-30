"""發佈文案：依各平台的規定寫標題、內文、標籤、章節。
長片 → YouTube、B 站；短影音 → YouTube Shorts、Instagram、Facebook、TikTok、B 站。
結果在 work\\post.json：{影片代號（main 或精華短片的 id）: {平台: {titles, pick, body, tags, keywords, chapters, warn}}}
每次都要放的固定內容（賣場連結、頻道介紹）依品牌記在 config\\post.json。

規定的來源（2026-12 查證，平台常改，改規定只要動 PLAT 和 RULES）：
- YouTube 說明：標題 100 字、說明 5000 字；標籤太多會被忽略、不相關會被下架；章節要從 00:00 開始、至少 3 個、每個至少 10 秒
- Instagram（@creators 2025-12）：每篇最多 5 個標籤
- Facebook 創作者部落格：不放連結、少用大寫、不超過 5 個標籤的說明表現最好；騙互動的寫法會降觸及
- TikTok：App 內最多 5 個標籤（2025-08 起）
- B 站（代號 bl，全部簡體）：標題 80 字、標籤 10 個、分區投稿後不能改（客服投稿常見問題）；簡介 250 字是開放平台的上限，網頁有時比較寬，照嚴的算。
  社區公約：導流的連結、二維碼算違規推廣；第三方商業推廣要做商業聲明；標題跟內容嚴重不符會被限制。
  「投幣、收藏、完播比較重要」「前 3 個標籤權重高」是創作者的整理，官方沒有公布比例
"""
import json
import os
import re
import subprocess
import time

import studio as ST

CONF = os.path.join(ST.BASE, "config", "post.json")
# n 名稱, title 有沒有獨立的標題欄, tmax 標題上限, tgood 建議長度, bmax 內文上限, hmax 標籤上限, hgood 建議幾個, link 能不能放連結, url 上傳頁
PLAT = {
    "yt": {"n": "YouTube 長片", "title": True, "tmax": 100, "tgood": 40, "bmax": 5000, "hmax": 15, "hgood": 3, "link": True, "url": "https://studio.youtube.com"},
    "yts": {"n": "YouTube Shorts", "title": True, "tmax": 100, "tgood": 40, "bmax": 5000, "hmax": 15, "hgood": 3, "link": True, "url": "https://studio.youtube.com"},
    "ig": {"n": "Instagram", "title": False, "tmax": 60, "tgood": 30, "bmax": 2200, "hmax": 5, "hgood": 5, "link": True, "url": "https://www.instagram.com"},
    "fb": {"n": "Facebook", "title": False, "tmax": 60, "tgood": 30, "bmax": 2200, "hmax": 5, "hgood": 3, "link": False, "url": "https://www.facebook.com/reels/create"},
    "bl": {"n": "B站", "title": True, "tmax": 80, "tgood": 28, "bmax": 250, "hmax": 10, "hgood": 10, "link": False, "url": "https://member.bilibili.com/platform/upload/video/frame"},
    "tt": {"n": "TikTok", "title": False, "tmax": 60, "tgood": 30, "bmax": 2200, "hmax": 5, "hgood": 4, "link": True, "url": "https://www.tiktok.com/tiktokstudio/upload"},
}
LONG, SHORT = ("yt", "bl"), ("yts", "ig", "fb", "tt", "bl")
RULES = {
    "yt": "yt（YouTube 長片）：titles 每個 20～40 字，觀眾會搜尋的詞放最前面 15 字內，後半給想點進來的理由。body 前兩行是最重要的（搜尋結果和展開前只看得到這裡）：用完整句子講清楚影片內容，自然帶到主要關鍵字；空一行後用 3～6 個短段落或重點寫影片裡真的有的內容，最後一句問觀眾一個具體問題。不要寫時間碼，不要堆關鍵字。tags 3 個。keywords 是後台標籤欄，8～15 個，放作品名、商品名、常見的別名和錯字。chapters 3～10 個，用逐字稿的行號標出每個主題開始的地方，第一個一定是第 1 行，相隔至少 20 秒，名稱 12 字內、要讓人想點。",
    "yts": "yts（YouTube Shorts）：titles 每個 12～35 字，關鍵詞放前面，一眼看懂這支在講什麼。body 2～3 句，講清楚內容、帶到關鍵詞。tags 3 個。keywords 5～10 個。",
    "ig": "ig（Instagram Reels）：titles 是內文的第一句，15～30 字，沒展開只看得到這句，要讓人停下來。body 接在後面 2～5 行短句，用大家會搜尋的詞描述內容，最後問一個跟內容有關、好回答的問題。tags 3～5 個，要具體（作品名、商品類型、愛好圈），不要 #viral #fyp 這種。",
    "fb": "fb（Facebook Reels）：titles 是第一句，15～30 字。body 1～3 句，像在跟朋友講話，補充影片沒講清楚的背景，最後可以問一個開放的問題。不放任何連結。tags 0～3 個。",
    "tt": "tt（TikTok）：titles 是第一句，12～25 字，直接講主題，用觀眾會搜尋的說法。body 1～2 句。tags 3～5 個，具體的主題，不要 #fyp #foryou #熱門。",
    "bl": "bl（B站，中國大陸）：這一份全部用簡體字和大陸的說法（影片→视频、公仔→手办、頻道→UP主），作品名、角色名用大陸通行的譯名，不要只是把別的平台轉成簡體，要重新寫給 B 站觀眾看。titles 每個 15～28 字，觀眾會搜尋的作品名或商品名放最前面，後半講清楚看完會得到什麼（結果、對比、實測、完整流程），可以有個人觀點，像 UP 主自己在講話；不能是標題黨，標題說的影片前 30 秒就要看得到。日圓、台幣要寫出幣別（日元、新台币），不然會被當成人民幣，數字不要換算。body 80～200 字：第一句講這支影片有什麼，再列 2～4 個影片裡真的有的重點，不放連結、帳號、聯絡方式、賣場名稱。tags 8～10 個，每個 10 字內，順序很重要：前 3 個放最精準的（作品名、商品名、內容類型），後面放大一點的圈子和同義詞，不要蹭無關的熱門詞。zone 是建議的分區，寫一個最接近的（例如 动画、游戏、知识、生活、科技数码、美食、时尚美妆、影视）。cmt 是置頂留言，1～3 句，補一個影片裡沒講完的細節，再問一個有人會想長篇回答的具體問題。不要用「最便宜」「全网第一」「国家级」「100%」這類絕對的廣告字眼，不要拿地區、國家做比較或開玩笑。",
}
PROMPT = """你是台灣的社群編輯，替下面這支影片寫發佈文案。寫完整、可以直接貼上的內容。

寫法：
- 只寫影片裡真的有的內容。價格、數量、名次照逐字稿，不能誇大、不能自己編。標題答應的東西，影片裡一定要看得到（標題不符會讓觀眾馬上離開，也違反平台規定）。
- 台灣繁體中文（只有 bl 用簡體），像真人講話。不要用「揭密」「震驚」「你絕對想不到」這種老套，不要整句驚嘆號，不要連續問句，表情符號全篇最多 1 個、不需要就不放。
- 不能騙互動：不寫「留言 +1」「tag 朋友」「按讚分享才能」「看到最後有驚喜」這類的話，平台會降低觸及。
- 不同平台要分開寫，不要複製同一段。
- 同一個平台的 3 個 titles 要用不同角度（例如：數字或結果、疑問、觀點），第 1 個放你最推薦的。
- 標籤不加 # 號、不要有空格，只放跟內容直接有關的。

各平台：
{rules}

{hint}影片名稱：{title}（{kind}，{total}）{brand}

逐字稿（行號 時間 內容）
{text}

只輸出一個 ```json 區塊，格式：
{{{shape}}}"""
SHAPE = {"bl": '"bl":{"titles":["","",""],"body":"","tags":[""],"zone":"","cmt":""}', "yt": '"yt":{"titles":["","",""],"body":"","tags":[""],"keywords":[""],"chapters":[[1,"名稱"]]}', "yts": '"yts":{"titles":["","",""],"body":"","tags":[""],"keywords":[""]}'}
BAIT_SC = re.compile(r"(?:点赞|关注|转发|投币|三连|评论).{0,8}(?:才能|就能|就送|抽奖|领取|解锁)|看到最后有")
LEAD = re.compile(r"https?://|www\.|[\w-]+\.(?:com|tw|cn|net|shop)\b|微信|vx|加群|群号|QQ|\bline\b|telegram|whats|蝦皮|虾皮|淘宝|闲鱼|私信(?:我|领)|扫码|二维码|電話|电话", re.I)
ABS = re.compile(r"国家级|全网最|全网第一|史上最|最便宜|最低价|最好的|第一品牌|100[%％]|百分之百|绝对正品|顶级")
BAIT = re.compile(r"留言\s*[「\"]?\s*[+＋]\s*1|留言.{0,4}(?:就送|領取|抽獎)|(?:tag|標記|標註)\s*(?:一個|你的|三個|\d個)?.{0,4}(?:朋友|好友)|(?:按讚|分享|追蹤|訂閱).{0,6}(?:才能|就能|就可以|即可|就送)|看到最後有", re.I)


def _p(work):
    return os.path.join(work, "post.json")


def foot(brand):
    return (ST._read(CONF, {}) or {}).get(brand or "_", {})


def set_foot(brand, d):
    al = ST._read(CONF, {}) or {}
    al[brand or "_"] = {k: str(v)[:1500] for k, v in d.items() if k in PLAT}
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    ST._write(CONF, al)


# ------------------------------------------------------------------ 時間
def shifts(ctx):
    """成品比主影片多出來的地方：[(主影片時間, 多幾秒)]（插入片段、片頭）"""
    import finish
    out, mk = [], ST._read(os.path.join(ctx["work"], "marks.json"), [])
    al = ST._read(os.path.join(ctx["work"], "assets.json"), {})
    for m in mk:
        if m.get("kind") == "insert" and m.get("key") in al:
            t = ctx["total"] if m.get("end") else ST.mark_time(ctx["spans"], m["c"], m["t"])
            out.append((ctx["total"] if t is None else t, float(m.get("dur") or 2)))
    _, brand, _ = finish.settings(ctx["job"], ctx["kind"])
    f = finish.asset(ctx["job"].get("brand"), (brand.get("intro") or {}).get(ctx["kind"]))
    if f:
        d = 3.0
        if f.lower().endswith((".mp4", ".mov", ".webm", ".mkv")):
            d = float(subprocess.run([ST.FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip() or 0)
        im = next((m for m in mk if m.get("kind") == "intro"), None)
        t = ST.mark_time(ctx["spans"], im["c"], im["t"]) if im else None
        out.append((t if t and t > .5 else 0.0, d))
    return sorted(out)


def stamp(t, total):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if total >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def chapters(ctx, chs):
    """存的是逐字稿位置，每次打開都重新算成品時間，之後再剪也會對。不符合 YouTube 規定就不列"""
    import music
    sh = shifts(ctx)
    total = ctx["total"] + sum(d for _, d in sh)
    al = []
    for c in chs or []:
        o = music.seg_out(ctx["spans"], c)
        if o is not None:
            al.append((o + sum(d for t, d in sh if t <= o + .05), c["n"]))
    al.sort()
    out = []
    for t, n in al:
        t = 0.0 if not out else t
        if out and t - out[-1][0] < 10:                          # 每個章節至少 10 秒
            continue
        out.append((t, n))
    while out and total - out[-1][0] < 10:
        out.pop()
    return [f"{stamp(t, total)} {n}" for t, n in out] if len(out) >= 3 else []


# ------------------------------------------------------------------ 影片清單
def targets(ctx):
    out = [{"id": "main", "n": "這支影片", "kind": ctx["kind"], "plats": list(SHORT if ctx["kind"] == "short" else LONG)}]
    for x in ST._read(os.path.join(ctx["work"], "shorts.json"), {}).get("items", []) if ctx["kind"] != "short" else []:
        out.append({"id": x["id"], "n": "精華：" + x["title"], "kind": "short", "plats": list(SHORT), "s": x})
    return out


def state(job_path):
    ctx = ST.context(job_path)
    data = ST._read(_p(ctx["work"]), {})
    for t in data.values():
        for p in ("yt", "bl"):
            if t.get(p):                                         # B 站沒有自己的章節就沿用 YouTube 的，放在置頂留言
                ch = t[p].get("chapters") or (t.get("yt") or {}).get("chapters")
                t[p]["chap"] = [_sc(x) if p == "bl" else x for x in chapters(ctx, ch)]
    return {"plats": PLAT, "targets": [{k: v for k, v in t.items() if k != "s"} for t in targets(ctx)], "data": data, "foot": foot(ctx["job"].get("brand")), "brand": ctx["job"].get("brand") or "", "ai": used_ai(ctx["work"])}


def used_ai(work):
    """影片裡有沒有 AI 產生的配音、畫面 → 投稿要不要勾聲明"""
    out = []
    if ST._read(os.path.join(work, "voice.json"), {}).get("patches"):
        out.append("配音")
    al = ST._read(os.path.join(work, "assets.json"), {})
    ks = [m.get("key") for m in ST._read(os.path.join(work, "marks.json"), []) if m.get("kind") == "insert"]
    ks += [p.get("key") for p in ST._read(os.path.join(work, "placements.json"), []) if p.get("source") != "removed"]
    if any(os.path.basename((al.get(k) or {}).get("path") or "").startswith("AI_") for k in ks):
        out.append("圖片或影片")
    return out


def _sc(t):
    import cover
    return cover.sc(t)


def save(job_path, tid, plat, d):
    p = _p(os.path.join(os.path.dirname(os.path.abspath(job_path)), "work"))
    al = ST._read(p, {})
    cur = al.setdefault(tid, {}).setdefault(plat, {})
    cur.update({k: d[k] for k in ("titles", "pick", "body", "tags", "keywords", "nochap", "zone", "cmt") if k in d})
    ST._write(p, al)


# ------------------------------------------------------------------ 產生
def tidy(plat, x, said, sents):
    """Claude 的回答 → 符合規定的內容。超過上限的直接改掉，拿不準的列在 warn"""
    P, warn = PLAT[plat], []
    s = lambda v: re.sub(r"[<>]", "", str(v or "")).strip()  # noqa: E731   YouTube 不收角括號
    if plat == "bl":                                             # 保險：漏掉的繁體字一起換掉
        x = {k: [_sc(str(i)) for i in v] if isinstance(v, list) and k != "chapters" else _sc(v) if isinstance(v, str) else v for k, v in x.items()}
    titles = [t for t in (re.sub(r"\s*#[^\s#，。！？、,!?]+", "", s(t)).replace("\n", " ") for t in x.get("titles") or []) if t]
    titles = [t if len(t) <= P["tmax"] else t[:P["tmax"]].rstrip("，、 ") for t in titles][:3]
    if not titles:
        raise ValueError(f"{P['n']} 沒有寫出標題，請再按一次")
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in s(x.get("body")).split("\n")))
    body = re.sub(r"(?:(?<=\s)|^)#[^\s#]+", "", body).strip()          # 標籤統一放最後
    if not P["link"]:
        body = re.sub(r"https?://\S+|www\.\S+", "", body).strip()
    clean = lambda al, n: list(dict.fromkeys(t for t in (re.sub(r"[\s#＃,，。.!！?？/&-]+", "", s(t)) for t in al or []) if t and not re.fullmatch(r"fyp|foryou|foryoupage|viral|熱門|推薦", t, re.I)))[:n]  # noqa: E731
    tags = clean(x.get("tags"), 10 if plat == "bl" else min(P["hmax"], 5))
    kw, n = [], 0
    for k in dict.fromkeys(re.sub(r"[,，<>#]", " ", s(k)).strip() for k in x.get("keywords") or []):
        if k and n + len(k) + 1 <= 480:                          # 後台標籤欄合計 500 字
            kw.append(k)
            n += len(k) + 1
    num = lambda t: set(re.findall(r"\d+", re.sub(r"(?<=\d)[,，](?=\d)", "", t)))  # noqa: E731
    miss = sorted(n for n in num(" ".join(titles) + body) - said if len(n) > 1)
    if miss:
        warn.append("這些數字影片裡沒聽到，發佈前確認一下：" + "、".join(miss[:6]))
    if BAIT.search(" ".join(titles) + body):
        warn.append("有像在騙互動的寫法，平台可能會降低觸及")
    if plat == "bl":
        cmt = re.sub(r"https?://\S+|www\.\S+", "", s(x.get("cmt"))).strip()[:500]
        tags = [t for t in tags if len(t) <= 20]
        a = " ".join(titles) + body + cmt
        if len(body) > P["bmax"]:                                # 在句子結尾切
            body = re.match(r".*[。！？\n]|.*", body[:P["bmax"]], re.S).group(0).strip()
        for rx, m in ((LEAD, "有連結、帳號或賣場的字，B 站會當成導流：{}"), (ABS, "廣告法不能用的絕對字眼，建議換掉：{}"), (BAIT_SC, "像在騙互動的寫法：{}")):
            hit = list(dict.fromkeys(h.group(0) for h in rx.finditer(a)))
            if hit:
                warn.append(m.format("、".join(hit[:4])))
    out = {"titles": titles, "pick": 0, "body": body, "tags": tags, "keywords": kw, "warn": warn, "time": time.strftime("%m-%d %H:%M")}
    if plat == "bl":
        out.update(cmt=cmt, zone=s(x.get("zone"))[:20])
    if plat == "yt" or x.get("chapters"):
        ch = []
        for c in x.get("chapters") or []:
            try:
                i, n = int(c[0]) - 1, s(c[1])[:30]
            except (TypeError, ValueError, IndexError):
                continue
            if 0 <= i < len(sents) and n:
                ch.append({"c": sents[i]["c"], "t": sents[i]["t"], "n": n})
        out["chapters"] = ch
    return out


def spoken(t):
    """講出來的中文數字 → 阿拉伯數字：兩萬四千 → 24000、2萬4 → 24000、5.5萬 → 55000"""
    D, U, out = {c: i for i, c in enumerate("零一二三四五六七八九")}, {"十": 10, "百": 100, "千": 1000}, set()
    D.update({"兩": 2, "两": 2, "〇": 0})
    for m in re.findall(r"[零〇一二兩两三四五六七八九十百千萬万\d.]{2,}", re.sub(r"(?<=\d)[,，](?=\d)", "", t)):
        tot, sec, n, last = 0, 0, None, 1
        for x in re.findall(r"\d+(?:\.\d+)?|[^\d.]", m):
            if x in D:
                n = D[x]
                last = 1 if n == 0 else last                     # 零後面的不是省略單位
            elif x[0].isdigit():
                n = float(x)
            elif x in U:
                sec += (1 if n is None else n) * U[x]
                n, last = None, U[x]
            else:                                                # 萬
                tot, sec, n, last = (sec + (n or 0) or 1) * 10000, 0, None, 10000
        out.add(str(round(tot + sec + (n or 0) * (last // 10 if last > 1 and (n or 0) < 10 else 1))))
    return out


def make(job_path, tid="main", plats=None, hint="", say=lambda m: None):
    import claude_call as CC
    import music
    if not CC.status().get("ok"):
        raise RuntimeError("還沒登入 Claude，請到剪輯器右邊的「Claude」登入，只要一次")
    ctx = ST.context(job_path)
    t = next((x for x in targets(ctx) if x["id"] == tid), None)
    if not t:
        raise ValueError("找不到這支短片，請重新整理")
    pl = [p for p in (plats or t["plats"]) if p in t["plats"]]
    sents, total = music.sentences(ctx), ctx["total"]
    if t.get("s"):
        sp = ST.slice_spans(ctx["spans"], t["s"])
        if not sp:
            raise ValueError("這段短片的開頭或結尾已經被剪掉了，請重新找精華")
        a = ST.out_time(ctx["spans"], sp[0][0], sp[0][1]) or 0.0
        total = sum(e - s for _, s, e in sp)
        sents = [s for s in sents if a - .3 <= s["o"] < a + total]
    if not sents:
        raise ValueError("影片裡還沒有字幕，先做粗剪或上字幕")
    say("Claude 寫文案中…")
    job = ctx["job"]
    text = "\n".join(f"{i + 1} {music.mmss(s['o'])} {s['text']}" for i, s in enumerate(sents))
    pr = PROMPT.format(rules="\n".join(RULES[p] for p in pl), hint=f"這次特別要求：{hint.strip()[:300]}\n\n" if hint.strip() else "", title=t["s"]["title"] if t.get("s") else job.get("title", ""),
                       kind="長片" if t["kind"] != "short" else "短影音", total=music.mmss(total), brand=f"　頻道：{job['brand']}" if job.get("brand") else "", text=text,
                       shape=",\n".join(SHAPE.get(p) or f'"{p}":{{"titles":["","",""],"body":"","tags":[""]}}' for p in pl))
    if "bl" in pl and t["kind"] != "short" and "yt" not in pl and not ((ST._read(_p(ctx["work"]), {}).get(tid) or {}).get("yt") or {}).get("chapters"):
        pr += '\nbl 再多給一個 "chapters":[[1,"名称"]]，3～8 個，用逐字稿的行號標出每個主題開始的地方，第一個是第 1 行，相隔至少 20 秒，名稱 12 字內。'
    ans, use = CC.call(pr, "發佈文案", system="你是資深社群編輯。只輸出使用者要求的 JSON，不要解釋。")
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", ans, re.S) or re.search(r"(\{.*\})", ans, re.S)
    try:
        d = json.loads(m.group(1), strict=False)
    except (AttributeError, ValueError):
        raise ValueError("Claude 的回答格式不對，請再按一次") from None
    said = set(re.findall(r"\d+", re.sub(r"(?<=\d)[,，\s](?=\d)", "", " ".join(s["text"] for s in sents) + " " + (job.get("title") or ""))))
    raw = " ".join(s["text"] for s in sents)
    said |= set(re.findall(r"\d+", raw)) | spoken(raw)
    al = ST._read(_p(ctx["work"]), {})
    n = 0
    for p in pl:
        if isinstance(d.get(p), dict):
            al.setdefault(tid, {})[p] = tidy(p, d[p], said, sents)
            n += 1
    if not n:
        raise ValueError("Claude 沒有寫出文案，請再按一次")
    ST._write(_p(ctx["work"]), al)
    return n, use
