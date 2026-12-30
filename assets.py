"""VideoAI 素材：把素材全部丟進專案的「素材」資料夾，自動辨識、配到該出現的句子，並提示缺什麼。

1. 看圖 AI（Qwen3-VL，本機）認出每個圖片 / 影片：種類、名稱、盒子上的字
2. 比對逐字稿：名稱直接比對 → 比不到的再請文字 AI 判斷
3. 依種類決定呈現：商品圖/官方圖/截圖＝子母畫面（白框），海報＝全螢幕，影片＝全螢幕切換
4. 文字 AI 讀逐字稿，列出「這裡該有畫面」的地方，和已配好的素材比對 → 缺少清單

結果：work/assets.json（辨識結果快取）、work/placements.json（放在哪）、work/asset_report.json（缺什麼）
python assets.py <project>/job.json
"""
import base64
import difflib
import hashlib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import proofread as PR  # noqa: E402

VISION = os.environ.get("VIDEOAI_VLM", "qwen3-vl:8b")
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
IMG = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
VID = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
MODE = {"product": "pip", "art": "pip", "screenshot": "pip", "logo": "pip",
        "poster": "full", "broll": "full", "other": "pip"}
KIND_ZH = {"product": "商品圖", "art": "官方圖/角色圖", "screenshot": "截圖", "logo": "Logo",
           "poster": "海報/活動圖", "broll": "B 畫面影片", "other": "其他"}
PUNCT = PR.PUNCT


def norm(t):
    return re.sub(PUNCT, "", t or "").lower()


def asset_dir(proj):
    d = os.path.join(proj, "素材")
    os.makedirs(d, exist_ok=True)
    return d


def file_key(p):
    st = os.stat(p)
    return hashlib.md5(f"{p}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")).hexdigest()[:12]


def dur(p):
    try:
        return float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                    capture_output=True, text=True).stdout)
    except ValueError:
        return 0.0


def frames(p, work, key, is_video):
    """small jpgs for the AI and the editor thumbnails."""
    tdir = os.path.join(work, "asset_thumbs")
    os.makedirs(tdir, exist_ok=True)
    out = []
    times = [0.0]
    if is_video:
        d = dur(p)
        times = [d * x for x in (0.2, 0.5, 0.8)] if d > 1 else [0.0]
    for i, t in enumerate(times):
        f = os.path.join(tdir, f"{key}_{i}.jpg")
        if not os.path.exists(f):
            cmd = [FF, "-y", "-loglevel", "error"] + (["-ss", f"{t:.2f}"] if is_video else []) + \
                  ["-i", p, "-frames:v", "1", "-vf", "scale='min(768,iw)':-2", f]
            subprocess.run(cmd)
        if os.path.exists(f):
            out.append(f)
    return out


# ------------------------------------------------------------------ AI calls
def vlm_ok():
    import brain
    return brain.usable() if brain.only() else local_vlm()


def local_vlm():
    try:
        tags = json.load(PR._NO_PROXY.open(PR.OLLAMA + "/api/tags", timeout=3))
        return any(m["name"].split(":")[0] == VISION.split(":")[0] for m in tags.get("models", []))
    except Exception:  # noqa: BLE001
        return False


def ask_vision(prompt, images):
    import brain
    if brain.only():                                         # 只用真的 Claude，不換成本機的
        return brain.ask(prompt, "看圖", images)
    body = {"model": VISION, "stream": False, "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt + "\n/no_think",
                          "images": [base64.b64encode(open(f, "rb").read()).decode() for f in images]}]}
    last = None
    for extra in ({"think": False, "format": "json"}, {"format": "json"}, {}, {"options": {"temperature": 0, "num_ctx": 8192}}):      # 最後一種：圖太多字太長，放不進預設的長度
        try:
            out = PR._post({**body, **extra})
            return re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def ask_text(prompt):
    return PR.ask(prompt)


def first_json(out):
    out = re.sub(r"```(?:json)?", "", out or "")
    m = re.search(r"[\{\[].*[\}\]]", out, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


VISION_PROMPT = """這是台灣公仔／一番賞／玩具頻道要用在影片裡的素材{video}。檔名：{name}
請辨識並只輸出 JSON：
{{"kind": "product|art|poster|screenshot|logo|broll|other",
  "title": "最精簡的名稱，例如：進擊的巨人 鎧之巨人 A賞",
  "names": ["作品名", "角色名", "商品名或賞別", "店名"],
  "text": "畫面上看得到的重要文字（盒子、海報上的字）",
  "desc": "一句話描述畫面"}}
kind 的意思：product＝公仔/商品實物照片；art＝官方圖/角色插圖；poster＝活動海報、價目、宣傳圖；screenshot＝網頁或 App 截圖；logo＝標誌；broll＝實拍畫面（影片）；other＝其他。
用台灣繁體中文。"""


SEEN = {}


def look_all(files, work, cache, prog, log):
    """登入 Claude 時：還沒看過的素材 6 個一組一起看"""
    todo = [f for f in files if not cache.get(file_key(f)) or cache[file_key(f)].get("raw")]
    SEEN.clear()
    if not todo or not PR.big():
        return
    import brain
    for b in range(0, len(todo), 6):
        part = todo[b:b + 6]
        prog(.55 * b / len(todo), f"Claude 看素材 {b + 1}～{b + len(part)}／{len(todo)}")
        rows = [(os.path.basename(f), v := os.path.splitext(f)[1].lower() in VID, frames(f, work, file_key(f), v)) for f in part]
        try:
            for i, x in brain.look(rows, VISION_PROMPT.format(name="看下面的清單", video="")).items():
                if 0 <= i < len(part):
                    SEEN[file_key(part[i])] = x
        except RuntimeError as e:
            log(f"Claude 看素材沒有完成：{e}")
            return


def recognise(path, work, key, cache):
    """what is this asset? (cached per file)"""
    old = cache.get(key)
    if old and not old.get("raw"):                             # raw：直接拖進來、還沒讓 AI 看過的
        return old
    ext = os.path.splitext(path)[1].lower()
    is_video = ext in VID
    thumbs = frames(path, work, key, is_video)
    info = {"file": os.path.basename(path), "path": path, "key": key, "type": "video" if is_video else "image",
            "thumb": os.path.relpath(thumbs[0], work).replace("\\", "/") if thumbs else None,
            "dur": round(dur(path), 2) if is_video else None}
    stem = os.path.splitext(os.path.basename(path))[0]
    guess = {"kind": "broll" if is_video else "other", "title": stem, "names": [stem], "text": "", "desc": ""}
    if SEEN.get(key):                                            # look_all 已經一次看好了
        guess.update({k: SEEN[key][k] for k in ("kind", "title", "names", "text", "desc") if k in SEEN[key]})
        info["ai"] = True
    elif thumbs and vlm_ok():
        try:
            raw = ask_vision(VISION_PROMPT.format(name=info["file"], video="（影片，以下是其中幾張畫面）" if is_video else ""),
                             thumbs)
            j = first_json(raw)
            if isinstance(j, dict):
                guess.update({k: j[k] for k in ("kind", "title", "names", "text", "desc") if k in j})
                info["ai"] = True
        except Exception as e:  # noqa: BLE001
            info["ai_error"] = str(e)[:200]
    if is_video:
        guess["kind"] = "broll"
    if guess.get("kind") not in MODE:
        guess["kind"] = "other"
    if not isinstance(guess.get("names"), list):
        guess["names"] = [str(guess.get("names"))]
    try:
        import opencc
        cc = opencc.OpenCC("s2twp")
        for k in ("title", "text", "desc"):
            guess[k] = cc.convert(str(guess.get(k) or ""))
        guess["names"] = [cc.convert(str(n)) for n in guess["names"] if n]
    except Exception:  # noqa: BLE001
        pass
    info.update(guess)
    if old:
        info = {**{k: v for k, v in old.items() if k != "raw"}, **info}
    cache[key] = info
    return info


# ------------------------------------------------------------------ matching
def sentences(proj):
    """kept sentences with corrected text, in output order."""
    work = os.path.join(proj, "work")
    sys.path.insert(0, BASE)
    import roughcut as R
    phrases = json.load(open(os.path.join(work, "phrases.json"), encoding="utf-8"))
    edl_p = os.path.join(work, "edl_final.json")
    edl = json.load(open(edl_p, encoding="utf-8")) if os.path.exists(edl_p) else {}
    R.apply_edl(phrases, edl)
    PR.apply_to_phrases(phrases, work)
    out = []
    for p in phrases:
        ws = [w for w, k in zip(p["words"], p["wkeep"]) if k]
        if p["status"] == "K" and ws:
            out.append({"id": p["id"], "c": p["c"], "s": ws[0]["s"], "e": ws[-1]["e"],
                        "text": "".join(PR.word_text(w) for w in ws)})
    return out


def split_names(names):
    """'進擊的巨人 鎧之巨人 A賞' -> ['進擊的巨人', '鎧之巨人', 'A賞'] (plus the whole string)."""
    out = []
    for n in names:
        n = re.sub(r"\.(jpe?g|png|webp|gif|bmp|mp4|mov|m4v|mkv|webm)$", "", str(n or ""), flags=re.I)
        out.append(n)
        out += [x for x in re.split(r"[\s、,，/|_\-]+", n) if x and x != n]
    seen, res = set(), []
    for n in out:
        k = norm(n)
        if len(k) >= 2 and k not in seen and not re.fullmatch(r"(img|dsc|dscf|dji|mvimg|pxl|screenshot|photo|image|line|messageimage)?[_\d]*", k.replace("_", "")):
            seen.add(k)
            res.append(n)
    return res


def name_score(names, text):
    """how well do the asset's names appear in a sentence (tolerates small ASR differences).
    every matching name adds up, so the sentence that mentions MORE of the asset's names wins."""
    t = norm(text)
    total = 0.0
    for n in split_names(names):
        n = norm(n)
        if n in t:
            total += 1.0 + min(len(n), 8) / 8
            continue
        L, best = len(n), 0.0
        if L >= 3:
            for i in range(0, max(1, len(t) - L + 1)):
                r = difflib.SequenceMatcher(None, n, t[i:i + L], autojunk=False).ratio()
                best = max(best, r)
        if best >= 0.75:
            total += best
    return total


def eff(a):
    """what the asset is, with the user's corrections taking priority over the AI's guess."""
    title = a.get("user_title") or a.get("title") or a.get("file")
    kind = a.get("user_kind") or a.get("kind") or "other"
    names = [title] if a.get("user_title") else [title] + list(a.get("names") or [])
    return title, kind, [n for n in names if n], a.get("user_note") or ""


def note_rules(note):
    """plain-language instructions → placement hints.
    例：「講到A賞時放」「開頭全螢幕」「放片尾」「不要用」「子母畫面 6秒」「這是鎧之巨人的盒子」"""
    n = note or ""
    r = {}
    if re.search(r"不要用|不用|不要放|別用|刪掉", n):
        r["skip"] = True
    if re.search(r"開頭|片頭|一開始|最前面|開場", n):
        r["where"] = "start"
    elif re.search(r"結尾|片尾|最後面|最後的時候|收尾", n):
        r["where"] = "end"
    if re.search(r"全螢幕|全屏|整個畫面|滿版", n):
        r["mode"] = "full"
    elif re.search(r"子母|小視窗|小畫面|旁邊|角落", n):
        r["mode"] = "pip"
    m = re.search(r"(\d+(?:\.\d+)?)\s*秒", n)
    if m:
        r["dur"] = float(m.group(1))
    m = re.search(r"[「『\"“](.+?)[」』\"”]", n) or re.search(r"(?:講到|提到|說到|介紹|出現)\s*([^，。,\s時的]{2,16})", n)
    if m:
        r["say"] = m.group(1).strip()
    return r


def best_sentence(terms, sents):
    """the sentence that actually SAYS one of the names (exact or sound-alike). None if nobody says it."""
    try:
        import fuzzy
        ok = fuzzy.ready()
    except Exception:  # noqa: BLE001
        ok = False
    best, bs = None, 0.0
    for s in sents:
        t = norm(s["text"])
        sc = 0.0
        for term in terms:
            tt = norm(term)
            if len(tt) < 2:
                continue
            if tt in t:
                sc = max(sc, len(tt) + 1.0)
            elif ok:
                if fuzzy.find(t, tt):
                    sc = max(sc, len(tt) + 0.5)
                else:
                    k = fuzzy.overlap(t, tt)
                    if k >= max(2, int(len(tt) * 0.6)):
                        sc = max(sc, float(k))
        if sc > bs:
            best, bs = s, sc
    return best, bs


def place_one(a, sents, log, use_ai=True):
    """-> placement dict, or None (= 找不到講到它的地方，留給你手動放；不亂猜)"""
    title, kind, names, note = eff(a)
    r = note_rules(note)
    if r.get("skip") or not sents:
        return None
    s, how = None, ""
    if r.get("where") == "start":
        s, how = sents[0], "照你的說明：開頭"
    elif r.get("where") == "end":
        s, how = sents[-1], "照你的說明：結尾"
    elif r.get("say"):
        s, sc = best_sentence([r["say"]], sents)
        how = f"照你的說明：講到「{r['say']}」"
    if s is None:
        s, sc = best_sentence(names + split_names(names), sents)
        how = "講到「" + title + "」的地方" if s else ""
    if s is None and use_ai and note and PR.ollama_ok():
        # only when you told it what to do: let the local AI read your instruction
        step = 500 if PR.big() else 60
        for b in range(0, len(sents), step):
            chunk = sents[b:b + step]
            prompt = ("影片逐字稿如下。使用者說明了這個素材要放在哪裡，請找出最符合的那一句。\n"
                      f"素材：{title}（{KIND_ZH.get(kind, '')}）\n使用者說明：{note}\n"
                      + "\n".join(f"{x['id']}: {x['text']}" for x in chunk)
                      + '\n只輸出 JSON：{"id": 句子編號}；這幾句都不符合就輸出 {"id": null}')
            try:
                j = first_json(ask_text(prompt))
                v = j.get("id") if isinstance(j, dict) else None
                byid = {x["id"]: x for x in chunk}
                if v is not None and int(re.sub(r"\D", "", str(v)) or -1) in byid:
                    s, how = byid[int(re.sub(r"\D", "", str(v)))], "AI 照你的說明判斷"
                    break
            except Exception as e:  # noqa: BLE001
                log(f"AI 配位失敗 {a['file']}：{e!r}")
    if s is None:
        log(f"未配位（逐字稿裡沒有講到「{title}」，請手動放或在說明寫要放哪）：{a['file']}")
        return None
    mode = r.get("mode") or MODE.get(kind, "pip")
    sec = r.get("dur") or ((a.get("dur") or 5) if a["type"] == "video" else (5 if mode == "full" else 4))
    log(f"配位：{a['file']}（{title}）→ #{s['id']}（{how}）{s['text'][:30]}")
    return {"key": a["key"], "pid": s["id"], "mode": mode, "dur": round(min(max(sec, 1.5), 30), 1),
            "how": how, "source": "auto"}


def place(assets, sents, log):
    out = []
    for a in assets:
        p = place_one(a, sents, log)
        if p:
            out.append(p)
    return out


NEEDS_PROMPT = """這是台灣公仔／一番賞頻道影片的逐字稿片段。請找出「觀眾在這句需要看到某個具體東西的畫面」的句子，
例如介紹某個公仔／賞別、提到某個作品、活動、店面、價目表、網站。一般閒聊、心得、沒有具體東西的句子不要列。
只輸出 JSON 陣列：[{{"id": 句子編號, "need": "應該出現的畫面（例如：鎧之巨人 A賞 公仔照片）", "kind": "product|art|poster|screenshot|broll", "keywords": ["名稱"]}}]
逐字稿：
{lines}"""


def needs(sents, log, progress=None):
    import brain
    if not PR.ollama_ok():
        return []
    out = []
    step = 500 if PR.big() else 40
    for b in range(0, len(sents), step):
        chunk = sents[b:b + step]
        ids = {s["id"] for s in chunk}
        try:
            j = first_json(ask_text(NEEDS_PROMPT.format(lines="\n".join(f"{s['id']}: {s['text']}" for s in chunk))))
            if isinstance(j, dict):
                j = next((v for v in j.values() if isinstance(v, list)), [])
            for x in j or []:
                try:
                    i = int(re.sub(r"\D", "", str(x.get("id"))))
                except (ValueError, AttributeError):
                    continue
                if i in ids and x.get("need"):
                    out.append({"id": i, "need": str(x["need"]), "kind": x.get("kind", "product"),
                                "keywords": [str(k) for k in (x.get("keywords") or []) if k]})
        except brain.NoClaude:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"缺素材分析失敗：{e!r}")
        if progress:
            progress(min(1.0, (b + step) / max(len(sents), 1)))
    return out


def missing(need_list, placements, assets, sents):
    byk = {a["key"]: a for a in assets}
    order = {s["id"]: i for i, s in enumerate(sents)}
    res = []
    for n in need_list:
        ok = False
        for pl in placements:
            a = byk.get(pl["key"])
            if not a or pl["pid"] not in order or n["id"] not in order:
                continue
            if pl["pid"] == n["id"]:
                ok = True
                break
            near = abs(order[pl["pid"]] - order[n["id"]]) <= 3
            names = [a.get("title", "")] + list(a.get("names") or [])
            kw_hit = any(name_score(names, k) >= 0.8 for k in n["keywords"]) if n["keywords"] else False
            if (near and (kw_hit or not n["keywords"])) or (kw_hit and abs(order[pl["pid"]] - order[n["id"]]) <= 12):
                ok = True
                break
        if not ok:
            res.append(n)
    # one line per thing: merge needs that talk about the same keywords
    seen, merged = set(), []
    for n in res:
        k = norm("".join(n["keywords"])) or norm(n["need"])
        if k in seen:
            continue
        seen.add(k)
        merged.append(n)
    return merged


# ------------------------------------------------------------------ suggestions (你來選)
TIER = re.compile(r"(?<![A-Za-z])([A-La-l])\s*賞|最後賞|雙重賞|(第\s*[一二三四五六七八九十\d]+\s*名)")


def rule_needs(sents, terms):
    """no AI needed: a sentence that says a known name (glossary / brand / asset) or a prize tier needs a picture.
    第九名 → the name said in the next sentences;  B賞 → the series said just before (魔法少年賈修 B賞)."""
    terms = sorted({t for t in terms if len(norm(t)) >= 2}, key=len, reverse=True)
    skip = {"一番賞", "最後賞"}                 # 品牌名、店名不用配圖
    for bj in glob.glob(os.path.join(BASE, "brands", "*", "brand.json")):
        try:
            with open(bj, encoding="utf-8") as f:
                b = json.load(f)
            skip |= {b.get("name", ""), *(b.get("keywords") or []), *(p.get("name", "") for p in b.get("people") or [])}
        except (OSError, ValueError):
            pass

    def names_in(t):
        ns = [x for x in terms if x in t and x not in skip]
        return [x for x in ns if not any(x != y and x in y for y in ns)]   # keep the longest form
    found = [names_in(x["text"]) for x in sents]
    out, ctx, ctx_i = [], None, -99
    for i, x in enumerate(sents):
        names = found[i]
        if names:
            ctx, ctx_i = names[0], i
        m = TIER.search(x["text"])
        kw = names[:2]
        if m:
            tier = m.group(0).replace(" ", "")
            if tier.startswith("第"):                       # ranking: the item is named now or right after
                ahead = next((found[j][:2] for j in range(i, min(i + 3, len(sents))) if found[j]), [])
                kw = ahead + [tier]
            else:
                if not names and ctx and i - ctx_i <= 4:
                    kw = [ctx]
                kw = kw + [tier.upper() if len(tier) == 2 else tier]
        if kw:
            out.append({"id": x["id"], "need": "、".join(kw) + " 的圖片", "kind": "product", "keywords": kw, "rule": True})
    return out


def suggestions(proj, job):
    """places that should show a picture, each with: what to search, and which of your assets could fit."""
    work = os.path.join(proj, "work")
    sents = sentences(proj)
    order = {x["id"]: i for i, x in enumerate(sents)}
    byid = {x["id"]: x for x in sents}
    cache_p = os.path.join(work, "assets.json")
    cache = json.load(open(cache_p, encoding="utf-8")) if os.path.exists(cache_p) else {}
    assets = list(cache.values())
    pp = os.path.join(work, "placements.json")
    pls = [x for x in (json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else []) if x.get("source") != "removed"]
    placed = {x["key"] for x in pls}
    rp = os.path.join(work, "asset_report.json")
    ai = (json.load(open(rp, encoding="utf-8")).get("needs") or []) if os.path.exists(rp) else []
    terms = PR.glossary_terms(job, work)
    for a in assets:
        terms += [x for x in re.split(r"[\s、,，/]+", eff(a)[0]) if len(x) >= 2]
    found = {}
    cp_ = os.path.join(work, "claude", "needs.json")            # Claude 挑的缺圖優先
    cl = json.load(open(cp_, encoding="utf-8")) if os.path.exists(cp_) else []
    for n in cl + rule_needs(sents, terms) + ai:      # one per sentence; rule-based (names) first
        if n["id"] in byid and n["id"] not in found:
            found[n["id"]] = n
    dp = os.path.join(work, "suggest_dismissed.json")
    dismissed = set(json.load(open(dp, encoding="utf-8"))) if os.path.exists(dp) else set()
    out, last_q = [], {}
    for pid in sorted(found, key=lambda i: order[i]):
        n = found[pid]
        if str(pid) in dismissed:
            continue
        q = " ".join(dict.fromkeys(n["keywords"])) or n["need"]
        if n["keywords"] and all(TIER.fullmatch(k) for k in n["keywords"]):
            q += " 一番賞"          # only a prize tier was said: give the search some context
        if q in last_q and order[pid] - last_q[q] <= 4:     # same thing again a moment later → one suggestion
            continue
        last_q[q] = order[pid]
        here = [x for x in pls if x.get("pid") in order and abs(order[x["pid"]] - order[pid]) <= 1]
        cands = []
        for a in assets:
            title, kind, names, _ = eff(a)
            sc, named = 0, False
            for k in n["keywords"]:
                tier = bool(TIER.fullmatch(k))
                for nm in names:
                    if norm(k) and (norm(k) in norm(nm) or norm(nm) in norm(k)):
                        sc += 1 if tier else 2
                        named = named or not tier
            if not named and any(not TIER.fullmatch(k) for k in n["keywords"]):
                sc = 0                                        # a name was asked for: tier alone is not enough
            if sc:
                cands.append((sc, a["key"] not in placed, a["key"], title))
        cands.sort(reverse=True)
        s = byid[pid]
        out.append({"id": pid, "c": s["c"], "s": s["s"], "text": s["text"], "need": n["need"], "query": q,
                    "done": [x["key"] for x in here], "cands": [{"key": k, "title": t} for _, _, k, t in cands[:3]]})
    return out[:80]


def add_file(proj, path, title, kind="product", **more):
    """a picture you added from a suggestion: register it without asking the AI (you already said what it is)."""
    work = os.path.join(proj, "work")
    cache_p = os.path.join(work, "assets.json")
    cache = json.load(open(cache_p, encoding="utf-8")) if os.path.exists(cache_p) else {}
    key = file_key(path)
    is_video = os.path.splitext(path)[1].lower() in VID
    th = frames(path, work, key, is_video)
    cache[key] = {"file": os.path.basename(path), "path": path, "key": key, "type": "video" if is_video else "image",
                  "thumb": os.path.relpath(th[0], work).replace("\\", "/") if th else None,
                  "dur": round(dur(path), 2) if is_video else None, "kind": "broll" if is_video else kind,
                  "title": title, "user_title": title, "names": [title], "text": "", "desc": "", "added": True, **more}
    json.dump(cache, open(cache_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return cache[key]


JUNK = re.compile(r"^(未命名|image|img|dsc|vid|video|download|下載|螢幕擷取|截圖|screenshot|messageimage|line_|\d|[0-9a-f]{8}-)|^[\w\-. ()]*$", re.I)


def import_file(proj, path):
    """直接拖進素材庫的檔案：馬上能用，之後按「AI 辨識」AI 才會看"""
    stem = os.path.splitext(os.path.basename(path))[0]
    a = add_file(proj, path, stem, "other")
    cp = os.path.join(proj, "work", "assets.json")
    cache = json.load(open(cp, encoding="utf-8"))
    x = cache[a["key"]]
    x["raw"] = True
    x.pop("user_title", None)
    if JUNK.search(stem):                                       # 檔名看不出是什麼，不要拿去改字幕的錯字
        x["names"] = []
    json.dump(cache, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return x


def duplicate(proj, key):
    """同一個素材要在影片裡放第二次：另外記一份（檔案用硬連結，不多占空間）"""
    import shutil
    work = os.path.join(proj, "work")
    cp = os.path.join(work, "assets.json")
    cache = json.load(open(cp, encoding="utf-8"))
    a = cache[key]
    d = os.path.join(work, "asset_dup")
    os.makedirs(d, exist_ok=True)
    root, ext = a.get("dup_of") or key, os.path.splitext(a["path"])[1]
    n = 2
    while os.path.exists(os.path.join(d, f"{root}_{n}{ext}")):
        n += 1
    p = os.path.join(d, f"{root}_{n}{ext}")
    try:
        os.link(a["path"], p)
    except OSError:
        shutil.copy2(a["path"], p)
    k = file_key(p)
    if os.path.exists(cut_path(work, key)):
        shutil.copy2(cut_path(work, key), cut_path(work, k))
    cache[k] = {**a, "key": k, "path": p, "dup_of": root}
    json.dump(cache, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return cache[k]


# ------------------------------------------------------------------ background removal (去背)
def cut_path(work, key):
    return os.path.join(work, "asset_cut", key + ".png")


def make_cutout(work, a):
    """remove the background of an image asset (free, local: rembg) and add a white outline + soft shadow.
    -> path of the PNG, or None when it failed / makes no sense (then the original is used)."""
    if a.get("type") != "image" or a.get("keep_bg"):
        return None
    out = cut_path(work, a["key"])
    if os.path.exists(out):
        return out
    sys.path.insert(0, BASE)
    import cover
    from PIL import Image
    cover.need_libs()
    im = Image.open(a["path"])
    im = im.convert("RGBA")
    alpha = im.split()[3]
    if alpha.getextrema()[0] < 250:          # already transparent (PNG with no background)
        cut = im
    else:
        big = im.convert("RGB")
        big.thumbnail((1600, 1600))
        cut = cover.cutout(big, "product")
    bb = cut.split()[3].point(lambda v: 255 if v > 40 else 0).getbbox()
    if not bb or (bb[2] - bb[0]) * (bb[3] - bb[1]) < 0.03 * cut.width * cut.height:
        a["cut_fail"] = True
        return None
    cut = cut.crop(bb)
    px = max(6, int(max(cut.size) * 0.014))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cover.outline(cut, px).save(out)
    return out


def cut_all(proj, progress=None):
    """make cut-outs for every image that doesn't have one yet."""
    work = os.path.join(proj, "work")
    cp = os.path.join(work, "assets.json")
    cache = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
    todo = [a for a in cache.values() if a.get("type") == "image" and not a.get("keep_bg")
            and not a.get("cut_fail") and not os.path.exists(cut_path(work, a["key"])) and os.path.exists(a["path"])]
    for i, a in enumerate(todo):
        if progress:
            progress(i / max(len(todo), 1), f"去背 {i + 1}/{len(todo)}：{a['file']}")
        try:
            make_cutout(work, a)
        except Exception as e:  # noqa: BLE001   (e.g. no internet for the first model download: try again next time)
            a["cut_error"] = str(e)[:200]
        else:
            a.pop("cut_error", None) if os.path.exists(cut_path(work, a["key"])) else None
    if todo:
        cur = json.load(open(cp, encoding="utf-8"))
        for a in todo:
            if a["key"] in cur:
                for k in ("cut_fail", "cut_error"):
                    if k in a:
                        cur[a["key"]][k] = a[k]
                    else:
                        cur[a["key"]].pop(k, None)
        json.dump(cur, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return len(todo)


# ------------------------------------------------------------------ main
def run(job_path, progress=None):
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    logf = os.path.join(work, "assets_log.txt")
    open(logf, "w", encoding="utf-8").write(f"素材分析紀錄　看圖模型：{'Opus 5.6' if PR.big() else VISION}\n")

    def log(m):
        with open(logf, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + m + "\n")

    def prog(f, msg):
        if progress:
            progress(f, msg)

    d = asset_dir(proj)
    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs
                   if os.path.splitext(f)[1].lower() in IMG | VID)
    cache_p = os.path.join(work, "assets.json")
    cache = json.load(open(cache_p, encoding="utf-8")) if os.path.exists(cache_p) else {}
    assets = []
    look_all(files, work, cache, prog, log)
    for i, f in enumerate(files):
        prog(0.6 * i / max(len(files), 1), f"辨識素材 {i + 1}/{len(files)}：{os.path.basename(f)}")
        a = recognise(f, work, file_key(f), cache)
        assets.append(a)
        log(f"辨識：{a['file']} → {KIND_ZH.get(a['kind'])}「{a.get('title')}」{'（AI）' if a.get('ai') else '（只看檔名）'}")
        json.dump(cache, open(cache_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    sents = sentences(proj)
    prog(0.65, "把素材配到對應的句子…")
    pl_path = os.path.join(work, "placements.json")
    old = json.load(open(pl_path, encoding="utf-8")) if os.path.exists(pl_path) else []
    ok_keys = {a["key"] for a in assets} | {k for k, a in cache.items() if a.get("motion") or a.get("dup_of") or a.get("ext")}
    manual = [p for p in old if p.get("source") in ("manual", "claude", "style", "long", "brand") and p["key"] in ok_keys]
    todo = [a for a in assets if a["key"] not in {p["key"] for p in manual}]
    removed = {p["key"] for p in old if p.get("source") == "removed"}
    todo = [a for a in todo if a["key"] not in removed]
    # 預設不自動上素材：只保留你自己放的。要放在哪裡由「💡 建議」和你決定
    placements = manual + [p for p in old if p.get("source") == "removed"]
    log(f"沒有自動放素材（{len(todo)} 個素材等你選位置）")
    json.dump(placements, open(pl_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        cut_all(proj, lambda f, m: prog(0.65 + 0.1 * f, m))
    except Exception as e:  # noqa: BLE001
        log(f"去背略過：{e!r}")
    prog(0.75, "找出還缺哪些素材…")
    nl = needs(sents, log, lambda f: prog(0.75 + 0.25 * f, "找出還缺哪些素材…"))
    miss = missing(nl, [p for p in placements if p.get("source") != "removed"], assets, sents)
    report = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "assets": len(assets),
              "placed": len([p for p in placements if p.get("source") != "removed"]),
              "unplaced": [a["key"] for a in assets if a["key"] not in {p["key"] for p in placements}],
              "needs": nl, "missing": miss, "ai": vlm_ok(), "text_ai": PR.ollama_ok()}
    json.dump(report, open(os.path.join(work, "asset_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"完成：素材 {len(assets)} 個，配位 {report['placed']} 個，缺少 {len(miss)} 項")
    prog(1.0, "完成")
    return report


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run(sys.argv[1], lambda f, m: print(f"{int(f * 100):3d}% {m}", flush=True))
    print(json.dumps({k: r[k] for k in ("assets", "placed", "unplaced")}, ensure_ascii=False))
    for m in r["missing"]:
        print("缺：", m["id"], m["need"])
