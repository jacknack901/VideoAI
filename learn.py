"""VideoAI learning: turn the user's corrections into rules for the next rough cut.

record(...)  called by the editor on every save -> learning/<project>.json (one file per project, overwritten)
update()     aggregates all projects -> config/learned_rules.json + learning/學習報告.md
lessons(brand) / text(brand)  the actual sentences the user put back or cut again -> goes into every Claude cutting prompt
distill(brand)  after enough new lessons Claude turns them into a few general rules (config/taste.json, visible in the AI tab)
比對的基準是「AI 剪好當下的樣子」（work\\ai_base.json，剪輯器在使用者第一次動手前存的），所以學到的都是使用者自己改的，不會把 AI 刪的算成使用者的習慣。
"""
import collections
import glob
import json
import os
import re
import time
import zlib

BASE = os.path.dirname(os.path.abspath(__file__))
LDIR = os.path.join(BASE, "learning")
RULES = os.path.join(BASE, "config", "learned_rules.json")
REPORT = os.path.join(LDIR, "學習報告.md")

BASE_REPEAT_RATIO = 0.65
MIN_COUNT = 3          # a habit must be seen at least this often ...
MIN_PROJECTS = 2       # ... in at least this many projects before it becomes a rule
PUNCT = r"[\s，。、！？!?,.…~～「」『』：:；;\"'()（）-]"


def norm(t):
    return re.sub(PUNCT, "", t)


def based(auto_phrases, base):
    """AI 剪好當下的樣子套到逐字稿上。逐字稿後來重編過行號就對不起來 → None"""
    if not base:
        return auto_phrases
    if base.get("sig") != sig(auto_phrases):
        return None
    st, wk, out = base.get("status") or {}, base.get("wkeep") or {}, []
    for p in auto_phrases:
        i = str(p["id"])
        w = wk.get(i)
        q = {**p, "status": st.get(i, p["status"]), "wkeep": [bool(x) for x in w] if w and len(w) == len(p["words"]) else [True] * len(p["words"]) if st.get(i) == "K" and w is None else p["wkeep"]}
        if q["status"] != p["status"]:
            q["why"] = "claude" if q["status"] == "D" else ""
        out.append(q)
    return out


def sig(phrases):
    return f"{len(phrases)}:{zlib.crc32(''.join(w['t'] for p in phrases for w in p['words']).encode())}"


def _in(w, R):
    m = (w["s"] + w["e"]) / 2
    return any(x[0] == w.get("c") and x[1] < m < x[2] for x in R or [])


def record(project, brand, auto_phrases, state, insert_after, notes, base=None, cuts=None, extra=None, work=None):
    """compare the automatic cut with the user's final cut and store the differences."""
    auto_phrases = based(auto_phrases, base)
    if auto_phrases is None:
        return None
    os.makedirs(LDIR, exist_ok=True)
    status, wkeep = state.get("status", {}), state.get("wkeep", {})
    edits, auto_counts, short_tokens, kept_texts = [], collections.Counter(), collections.Counter(), []
    for p in auto_phrases:
        pid = str(p["id"])
        ws = [w["t"] for w in p["words"]]
        auto_k = [p["status"] == "K" and k for k in p["wkeep"]]
        user_k = [status.get(pid, p["status"]) == "K" and bool(k)
                  for k in wkeep.get(pid, p["wkeep"])]
        if len(user_k) != len(ws):
            user_k = auto_k
        # 直接在時間軸上剪掉、拉回來的，字的去留沒有變，要另外看
        B = base or {}
        auto_k = [k and not _in(w, B.get("cuts")) for k, w in zip(auto_k, p["words"])]
        user_k = [(k or _in(w, [x for x in extra or [] if x not in (B.get("extra") or [])])) and not _in(w, cuts) for k, w in zip(user_k, p["words"])]
        why = (p.get("why") or "").split("->")[0].split(" ")[0]
        if p["status"] == "D":
            auto_counts[why or "?"] += 1
        elif "stutter" in (p.get("why") or ""):
            auto_counts["stutter"] += 1
        if any(user_k):
            kept_texts.append("".join(w for w, k in zip(ws, user_k) if k))
        for w, k in zip(ws, auto_k):
            if k and len(norm(w)) <= 2:
                short_tokens[norm(w)] += 1
        if p["status"] == "D" and any(user_k):
            edits.append({"type": "restored_phrase", "reason": why, "text": "".join(ws)})
            continue
        if not any(user_k) and any(auto_k):
            edits.append({"type": "deleted_phrase", "text": "".join(ws)})
            continue
        # word-level runs
        i = 0
        while i < len(ws):
            if auto_k[i] != user_k[i]:
                j = i
                while j < len(ws) and auto_k[j] != user_k[j] and auto_k[j] == auto_k[i]:
                    j += 1
                pos = "start" if i == 0 else ("end" if j == len(ws) else "mid")
                kind = "deleted_words" if auto_k[i] else "restored_words"
                edits.append({"type": kind, "words": "".join(ws[i:j]), "n": j - i, "pos": pos,
                              "reason": why if kind == "restored_words" else "", "phrase": "".join(ws)})
                i = j
            else:
                i += 1
    rec = {"project": project, "brand": brand, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "auto_counts": dict(auto_counts), "short_tokens": dict(short_tokens),
           "moved": sum(len(v) for v in (insert_after or {}).values()),
           "edits": edits, "kept_texts": kept_texts, **_past(project, (base or {}).get("t", 0), edits), **(_work(work) if work else {}),
           "notes": [{k: n.get(k) for k in ("tags", "text", "excerpt", "sounds")} for n in notes]}
    json.dump(rec, open(os.path.join(LDIR, f"{safe(project)}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return update()


def _past(project, t, edits):
    """AI 又剪過一次，基準就換了：之前學到的留在 past，不會被蓋掉"""
    try:
        old = json.load(open(os.path.join(LDIR, f"{safe(project)}.json"), encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    past = old.get("past") or []
    if "base" in old and old["base"] != t:
        now = {_txt(e) for e in edits}
        past = [e for e in past + _teach(old.get("edits") or []) if e["text"] not in now][-80:]
    return {"base": t, "past": past}


AI_SRC = ("style", "long", "claude", "auto", "ai")


def _things(work):
    """AI 放的字卡、音效、素材 → {代號: 樣子}"""
    r = lambda f, d: _read(os.path.join(work, f), d)  # noqa: E731
    A, out = r("assets.json", {}), {}
    for m in r("marks.json", []):
        if m.get("kind") == "text" and (m.get("source") in AI_SRC or str(m.get("id", "")).startswith("cl")):
            out["m" + str(m.get("id"))] = {"k": "字卡", "n": str(m.get("text") or "")}
    for p in r("placements.json", []):
        if p.get("source") in AI_SRC:
            a = A.get(p.get("key")) or {}
            out["p" + str(p.get("key"))] = {"k": "畫面", "n": str(a.get("user_title") or a.get("title") or a.get("file") or "")[:30]}
    return out


def _read(p, d):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return d


def things(work, close=None):
    """使用者拿掉、改過 AI 放的東西 → [{act: drop／text, k, n, to}]。第一次看到的先記下原本的樣子（work\\ai_items.json）。
    close：AI 又要改了，"keep" 把到目前為止的差別收起來，"drop" 是還原成舊版，不算使用者改的"""
    f = os.path.join(work, "ai_items.json")
    d, now = _read(f, {}), _things(work)
    snap, past = d.get("snap") or {}, d.get("past") or []
    diff = [{"act": "drop", **v} for i, v in snap.items() if i not in now] + [{"act": "text", **v, "to": now[i]["n"]} for i, v in snap.items() if i in now and now[i]["n"] != v["n"] and v["k"] == "字卡"]
    if close == "keep":
        past = (past + diff)[-60:]
    new = {"snap": {} if close else {**now, **snap}, "past": past}
    if new != d:
        with open(f + ".tmp", "w", encoding="utf-8") as h:
            json.dump(new, h, ensure_ascii=False)
        os.replace(f + ".tmp", f)
    return past + ([] if close else diff)


def _work(work):
    """這支影片裡，他改過 AI 放的東西、跟 Claude 說過的話"""
    import claude_pack
    no = {str(t[0]) for t in claude_pack.TASKS.values()}         # 按按鈕的不是他說的話
    said = [str(x.get("say") or "").strip()[:160] for x in _read(os.path.join(work, "claude", "chat.json"), [])]
    return {"things": things(work), "said": [x for x in said if len(x) >= 5 and x not in no][-30:]}


def _txt(e):
    return e.get("text") or e.get("words") or ""


def _teach(edits):
    """值得教給 Claude 的：整句，或 3 個字以上的片段"""
    return [{"act": "back" if e["type"].startswith("restored") else "cut", "text": _txt(e), "phrase": e.get("phrase") or "", "why": e.get("reason") or ""} for e in edits
            if len(norm(_txt(e))) >= (2 if e["type"].endswith("phrase") else 3)]


def _recs():
    out = []
    for f in glob.glob(os.path.join(LDIR, "*.json")):
        try:
            r = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and "edits" in r:                  # corrections_memory.json 之類的不是
            out.append(r)
    return out


def lessons(brand=None):
    """使用者改過 AI 剪接的地方，新的在前面 → [{act: back 救回／cut 又刪掉, text, why, brand}]。同一個品牌的排前面"""
    out, seen = [], set()
    for r in sorted((r for r in _recs() if "base" in r), key=lambda r: r.get("saved_at") or "", reverse=True):
        for e in _teach(r["edits"]) + list(reversed(r.get("past") or [])):
            k = (e["act"], norm(e["text"]))
            if k not in seen:
                seen.add(k)
                out.append({**e, "brand": r.get("brand")})
    return sorted(out, key=lambda e: e["brand"] != brand) if brand else out


def text(brand=None, most=16):
    """放進每一個剪接提示：他實際改過的例子"""
    L = lessons(brand)
    back, cut = [e for e in L if e["act"] == "back"][:most], [e for e in L if e["act"] == "cut"][:most]
    T = [x for r in sorted((r for r in _recs() if not brand or r.get("brand") == brand), key=lambda r: r.get("saved_at") or "", reverse=True) for x in reversed(r.get("things") or []) if x.get("n")]
    drop, chg = list(dict.fromkeys(x["n"] for x in T if x["act"] == "drop" and x["k"] == "字卡"))[:most], [x for x in T if x["act"] == "text"][:most]
    if not back and not cut and not drop and not chg:
        return ""
    s = lambda e: "「" + e["text"].strip()[:44] + "」"  # noqa: E731
    return ("\n\n## 他改過你的剪接（看懂他為什麼這樣改，同樣的錯不要再犯；例子是別支影片的，不要照抄內容）"
            + ("\n你剪掉、他又救回來的（這種要留）：" + "".join(s(e) for e in back) if back else "") + ("\n你留著、他又刪掉的（這種要剪）：" + "".join(s(e) for e in cut) if cut else "")
            + ("\n你上的字卡，他拿掉的（這種不用上）：" + "".join(f"「{x[:20]}」" for x in drop) if drop else "") + ("\n你上的字卡，他改過的：" + "、".join(f"「{x['n'][:20]}」改成「{x['to'][:20]}」" for x in chg) if chg else ""))


STATE = os.path.join(BASE, "config", "learn_state.json")


def distill(brand=None, least=6):
    """新學到的夠多時，請 Claude 歸納成幾條規則，記進喜好（「設定」看得到、可以改）→ 新的規則"""
    import brain
    import taste
    L = [e for e in lessons(brand) if e["brand"] == brand]
    try:
        st = json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    old = set(st.get(brand or "*") or [])
    new = [e for e in L if e["act"] + norm(e["text"]) not in old]
    R_ = [r for r in _recs() if r.get("brand") == brand]
    said = [x for x in dict.fromkeys(x for r in R_ for x in r.get("said") or []) if "said" + norm(x) not in old]
    card = [x for r in R_ for x in r.get("things") or [] if x["k"] == "字卡" and "card" + norm(x["n"]) + x["act"] not in old]
    if len(new) + len(card) + 2 * len(said) < least or not brain.usable():      # 他特地開口說的，算兩次
        return []
    g = taste.get(brand)
    out = brain.ask("剪輯師改了 AI 剪的影片。看他改的地方和他說的話，歸納出以後每支影片都適用的規則，最多 3 條，每條 60 字內，要具體到看了就知道怎麼做。"
                    "看不出共通點、或只是這支影片的內容就不要寫，寧可一條都沒有。已經有的不要重複；已經有的如果跟他現在的做法相反，或說得不夠準，就改寫那一條，不要兩條打架。\n"
                    + "已經有的：\n" + "\n".join("- " + x for x in g["all"] + g["brand"]) + "\n\nAI 剪掉、他救回來的：\n" + "\n".join("- " + e["text"][:60] for e in new if e["act"] == "back")[:3000]
                    + "\n\nAI 留著、他刪掉的：\n" + "\n".join("- " + e["text"][:60] for e in new if e["act"] == "cut")[:3000] + "\n\n他跟 AI 說過的（抱怨和要求最重要；只跟那支影片有關的不算）：\n" + "\n".join("- " + x for x in said[-40:]) + "\n\nAI 上的字卡，他拿掉或改掉的：\n" + "\n".join("- " + x["n"][:30] + (f" → {x['to'][:30]}" if x["act"] == "text" else "（拿掉）") for x in card[-40:])
                    + '\n\n只輸出 JSON：{"add": ["新規則"], "fix": [["已經有的那一條，一字不改", "改寫後"]]}，沒有就留空陣列。', "學你的剪接習慣")
    m = re.search(r"\{.*\}", out, re.S)
    try:
        J = json.loads(m.group(0)) if m else {}
        R = [str(x).strip()[:120] for x in J.get("add") or [] if str(x).strip()][:3]
        F = {str(a).strip(): str(b).strip()[:120] for a, b in (J.get("fix") or [])[:3] if str(b).strip()}
    except (ValueError, TypeError, AttributeError):
        R, F = [], {}
    F = {a: b for a, b in F.items() if a in g["all"] + g["brand"]}
    if F:
        taste.put(brand, [F.get(x, x) for x in g["all"]], [F.get(x, x) for x in g["brand"]])
    for r in R:
        taste.add(brand, r, bool(brand))
    st[brand or "*"] = sorted(old | {e["act"] + norm(e["text"]) for e in L} | {"said" + norm(x) for x in said} | {"card" + norm(x["n"]) + x["act"] for x in card})[-1500:]
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    return R + [f"{b}（改寫）" for b in F.values()]


def safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name)


def update():
    recs = [r for r in _recs() if "base" in r]                  # 舊的紀錄把 AI 刪的也算進去了，不準，不拿來算
    n = len(recs)
    # 1) how often were automatic deletions wrong?
    auto, restored = collections.Counter(), collections.Counter()
    for r in recs:
        auto.update(r["auto_counts"])
        for e in r["edits"]:
            if e["type"] in ("restored_phrase", "restored_words") and e.get("reason"):
                restored[e["reason"]] += 1
    precision = {k: round(1 - restored[k] / auto[k], 2) for k in auto if auto[k]}
    repeat_ratio = BASE_REPEAT_RATIO
    if auto["repeat"] >= 8 and precision.get("repeat", 1) < 0.75:
        repeat_ratio = min(0.85, BASE_REPEAT_RATIO + (0.75 - precision["repeat"]) * 0.4 + 0.02)

    # 2) short words the user keeps deleting (fillers / habitual openers)
    del_any, del_start, seen, projs = (collections.Counter(), collections.Counter(), collections.Counter(),
                                       collections.defaultdict(set))
    for r in recs:
        seen.update(r["short_tokens"])
        for e in r["edits"]:
            if e["type"] == "deleted_words" and len(norm(e["words"])) <= 2:
                t = norm(e["words"])
                del_any[t] += 1
                projs[t].add(r["project"])
                if e["pos"] == "start":
                    del_start[t] += 1
    extra_fillers, start_fillers = [], []
    for t, c in del_any.items():
        if not t or c < MIN_COUNT or len(projs[t]) < MIN_PROJECTS:
            continue
        rate = c / max(seen[t], c)
        if rate >= 0.6:
            extra_fillers.append(t)
        elif del_start[t] >= MIN_COUNT and del_start[t] / max(seen[t], 1) >= 0.3:
            start_fillers.append(t)

    # 3) phrases the user deletes entirely -> retake cues (2-4 char n-grams rare in kept speech)
    grams, gproj = collections.Counter(), collections.defaultdict(set)
    kept_all = "\n".join(t for r in recs for t in r["kept_texts"])
    for r in recs:
        for e in r["edits"]:
            if e["type"] == "deleted_phrase":
                t = norm(e["text"])
                for L in (2, 3, 4):
                    for g in {t[i:i + L] for i in range(len(t) - L + 1)}:
                        grams[g] += 1
                        gproj[g].add(r["project"])
    cues = [g for g, c in grams.most_common(200)
            if c >= MIN_COUNT and len(gproj[g]) >= MIN_PROJECTS and kept_all.count(g) <= c * 0.2]
    cues = [g for g in cues if not any(g != h and g in h for h in cues)][:20]

    # 4) annotation habits (for Claude's styling step)
    tags = collections.Counter()
    examples = collections.defaultdict(list)
    for r in recs:
        for nt in r["notes"]:
            for tg in nt.get("tags") or []:
                tags[tg] += 1
                if len(examples[tg]) < 12:
                    examples[tg].append({"excerpt": (nt.get("excerpt") or "")[:40], "text": nt.get("text") or "",
                                         "sounds": nt.get("sounds") or []})
    rules = {"updated": time.strftime("%Y-%m-%d %H:%M:%S"), "projects": n,
             "repeat_ratio": round(repeat_ratio, 2), "extra_fillers": sorted(extra_fillers),
             "start_fillers": sorted(start_fillers), "retake_cues": cues,
             "auto_precision": precision, "annotation_tags": dict(tags), "annotation_examples": examples}
    os.makedirs(os.path.dirname(RULES), exist_ok=True)
    json.dump(rules, open(RULES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_report(rules, recs, del_any, restored, auto)
    return rules


def write_report(rules, recs, del_any, restored, auto):
    zh = {"claude": "Claude 剪掉的", "repeat": "重複句", "filler": "贅詞", "retake-cue": "重來", "stutter": "疊字", "review": "Claude 審稿"}
    L = [f"# 剪輯習慣學習報告", f"", f"更新：{rules['updated']}　累積專案：{rules['projects']} 支", "",
         "## 自動刪除的準確度（你沒有救回來的比例）"]
    for k, v in sorted(rules["auto_precision"].items()):
        L.append(f"- {zh.get(k, k)}：{int(v * 100)}%（自動刪 {auto[k]} 次，你救回 {restored[k]} 次）")
    L += ["", "## 已經學會、下次會自動套用的規則",
          f"- 重複句判定門檻：{rules['repeat_ratio']}（預設 {BASE_REPEAT_RATIO}，越高越不容易誤刪）",
          f"- 額外贅詞（單獨出現就刪）：{'、'.join(rules['extra_fillers']) or '（還沒有）'}",
          f"- 句首口頭禪（出現在句子開頭就刪）：{'、'.join(rules['start_fillers']) or '（還沒有）'}",
          f"- 重來/NG 的關鍵字（整句刪）：{'、'.join(rules['retake_cues']) or '（還沒有）'}",
          "", f"規則要在至少 {MIN_PROJECTS} 支影片、{MIN_COUNT} 次以上出現同樣的修改才會生效，避免把一次性的修改當成習慣。",
          "", "## 觀察中（次數還不夠）"]
    watching = [f"{t}（刪了 {c} 次）" for t, c in del_any.most_common(15)
                if t and t not in rules["extra_fillers"] and t not in rules["start_fillers"]]
    L.append("- 常被你額外刪掉的短詞：" + ("、".join(watching) or "（無）"))
    if rules["annotation_tags"]:
        L += ["", "## 你的標註習慣（上字卡、音效時參考）"]
        for tg, c in sorted(rules["annotation_tags"].items(), key=lambda x: -x[1]):
            ex = rules["annotation_examples"].get(tg, [])[:4]
            L.append(f"- {tg}：{c} 次　例：" + "；".join(f"「{e['excerpt']}」→{e['text']}" for e in ex))
    open(REPORT, "w", encoding="utf-8").write("\n".join(L) + "\n")


def load_rules():
    try:
        return json.load(open(RULES, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    r = update()
    print(open(REPORT, encoding="utf-8").read())
