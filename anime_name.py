"""中文動畫名稱 → 官方英文名、日文名、羅馬拼音。
順序：記過的（config\\anime_names.json）→ 中文維基百科找到日文名 → AniList 核對 → 都沒有才問一次 Claude，答案也要 AniList 有這部才算。
維基百科和 AniList 都是免費公開 API。只查使用者打的那一部，不做大量下載（AniList 的規定）。"""
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import studio as ST

WIKI, ANI = "https://%s.wikipedia.org/w/api.php", "https://graphql.anilist.co"
UA = "VideoAI/1.0 (+https://github.com/jacknack901/VideoAI)"
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "anime_names.json")
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_L, _MISS = threading.Lock(), {}


def norm(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(s or "")).lower())


def _json(u, data=None):
    h = {"User-Agent": UA, "Accept": "application/json", **({"Content-Type": "application/json"} if data else {})}
    with urllib.request.urlopen(urllib.request.Request(u, data=data, headers=h), timeout=10) as r:
        return json.loads(r.read(3_000_000).decode("utf-8", "replace"))


def base(q):
    """拿掉第幾季、劇場版這些字"""
    s = re.sub(r"\s*(第\s*[0-9一二三四五六七八九十]+\s*[季期部]|最終季|劇場版|剧场版|電影版|動畫版?|season\s*\d+)\s*", " ", q, flags=re.I).strip()
    return s or q


def _wiki(lang="ja", **q):
    """→ [(中文條目名, 那個語言的名稱)]，照相關程度排"""
    d = _json(WIKI % "zh" + "?" + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "redirects": 1, "converttitles": 1, "prop": "langlinks", "lllang": lang, "lllimit": 50, **q}))
    ps = sorted((d.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 0))
    cut = lambda t: re.sub(r"\s*[(（][^)）]*[)）]\s*$", "", t)
    return [(cut(p["title"]), cut(p["langlinks"][0]["title"])) for p in ps if p.get("langlinks")]


def _ani(names):
    """names：日文、羅馬拼音或中文名 → 名稱真的對得上的那一部，沒有回傳 None"""
    names = list(dict.fromkeys(n for n in names if n))[:7]
    if not names:
        return None
    q = "query(%s){%s}" % (",".join(f"$s{i}:String" for i in range(len(names))), " ".join(f"a{i}:Page(perPage:6){{media(search:$s{i},type:ANIME){{id format popularity title{{romaji english native}} synonyms}}}}" for i in range(len(names))))
    d = (_json(ANI, json.dumps({"query": q, "variables": {f"s{i}": n for i, n in enumerate(names)}}).encode()).get("data") or {})
    for i, n in enumerate(names):
        best, k = None, norm(n)
        for m in (d.get(f"a{i}") or {}).get("media") or []:
            t = m.get("title") or {}
            al = [norm(x) for x in (t.get("native"), t.get("romaji"), t.get("english")) if x]
            hit = 3 if k in al else 2 if k in [norm(x) for x in m.get("synonyms") or []] else 1 if len(k) >= 4 and any(a.startswith(k) for a in al) else 0
            sc = (hit, m.get("format") == "TV", m.get("popularity") or 0)
            if hit and (best is None or sc > best[0]):
                best = (sc, t)
        if best:
            t = best[1]
            return {"en": t.get("english") or "", "ro": t.get("romaji") or "", "ja": t.get("native") or ""}
    return None


def _claude(q):
    """前面都找不到才用：很短的一題"""
    import claude_call as CC
    if not CC.status().get("ok"):
        return []
    t, _ = CC.call(f"中文動畫名稱（可能是簡稱或別名）：{q}\n這是哪一部日本動畫？只輸出一行：日文原名|羅馬拼音。不確定就輸出：無", what="動畫名稱", system="你是動畫資料管理員。只輸出要求的那一行。")
    ln = next((x for x in t.splitlines() if "|" in x), "")
    return [x.strip(" `") for x in ln.split("|")][:2]


def find(q, hint=""):
    """hint：對照表裡的標籤，有的話答案必須是那一部。
    → {zh, en, ro, ja, by} 或 None。連不上網路時丟出 RuntimeError"""
    q = re.sub(r"\s+", " ", str(q)).strip()[:60]
    k = norm(q)
    if not k or not CJK.search(q):
        return None
    with _L:                                                     # 同一個名稱同時問兩次，只查一次
        c = ST._read(FILE, {})
        if k in c:
            return c[k]
        if time.time() - _MISS.get(k, 0) < 600:
            return None
        b, r, bad = base(q), None, 0
        ask = list(dict.fromkeys([q, b]))
        w, near = [], []
        h = hint.replace("_", " ")
        ok = lambda r: r if r and (not h or norm(h) in norm(r["ro"]) + "|" + norm(r["en"])) else None
        if h:                                                    # 對照表認得的，直接核對，不用查維基百科
            try:
                r = _ani([h])
                r = r if r and (norm(h) in (norm(r["ro"]), norm(r["en"])) or len(norm(h)) >= 8) else None
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return None
        try:
            if not r:
                w = _wiki(titles="|".join(ask))
                near = _wiki(generator="search", gsrsearch=b + " 動畫", gsrlimit=5)
        except (OSError, ValueError, KeyError, TypeError):
            bad += 1
        near.sort(key=lambda x: abs(len(norm(x[0])) - len(norm(b))))
        same = [ja for zh, ja in near if norm(zh).startswith(norm(b)) or norm(b) in norm(zh)]
        ja = [x[1] for x in w] + same
        try:
            r = r or ok(_ani(ja + ask))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            bad += 1
        by = "資料庫"
        if not r and bad < 2 and not h:
            try:
                r, by = _ani(_claude(b)), "Claude"
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
                pass
        if not r and bad and w and not h:                                  # AniList 連不上，至少有維基百科的名稱
            try:
                en = _wiki("en", titles=b)
            except (OSError, ValueError, KeyError, TypeError):
                en = []
            return {"zh": q, "en": en[0][1] if en else "", "ro": "", "ja": w[0][1], "by": "維基百科"}
        if not r:
            if bad == 2:
                raise RuntimeError("查名稱的網站連不上，請檢查網路")
            if not bad:
                _MISS[k] = time.time()
            return None
        r = {"zh": q, **r, "by": by}
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        ST._write(FILE, {**c, k: r})
        return r
