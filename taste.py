# -*- coding: utf-8 -*-
"""剪輯師的喜好：Claude 記下他說過、改過的習慣，之後每次剪片、做封面、剪精華都會先看。
存在 config\\taste.json：{"*": 每個品牌都適用, 品牌: 只有這個品牌}，每一條一句話。使用者可以在 AI 分頁看和改。"""
import os

import studio as ST

FP = os.path.join(ST.BASE, "config", "taste.json")
MOST = 40


def get(brand=None):
    d = ST._read(FP, {})
    return {"all": d.get("*") or [], "brand": d.get(brand) or [] if brand else []}


def put(brand, everyone, own):
    f = lambda L: [x for x in dict.fromkeys(str(x).strip()[:120] for x in L or []) if x][:MOST]  # noqa: E731
    d = ST._read(FP, {})
    d["*"] = f(everyone)
    if brand:
        d[brand] = f(own)
    os.makedirs(os.path.dirname(FP), exist_ok=True)
    ST._write(FP, d)


def add(brand, text, only=False):
    """only：只有這個品牌適用"""
    t, g = str(text).strip()[:120], get(brand)
    if not t:
        return "沒有內容"
    k = "brand" if only and brand else "all"
    if t in g["all"] + g["brand"]:
        return "已經記過了"
    g[k] = (g[k] + [t])[-MOST:]                                   # 太多時丟掉最舊的
    put(brand, g["all"], g["brand"])
    return "記住了"


def text(brand=None):
    g = get(brand)
    L = g["all"] + g["brand"]
    return "\n\n## 這位剪輯師的喜好（他以前說過的，一定要照做；跟這次的要求衝突時，以這次為準）\n- " + "\n- ".join(L) if L else ""


def tool(brand):
    """給 agent.run 的工具"""
    return {"remember": ("記住剪輯師的喜好，以後每支影片都會照做。只有他說出長期的喜好或同樣的事講第二次才記（例如「以後都不要…」「我不喜歡…」），一次性的要求不要記", {
        "text": ("字", "一句話，寫清楚要怎麼做"), "only_brand": ("字", "（可不填）只有這個品牌適用就填 是")}, lambda text, only_brand="": add(brand, text, only_brand == "是"))}
