"""VideoAI subtitle proofreading (free, local): fix speech-recognition typos without touching timing.

1. memory   wrong->right pairs learned from the user's manual fixes (learning/corrections_memory.json)
2. local AI Qwen3-8B via Ollama (http://127.0.0.1:11434) checks every sentence for homophones / names
Results go to work/corrections.json  {phrase_id: {word_index: new_text}}  ("manual" entries always win).

python proofread.py <project>/job.json
"""
import difflib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
MEMORY = os.path.join(BASE, "learning", "corrections_memory.json")
OLLAMA = "http://127.0.0.1:11434"
MODEL = os.environ.get("VIDEOAI_LLM", "qwen3:8b")
LOG = [None]


def log(msg):
    if LOG[0]:
        with open(LOG[0], "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
PUNCT = r"[\s，。、！？!?,.…~～「」『』：:；;\"'()（）\-]"


def norm(t):
    return re.sub(PUNCT, "", t)


# ------------------------------------------------------------------ storage
def corr_path(work):
    return os.path.join(work, "corrections.json")


def load_corr(work):
    try:
        return json.load(open(corr_path(work), encoding="utf-8"))
    except (OSError, ValueError):
        return {"ai": {}, "manual": {}, "memory": {}}


def save_corr(work, c):
    p = corr_path(work)
    json.dump(c, open(p + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    os.replace(p + ".tmp", p)


def merged(c):
    """{pid: {k: text}} with priority manual > ai > memory."""
    out = {}
    for layer in ("memory", "glossary", "ai", "manual"):
        for pid, ws in c.get(layer, {}).items():
            out.setdefault(pid, {}).update(ws)
    return out


def apply_to_phrases(phrases, work):
    """put corrected text into each word as w['t2'] (original stays in w['t'])."""
    m = merged(load_corr(work))
    for p in phrases:
        for k, w in enumerate(p["words"]):
            v = m.get(str(p["id"]), {}).get(str(k))
            if v is not None and v != w["t"]:
                w["t2"] = v
            else:
                w.pop("t2", None)
    return phrases


def word_text(w):
    return w.get("t2", w["t"])


# ------------------------------------------------------------------ alignment
def align(words, new_text):
    """map a corrected sentence back onto the original words. returns {k: text} for changed words."""
    old = [w["t"] for w in words]
    owners, flat = [], ""
    for k, t in enumerate(old):
        flat += t
        owners += [k] * len(t)
    sm = difflib.SequenceMatcher(None, flat, new_text, autojunk=False)
    per = [list(t) for t in old]               # per-word list of chars to rebuild
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        if op == "equal":
            continue
        rep = new_text[b1:b2]
        if op == "insert":                     # attach inserted text to the word before (or the first word)
            k = owners[a1 - 1] if a1 > 0 else 0
            pos = a1 - sum(len(old[j]) for j in range(k)) if a1 > 0 else 0
            per[k].insert(pos if a1 > 0 else 0, rep)
            continue
        ks = owners[a1:a2]
        if op == "replace" and a2 - a1 == b2 - b1:  # same length: char by char, keeps word boundaries
            for i in range(a2 - a1):
                k = owners[a1 + i]
                pos = a1 + i - sum(len(old[j]) for j in range(k))
                per[k][pos] = rep[i]
        else:                                  # different length / delete: first word gets it all
            first = True
            for i in range(a1, a2):
                k = owners[i]
                pos = i - sum(len(old[j]) for j in range(k))
                per[k][pos] = rep if first else ""
                first = False
    out = {}
    for k, chars in enumerate(per):
        t = "".join(chars)
        if t != old[k]:
            out[str(k)] = t
    return out


def plausible(old, new):
    """reject rewrites: only typo-like edits are allowed.
    same length  -> homophone / name fixes, allow up to 6 chars or 45% of the sentence
    other length -> must stay very similar (small insertions/removals only)"""
    a, b = norm(old), norm(new)
    if not a or not b:
        return False
    if len(a) == len(b):
        changed = sum(1 for x, y in zip(a, b) if x != y)
        return changed <= max(6, int(len(a) * 0.45))
    if abs(len(a) - len(b)) > max(2, len(a) * 0.15):
        return False
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.75


# ------------------------------------------------------------------ memory
def load_memory():
    try:
        return json.load(open(MEMORY, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# 到處都會出現的字：不可以拿來當「聽錯的字」整支替換（「是什」改成「死神」，「這是什麼」就變成「這死神麼」）
COMMON = set("只要 只是 是什 什麼 所有 說的 二隻 兩隻 一隻 這個 那個 我們 你們 他們 可以 就是 然後 因為 所以 但是 還有 沒有 不是 如果 其實 非常 現在 今天 大家 一個 怎麼 這樣 那樣 自己 時候 交了 小組 晉級 臺地 不要 知道 覺得 應該 已經 比較 可能 看到 一下 一起 出來 進去 上去 下來 起來 位置 設置 甚至 至是 置是".split())


def usable(w, e):
    """兩個字的太容易撞到別的句子：改過兩次以上、又不是常用字才自動套用"""
    return w not in COMMON and (len(w) >= 3 or len(w) == 2 and e["n"] >= 2)


def remember(wrong, right):
    wrong, right = norm(wrong), norm(right)
    if not wrong or not right or wrong == right or len(wrong) > 20:
        return
    os.makedirs(os.path.dirname(MEMORY), exist_ok=True)
    m = load_memory()
    e = m.setdefault(wrong, {"right": right, "n": 0})
    if e["right"] != right:
        e.update(right=right, n=0)
    e["n"] += 1
    json.dump(m, open(MEMORY, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def memory_terms():
    """correct spellings the user taught -> hints for the AI and for speech recognition."""
    return sorted({e["right"] for w, e in load_memory().items() if usable(w, e)} - COMMON)


def apply_memory(phrases):
    """wrong->right pairs seen at least once (2+ chars) are replaced automatically."""
    mem = {w: e["right"] for w, e in load_memory().items() if usable(w, e)}
    res = {}
    if not mem:
        return res
    for p in phrases:
        text = "".join(w["t"] for w in p["words"])
        new = text
        for wrong in sorted(mem, key=len, reverse=True):
            if wrong in new:
                new = new.replace(wrong, mem[wrong])
        if new != text:
            ch = align(p["words"], new)
            if ch:
                res[str(p["id"])] = ch
    return res


# ------------------------------------------------------------------ glossary (專有名詞表)
GLOSSARY = os.path.join(BASE, "config", "glossary.txt")


def read_glossary():
    try:
        return [x.strip() for x in open(GLOSSARY, encoding="utf-8") if x.strip() and not x.startswith("#")]
    except OSError:
        return []


def write_glossary(terms):
    os.makedirs(os.path.dirname(GLOSSARY), exist_ok=True)
    seen, out = set(), []
    for t in terms:
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    open(GLOSSARY, "w", encoding="utf-8").write("# 專有名詞表：一行一個正確寫法（作品、角色、公仔、店名…）。字幕裡聽起來一樣的錯字會自動改成這裡的寫法。\n"
                                                + "\n".join(out) + "\n")


def add_terms(terms):
    cur = read_glossary()
    new = [t.strip() for t in terms if t and len(t.strip()) >= 2 and t.strip() not in cur and t.strip() not in COMMON]
    if new:
        write_glossary(cur + new)
    return new


def glossary_terms(job, work):
    """everything we know is spelled right: glossary + brand names + words the user fixed + asset names."""
    terms = (set(read_glossary()) | set(memory_terms())) - COMMON
    b = job.get("brand")
    for bj in [os.path.join(BASE, "brands", b, "brand.json")] if b else []:
        try:
            d = json.load(open(bj, encoding="utf-8"))
            terms |= {x.strip() for x in d.get("glossary") or []}   # (keywords also hold misspellings for brand detection → not used here)
        except (OSError, ValueError):
            pass
    try:
        for a in json.load(open(os.path.join(work, "assets.json"), encoding="utf-8")).values():
            if a.get("user_title"):
                terms |= {x for x in re.split(r"[\s、,，/]+", a["user_title"]) if len(x) >= 2}
    except (OSError, ValueError):
        pass
    return sorted(t for t in terms if len(norm(t)) >= 2)


def apply_glossary(phrases, terms):
    """sound-alike fixes of glossary terms on top of the memory fixes -> {pid: {k: text}}"""
    try:
        import fuzzy
        if not fuzzy.ready():
            return {}, []
    except Exception:  # noqa: BLE001
        return {}, []
    mem = {w: e["right"] for w, e in load_memory().items() if usable(w, e)}
    res, changes = {}, []
    # pass 1 finds e.g. 魔法少年假修 → 魔法少年賈修; learn the short form 假修 → 賈修 too for this video
    derived = {}
    for p in phrases:
        text = "".join(w["t"] for w in p["words"])
        for wrong, right in fuzzy.fix_text(text, terms)[1]:
            for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, wrong, right, autojunk=False).get_opcodes():
                if op != "replace" or a2 - a1 != b2 - b1 or wrong[a1:a2].lower() == right[b1:b2].lower():
                    continue                      # (upper/lower case only → not a new name)
                lo, hi = a1, a2
                while hi - lo < 2 and (hi < len(wrong) or lo > 0):
                    if hi < len(wrong):
                        hi += 1
                    else:
                        lo -= 1
                # only the start/end of a long name (浦原|喜助, 魔法少年|賈修) — never a fragment in the middle
                if hi - lo >= 2 and len(right) >= 4 and (lo == 0 or hi == len(wrong)):
                    derived[wrong[lo:hi]] = right[lo:hi]
    mem = {**derived, **mem}
    for p in phrases:
        text = "".join(w["t"] for w in p["words"])
        new, ch0 = text, []
        for wrong in sorted(mem, key=len, reverse=True):
            if wrong in new:
                ch0 += [(wrong, mem[wrong])] * new.count(wrong)
                new = new.replace(wrong, mem[wrong])
        new, ch = fuzzy.fix_text(new, terms)
        ch = ch0 + ch
        if new != text:
            al = align(p["words"], new)
            if al:
                res[str(p["id"])] = al
                changes += ch
    return res, changes


def quick(job_path):
    """memory + glossary only (a second or two) — run after the glossary or an asset name changes."""
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    job = json.load(open(job_path, encoding="utf-8"))
    phrases = json.load(open(os.path.join(work, "phrases.json"), encoding="utf-8"))
    c = load_corr(work)
    c["memory"] = apply_memory(phrases)
    c["glossary"], ch = apply_glossary(phrases, glossary_terms(job, work))
    save_corr(work, c)
    return ch


# ------------------------------------------------------------------ local AI
def ai_name():
    import brain
    return "Opus 5.6" if brain.only() else f"本機 AI（{MODEL}）"


def big():
    """現在是不是 Claude 在做：可以一次讀很長，不用切成小段"""
    import brain
    return brain.on()


def ollama_ok():
    """有沒有 AI 可以用（登入 Claude 就是 Opus 5.6，沒有才看本機的）"""
    import brain
    return brain.usable() if brain.only() else local_ok()


def local_ok():
    try:
        tags = json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(OLLAMA + "/api/tags", timeout=3))
        return any(m["name"].split(":")[0] == MODEL.split(":")[0] for m in tags.get("models", []))
    except Exception:  # noqa: BLE001
        return False


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never send localhost through a VPN/proxy


def _post(body):
    body.setdefault("keep_alive", "2m")                      # 用完 2 分鐘就把顯示卡記憶體還出來，畫面才不會卡
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        return json.load(_NO_PROXY.open(req, timeout=600))["message"]["content"]
    except urllib.error.HTTPError as e:                      # 把 Ollama 說的原因帶出來，只有代碼看不出問題
        why = e.read(600).decode("utf-8", "replace")
        raise urllib.error.HTTPError(e.url, e.code, f"{e.reason}：{why}", e.headers, None) from None


def ask(prompt):
    """returns the model's raw text (thinking removed)."""
    import brain
    if brain.only():                                         # 只用真的 Claude，不換成本機的
        return brain.ask(prompt, "校稿和分析")
    base = {"model": MODEL, "stream": False, "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "user", "content": prompt + "\n/no_think"}]}
    last = None
    for extra in ({"think": False, "format": "json"}, {"format": "json"}, {}):   # older Ollama: drop newer options
        try:
            out = _post({**base, **extra})
            return re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
        except urllib.error.HTTPError as e:
            last = e
            log(f"Ollama 回應錯誤 {e.code}，改用相容模式重試")
    raise last


def parse(out, valid_ids):
    """accept the shapes small models really return: {"80": "..."}, {"corrections":[{"id":80,"text":"..."}]}, lists, code fences."""
    out = re.sub(r"```(?:json)?", "", out)
    m = re.search(r"[\{\[].*[\}\]]", out, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return {}
    res = {}

    def take(k, v):
        k = re.sub(r"\D", "", str(k))
        if k in valid_ids and isinstance(v, str) and v.strip():
            res[k] = v.strip()

    def walk(x):
        if isinstance(x, dict):
            idk = next((x[k] for k in ("id", "編號", "句子編號", "index") if k in x), None)
            txt = next((x[k] for k in ("text", "修正", "修正後", "修正後的整句", "corrected", "new") if k in x), None)
            if idk is not None and isinstance(txt, str):
                take(idk, txt)
                return
            for k, v in x.items():
                if isinstance(v, str):
                    take(k, v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return res


PROMPT = """你是台灣中文影片的字幕校對。下面是語音辨識的逐字稿，常有「同音錯字」和「專有名詞（動漫作品、角色、公仔、店名）辨識錯誤」。
影片主題：{title}
{terms}
規則：
1. 只修正錯字和寫錯的專有名詞，例如「晉級的巨人」→「進擊的巨人」、「凱之巨人」→「鎧之巨人」。
2. 不要改寫句子、不要換說法、不要增加或刪除內容、不要加標點、不要改口語用字（例如「啦、喔、欸」保留）。
3. 沒有錯的句子不要列出。用台灣繁體中文。
4. 只輸出 JSON。key 是句子前面的數字，value 是修正後的整句。

範例輸入：
7: 第三名晉級的巨人
8: 今天天氣很好
範例輸出：
{{"7": "第三名進擊的巨人"}}

逐字稿：
{lines}"""


def ai_proofread(phrases, title, progress=None, terms=None, pre=None):
    """pre = {pid: {k: text}} fixes already made (memory/glossary): the AI sees the text after them."""
    import brain
    todo = [p for p in phrases if norm("".join(w["t"] for w in p["words"]))]
    terms = terms or memory_terms()
    hint = ("這支影片會出現的專有名詞（正確寫法，聽起來像的都要改成這樣）：" + "、".join(terms[:120])) if terms else ""
    pre = pre or {}

    def cur_text(p):
        fx = pre.get(str(p["id"]), {})
        return "".join(fx.get(str(k), w["t"]) for k, w in enumerate(p["words"]))
    res, rejected = {}, []
    try:
        import opencc
        cc = opencc.OpenCC("s2twp")
    except Exception:  # noqa: BLE001
        cc = None
    BATCH = 400 if big() else 15
    for b in range(0, len(todo), BATCH):
        chunk = todo[b:b + BATCH]
        lines = "\n".join(f'{p["id"]}: {cur_text(p)}' for p in chunk)
        byid = {str(p["id"]): p for p in chunk}
        ans = {}
        for attempt in range(2):
            try:
                raw = ask(PROMPT.format(title=title, terms=hint, lines=lines))
                ans = parse(raw, set(byid))
                log(f"第 {b // BATCH + 1} 批：AI 回覆 {len(raw)} 字，讀到 {len(ans)} 句修正。回覆開頭：{raw[:300]!r}")
                break
            except brain.NoClaude:
                raise
            except Exception as e:  # noqa: BLE001
                log(f"第 {b // BATCH + 1} 批失敗（第 {attempt + 1} 次）：{e!r}")
                print("  AI 校稿這一批失敗：", e, flush=True)
        for pid, new in ans.items():
            p = byid.get(str(pid).strip())
            if not p or not isinstance(new, str):
                continue
            if cc:
                new = cc.convert(new)
            old = "".join(w["t"] for w in p["words"])
            new = new.strip()
            if norm(new) == norm(cur_text(p)) or norm(new) == norm(old):
                continue
            if not plausible(old, new):
                rejected.append((p["id"], old, new))
                continue
            ch = align(p["words"], new)
            if ch:
                res[str(p["id"])] = ch
        if progress:
            progress(min(1.0, (b + BATCH) / len(todo)))
    return res, rejected


def run(job_path, progress=None):
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    job = json.load(open(job_path, encoding="utf-8"))
    phrases = json.load(open(os.path.join(work, "phrases.json"), encoding="utf-8"))
    LOG[0] = os.path.join(work, "proofread_log.txt")
    open(LOG[0], "w", encoding="utf-8").write(f"AI 校稿紀錄　模型：{ai_name()}\n")
    c = load_corr(work)
    c["memory"] = apply_memory(phrases)
    terms = glossary_terms(job, work)
    c["glossary"], gch = apply_glossary(phrases, terms)
    log(f"專有名詞表 {len(terms)} 個，同音修正 {len(gch)} 處：" + "、".join(f"{a}→{b}" for a, b in gch[:40]))
    print(f"  詞庫自動修正：{sum(len(v) for v in c['memory'].values())} 處；專有名詞同音修正：{len(gch)} 處", flush=True)
    if not ollama_ok():
        print(f"  沒有登入 Claude，本機 AI 也沒有啟動，略過 AI 校稿。", flush=True)
        save_corr(work, c)
        return {"ai": False, "memory": len(c["memory"]), "glossary": len(gch), "sentences": len(c["glossary"])}
    t0 = time.time()
    pre = merged({"memory": c["memory"], "glossary": c["glossary"]})
    ai, rejected = ai_proofread(phrases, job.get("title", ""), progress, terms, pre)
    c["ai"] = ai
    c["ai_rejected"] = [{"id": i, "old": o, "new": n} for i, o, n in rejected]
    c["ai_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_corr(work, c)
    n = sum(len(v) for v in ai.values())
    print(f"  AI 校稿完成：修正 {len(ai)} 句、{n} 個詞，略過 {len(rejected)} 個可疑的大幅改寫，花了 {time.time() - t0:.0f} 秒",
          flush=True)
    return {"ai": True, "sentences": len(set(ai) | set(c["glossary"])), "words": n, "rejected": len(rejected), "glossary": len(gch)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False))
