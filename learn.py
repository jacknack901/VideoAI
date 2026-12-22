"""VideoAI learning: turn the user's corrections into rules for the next rough cut.

record(...)  called by the editor on every save -> learning/<project>.json (one file per project, overwritten)
update()     aggregates all projects -> config/learned_rules.json + learning/學習報告.md
Runs locally; no Claude needed.
"""
import collections
import glob
import json
import os
import re
import time

BASE = os.path.dirname(os.path.abspath(__file__))
LDIR = os.path.join(BASE, "learning")
RULES = os.path.join(BASE, "config", "learned_rules.json")
REPORT = os.path.join(LDIR, "學習報告.md")

BASE_REPEAT_RATIO = 0.65
MIN_COUNT = 4          # a habit must be seen at least this often ...
MIN_PROJECTS = 2       # ... in at least this many projects before it becomes a rule
PUNCT = r"[\s，。、！？!?,.…~～「」『』：:；;\"'()（）-]"


def norm(t):
    return re.sub(PUNCT, "", t)


def record(project, brand, auto_phrases, state, insert_after, notes):
    """compare the automatic cut with the user's final cut and store the differences."""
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
        if p["status"] == "K" and not any(user_k) and any(auto_k):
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
           "edits": edits, "kept_texts": kept_texts,
           "notes": [{k: n.get(k) for k in ("tags", "text", "excerpt", "sounds")} for n in notes]}
    json.dump(rec, open(os.path.join(LDIR, f"{safe(project)}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return update()


def safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name)


def update():
    recs = [json.load(open(f, encoding="utf-8")) for f in glob.glob(os.path.join(LDIR, "*.json"))]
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
    zh = {"repeat": "重複句", "filler": "贅詞", "retake-cue": "重來", "stutter": "疊字", "review": "Claude 審稿"}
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
