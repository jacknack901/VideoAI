# -*- coding: utf-8 -*-
"""檢查剪接：把每個剪掉的、可能還要剪的地方排成清單，讓使用者很快看過一遍（剪輯器的「字幕 → 檢查剪接」）。
全部在本機算，不用等 AI；Claude 粗剪時順便寫下的理由和拿不準的地方（claude\\why.json）會一起列出來。
看過的記在 work\\review.json。使用者在這裡的決定跟其他修改一樣存進 edl_final.json，learn.py 會學起來。"""
import difflib
import os
import re

import claude_pack as CP
import learn
import studio as ST

CUE = re.compile(r"再來一次|重來|重講|重錄|剛剛那(?:個|段)不|剪掉|講錯|說錯|不對不對|卡住|有錄到|開始了嗎|可以了嗎|準備好|三二一|321|等我一下|等一下喔|怎麼唸|忘記了")
FILL = set("嗯啊呃喔哦欸诶唉額恩ㄜ那就對好")
NUM = re.compile(r"\d|[一二三四五六七八九十百千萬]+(?:元|塊|萬|千|百|公分|分之|號|月|年|名|台|個|%)|日幣|台幣|美金")
WHY = {"repeat": "後面重講了", "filler": "贅詞", "retake-cue": "重來", "stutter": "疊字", "review": "審稿時刪的", "learned": "你平常會刪的"}
norm = learn.norm


def like(a, b):
    """a 有多少內容在 b 裡出現過"""
    if not a or not b:
        return 0.0
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(x.size for x in m.get_matching_blocks() if x.size > 1) / len(a)


def done(work):
    return ST._read(os.path.join(work, "review.json"), {})


def mark(work, keys, ok=True):
    d = done(work)
    for k in keys:
        d[k] = 1 if ok else 0
    ST._write(os.path.join(work, "review.json"), {k: v for k, v in d.items() if v})


def build(job_path):
    """→ {items: [...], n: {cut, wrong, more}}。items 照原片順序"""
    work, job, ph, edl, _ = CP.load(job_path)
    note, seen = ST._read(os.path.join(work, "claude", "why.json"), {}), done(work)
    note = note if note.get("sig") == learn.sig(ph) else {}      # 逐字稿重編過，行號對不上了
    import proofread as PR
    names = [norm(t) for t in PR.glossary_terms(job, work) if 2 <= len(norm(t)) <= 16]
    past = learn.lessons(job.get("brand"))
    back, gone = [norm(x["text"]) for x in past if x["act"] == "back"], [norm(x["text"]) for x in past if x["act"] == "cut"]
    ws = []                                                      # 每個字：[句子, 第幾個, 第幾支, 起, 迄, 字, 留著嗎]
    for p in ph:
        for k, (w, on) in enumerate(zip(p["words"], p["wkeep"])):
            ws.append([p["id"], k, w["c"], w["s"], w["e"], w["x"], p["status"] == "K" and bool(on)])
    ws.sort(key=lambda w: (w[2], w[3]))
    byid = {p["id"]: p for p in ph}
    kept = [(p, "".join(w["x"] for w, k in zip(p["words"], p["wkeep"]) if k)) for p in ph if p["status"] == "K"]
    kept = [(p, t, norm(t)) for p, t in kept if norm(t)]
    out = []

    def near(i, d):
        t, j = "", i
        while 0 <= j < len(ws) and ws[j][2] == ws[i - d][2] and len(t) < 16:
            if ws[j][6]:
                t = t + ws[j][5] if d > 0 else ws[j][5] + t
            elif t:
                break
            j += d
        return t

    def put(side, c, s, e, text, why, score, words, i=None, j=None, reason=""):
        k = f"{side}{c}:{s:.2f}-{e:.2f}"
        out.append({"key": k, "side": side, "c": c, "s": round(s, 2), "e": round(e, 2), "text": text, "why": why, "score": round(max(0, min(1, score)), 2), "ws": words, "ok": bool(seen.get(k)),
                    "a": near(i - 1, -1) if i else "", "b": near(j + 1, 1) if j is not None and j + 1 < len(ws) else "", "note": reason})
    # 1) 剪掉的
    i = 0
    while i < len(ws):
        if ws[i][6]:
            i += 1
            continue
        j = i
        big = lambda pid: len(norm("".join(w["t"] for w in byid[pid]["words"]))) >= 4  # noqa: E731
        while j + 1 < len(ws) and not ws[j + 1][6] and ws[j + 1][2] == ws[i][2] and ws[j + 1][3] - ws[j][4] < 2.5 and ws[j + 1][4] - ws[i][3] < 14 \
                and not (ws[j + 1][0] != ws[j][0] and big(ws[j + 1][0]) and len(norm("".join(w[5] for w in ws[i:j + 1]))) >= 4):      # 一整句一整句分開，才能只救一句
            j += 1
        L = ws[i:j + 1]
        t = "".join(w[5] for w in L)
        q, c, s = norm(t), L[0][2], L[0][3]
        ids = list(dict.fromkeys(w[0] for w in L))
        rs = [note.get("cut", {}).get(str(x)) for x in ids]
        by = next((x for x in rs if x), "") or next((WHY.get((byid[x].get("why") or "").split("->")[0].split(" ")[0], "") for x in ids if byid[x].get("why")), "")
        rep, twin = 0.0, ""
        for p, t2, q2 in kept:
            if p["words"][0]["c"] == c and abs(p["words"][0]["s"] - s) < 90 and (r := like(q, q2)) > rep:
                rep, twin = r, t2
        fill = len(q) <= 2 or all(ch in FILL for ch in q)
        if CUE.search(t):
            sc, why = .1, by or "像拍攝時的對話"
        elif fill:
            sc, why = .05, by or "贅詞"
        elif rep >= .7:
            sc, why = .15, by or "別的地方講過一樣的"
        else:
            sc, why = .32 + min(len(q), 24) / 60, by or "內容剪掉了"
            if NUM.search(t):
                sc, why = sc + .22, why + "，裡面有數字"
            if any(n in q for n in names):
                sc, why = sc + .2, why + "，裡面有名稱"
            if any(like(q, b) > .7 and len(b) >= 4 for b in back):
                sc, why = .9, "你以前救回過這種"
            elif any(like(q, g) > .8 for g in gone if len(g) >= 4):
                sc = .2
        put("cut", c, s, L[-1][4], t, why, sc, [[w[0], w[1]] for w in L], i, j, twin if rep >= .7 else "")
        i = j + 1
    # 2) 留著，但可能還要剪
    doubt = {str(k): v for k, v in (note.get("doubt") or {}).items()}
    at = {(w[0], w[1]): n for n, w in enumerate(ws)}
    for n, (p, t, q) in enumerate(kept):
        L = [(k, w) for k, (w, on) in enumerate(zip(p["words"], p["wkeep"])) if on]
        sc, why, tw = 0, "", ""
        if str(p["id"]) in doubt:
            sc, why = .9, doubt[str(p["id"])] or "Claude 拿不準"
        elif any(len(g) >= 4 and like(q, g) > .85 and like(g, q) > .6 for g in gone):
            sc, why = .85, "你以前會刪這種"
        elif CUE.search(t):
            sc, why = .8, "像拍攝時的對話"
        elif all(ch in FILL for ch in q):
            sc, why = .7, "只有贅詞"
        elif len(q) >= 4:
            for p2, t2, q2 in kept[n + 1:n + 9]:
                if p2["words"][0]["c"] == p["words"][0]["c"] and p2["words"][0]["s"] - p["words"][-1]["e"] < 45 and like(q, q2) > .75 and like(q2, q) > .5 and len(q2) >= len(q) * .7:
                    sc, why, tw = .8, "後面又講了一次", t2
                    break
        elif len(q) <= 1:
            sc, why = .55, "只有一個字"
        if sc:
            put("more", L[0][1]["c"], L[0][1]["s"], L[-1][1]["e"], t, why, sc, [[p["id"], k] for k, _ in L], at[(p["id"], L[0][0])], at[(p["id"], L[-1][0])], tw)
    # 3) 沒人講話、停太久的地方（照風格剪的影片本來就有只看畫面的鏡頭，不列）
    if not edl.get("seq") and not (job.get("mode") == "nocut" or edl.get("nocut")):
        for c, s, e in ST.context(job_path)["spans"]:
            t = s
            for w in [w for w in ws if w[2] == c and w[6] and w[4] > s and w[3] < e] + [[0, 0, c, e, e, "", 1]]:
                if w[3] - t > 1.5:
                    put("gap", c, t + .12, w[3] - .12, f"停了 {w[3] - t:.1f} 秒", "沒有講話", .7, [])
                t = max(t, w[4])
    out.sort(key=lambda x: (x["c"], x["s"]))
    left = [x for x in out if not x["ok"]]
    return {"items": out, "n": {"cut": sum(x["side"] == "cut" for x in out), "wrong": sum(x["side"] == "cut" and x["score"] >= .6 for x in left), "more": sum(x["side"] != "cut" for x in left)}, "learned": len(past)}
