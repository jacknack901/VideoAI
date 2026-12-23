"""動畫片段：用 Sakugabooru 的公開 API 搜尋作畫片段，使用者挑一支、選好秒數，才下載那一支，存進「素材庫\\動畫片段」。
- 由軟體照使用者的搜尋直接查，不讓 Claude 去這個網站（它的 robots.txt 不收 AI 爬蟲）。不做批次下載。
- 只顯示標為安全（rating:s）的片段。兩次查詢之間至少隔 1 秒，10 分鐘內同樣的搜尋不重查。
- 片段是動畫公司的版權。作品、來源網址記在該資料夾的「來源.json」，要查或撤換時用。
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import aigen as G
import anime_name as AN
import assets as AS
import studio as ST

HOST = "https://www.sakugabooru.com"
UA = "VideoAI/1.0 (+https://github.com/jacknack901/VideoAI)"
LIM, MAXS = 30, 15.0                                            # 一頁幾支、一段最長幾秒
VID = {"mp4", "webm"}
# 中文作品名 → 標籤裡會有的字。只是搜尋字，真正的標籤用 /tag.json 查，所以不用完全一樣
NAMES = {
    "海賊王": "one_piece", "航海王": "one_piece", "火影忍者": "naruto", "火影": "naruto", "博人傳": "boruto", "七龍珠": "dragon_ball", "龍珠": "dragon_ball", "死神": "bleach", "鬼滅之刃": "kimetsu_no_yaiba", "鬼滅": "kimetsu_no_yaiba",
    "咒術迴戰": "jujutsu_kaisen", "咒術": "jujutsu_kaisen", "進擊的巨人": "shingeki_no_kyojin", "巨人": "shingeki_no_kyojin", "我的英雄學院": "my_hero_academia", "英雄學院": "my_hero_academia", "獵人": "hunter_x_hunter", "鏈鋸人": "chainsaw_man", "電鋸人": "chainsaw_man",
    "間諜家家酒": "spy_x_family", "藍色監獄": "blue_lock", "排球少年": "haikyuu", "灌籃高手": "slam_dunk", "一拳超人": "one_punch_man", "路人超能100": "mob_psycho", "靈能百分百": "mob_psycho", "鋼之鍊金術師": "fullmetal_alchemist", "鋼鍊": "fullmetal_alchemist",
    "葬送的芙莉蓮": "sousou_no_frieren", "芙莉蓮": "sousou_no_frieren", "我推的孩子": "oshi_no_ko", "孤獨搖滾": "bocchi_the_rock", "刀劍神域": "sword_art_online", "從零開始的異世界生活": "re:zero", "關於我轉生變成史萊姆這檔事": "tensei_shitara_slime", "史萊姆": "tensei_shitara_slime",
    "無職轉生": "mushoku_tensei", "為美好的世界獻上祝福": "kono_subarashii", "新世紀福音戰士": "evangelion", "福音戰士": "evangelion", "eva": "evangelion", "鋼彈": "gundam", "機動戰士鋼彈": "gundam", "水星的魔女": "suisei_no_majo", "寶可夢": "pokemon", "神奇寶貝": "pokemon",
    "數碼寶貝": "digimon", "遊戲王": "yu-gi-oh", "美少女戰士": "sailor_moon", "庫洛魔法使": "cardcaptor_sakura", "名偵探柯南": "detective_conan", "柯南": "detective_conan", "魯邦三世": "lupin", "jojo": "jojo", "jojo的奇妙冒險": "jojo", "出包王女": "to_love", "命運之夜": "fate",
    "fate": "fate", "空之境界": "kara_no_kyoukai", "魔法少女小圓": "madoka", "小圓": "madoka", "天元突破": "gurren_lagann", "天元突破紅蓮螺巖": "gurren_lagann", "斬服少女": "kill_la_kill", "星際牛仔": "cowboy_bebop", "反叛的魯路修": "code_geass", "魯路修": "code_geass",
    "妖精的尾巴": "fairy_tail", "黑色五葉草": "black_clover", "炎炎消防隊": "fire_force", "東京喰種": "tokyo_ghoul", "東京復仇者": "tokyo_revengers", "怪獸8號": "kaijuu_8", "膽大黨": "dandadan", "我獨自升級": "solo_leveling", "紫羅蘭永恆花園": "violet_evergarden",
    "你的名字": "kimi_no_na_wa", "你的名字。": "kimi_no_na_wa", "天氣之子": "tenki_no_ko", "鈴芽之旅": "suzume", "烙印勇士": "berserk", "工作細胞": "hataraku_saibou", "輝夜姬想讓人告白": "kaguya-sama", "更衣人偶墜入愛河": "bisque_doll", "更衣人偶": "bisque_doll", "銀魂": "gintama",
    "幽遊白書": "yu_yu_hakusho", "聖鬥士星矢": "saint_seiya", "北斗神拳": "hokuto_no_ken", "犬夜叉": "inuyasha", "血界戰線": "kekkai_sensen", "異世界": "isekai", "偶像大師": "idolmaster", "少女與戰車": "girls_und_panzer", "賽馬娘": "uma_musume", "藍色時期": "blue_period", "藥師少女的獨語": "kusuriya_no_hitorigoto",
}
# 動作和特效，可以跟作品一起選
FX = [("fighting", "打鬥"), ("explosions", "爆炸"), ("fire", "火焰"), ("lightning", "閃電"), ("beams", "光束"), ("smoke", "煙霧"), ("liquid", "水、液體"), ("debris", "碎片"), ("wind", "風"), ("flying", "飛行"), ("running", "奔跑"), ("morphing", "變形"), ("impact_frames", "衝擊畫面")]
_C, _L, _last = {}, threading.Lock(), [0.0]
SEEN = {}                                                       # 搜尋過的片段：下載只接受這裡面的，不收外面傳來的網址
JOB = {"id": 0, "running": False, "msg": "", "err": "", "stop": False, "result": None}


def get(path, **q):
    u = HOST + path + "?" + urllib.parse.urlencode(q)
    with _L:
        t = _C.get(u)
        if t and time.time() - t[0] < 600:
            return t[1]
        time.sleep(max(0.0, 1.0 - (time.time() - _last[0])))
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=20) as r:
                d = json.loads(r.read(6_000_000).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise RuntimeError("網站說查得太快了，等一分鐘再試" if e.code in (421, 429) else "網站現在不讓軟體查詢（%d），請稍後再試" % e.code) from e
        except (OSError, ValueError) as e:
            raise RuntimeError("連不上 Sakugabooru，請檢查網路，或稍後再試") from e
        finally:
            _last[0] = time.time()
        if len(_C) > 80:
            _C.clear()
        _C[u] = (time.time(), d)
        return d


def words(q):
    """使用者打的英文、羅馬拼音 → 標籤用的字"""
    return re.sub(r"[^\w:!?.'+\-]+", "_", q.strip().lower()).strip("_")


def known(q, loose=False):
    """對照表。loose：名稱只對上一部分也算，查不到正式名時才用"""
    q = AN.base(re.sub(r"\s+", " ", q.strip().lower()))
    for k in (q, q.replace(" ", "")):
        if k in NAMES:
            return NAMES[k]
    c = [k for k in NAMES if loose and len(q) >= 2 and len(k) >= 2 and AN.CJK.search(k) and (k in q or q in k)]
    return NAMES[max(c, key=len)] if c else None


def _look(w):
    r = get("/tag.json", name_pattern=w, order="count", limit=20)
    return [{"t": x["name"], "n": int(x.get("count") or 0), "k": int(x.get("type") or 0)} for x in r if isinstance(x, dict) and int(x.get("count") or 0) > 0]


def _rank(o, w):
    return sorted(o, key=lambda x: (x["t"] != w, x["k"] != 3, -x["n"]))[:8]         # 3 是作品


def official(q):
    """中文 → 官方名稱，給畫面顯示。對照表認得的要是同一部"""
    return AN.find(q, known(q) or "")


def by_name(n):
    """正式名稱 → 標籤。整個名稱先查，沒有再縮短，縮短查到的要核對是不是同一部"""
    full = [x for x in (n.get("ro"), n.get("en")) if x]
    tr = []
    for x in full:
        head = re.split(r"\s*[:：]\s+|\s+-\s+", x)[0]
        tr += [words(x), words(head)]
    for x in full:
        ws = re.findall(r"[a-z0-9]+", x.lower())
        tr += ["_".join(ws[:3]), "_".join(ws[:2])] if len(ws) > 2 else ["_".join(ws)]
    keys = [AN.norm(x) for x in full]
    for w in [x for x in dict.fromkeys(tr) if len(x) >= 3][:6]:
        o = []
        for x in _look(w):
            t = AN.norm(re.sub(r"_(series|season_\d+|\d)$", "", x["t"]))
            if any(t.startswith(k) or k.startswith(t) and len(t) >= min(6, len(k)) for k in keys):
                o.append(x)
        if o:
            return _rank(o, w)
    return []


def tags(q):
    """→ 符合的標籤，片段多的排前面。[{t, n 幾支, k 種類}]"""
    w = known(q)
    if w is None and AN.CJK.search(q):
        err, n = None, None
        try:
            n = AN.find(q)
        except RuntimeError as e:
            err = e
        if n:
            o = by_name(n)
            if o or not known(q, True):
                return o
        w = known(q, True)
        if w is None:
            raise ValueError(str(err) if err else "找不到這個名稱的正式英文名，請換完整的作品名，或直接打英文")
    w = w or words(q)
    return _rank(_look(w), w) if w else []


def nice(t):
    zh = next((k for k, v in NAMES.items() if v == t or t in (v + "_series",)), None)
    return zh or t.replace("_series", "").replace("_", " ")


def search(tag="", fx="", page=1, order="score"):
    t = [x for x in (tag, fx) if x and not re.search(r"\s", x)]
    if order == "score":
        t.append("order:score")
    r = get("/post.json", tags=" ".join([*t, "rating:s"]), limit=LIM, page=max(1, int(page)))
    out = []
    for x in r if isinstance(r, list) else []:
        e = str(x.get("file_ext") or os.path.splitext(str(x.get("file_url")))[1][1:]).lower()
        f = str(x.get("file_url") or "")
        if x.get("rating") != "s" or e not in VID or not f.startswith(HOST + "/"):
            continue
        p = {"id": int(x["id"]), "url": f, "th": str(x.get("preview_url") or ""), "w": int(x.get("width") or 0), "h": int(x.get("height") or 0), "mb": round(int(x.get("file_size") or 0) / 1048576, 1), "tags": str(x.get("tags") or "").split(), "src": str(x.get("source") or "")[:80]}
        SEEN[p["id"]] = {**p, "ext": e, "name": nice(tag) if tag and tag not in dict(FX) else ""}
        out.append(p)
    return {"items": out, "more": isinstance(r, list) and len(r) >= LIM, "page": int(page)}


# ------------------------------------------------------------------ 素材庫
def lib_dir():
    return os.path.join(ST.library_root(), "動畫片段")


def notes():
    return ST._read(os.path.join(lib_dir(), "來源.json"), {})


def library():
    n, out = notes(), []
    for r, _, fs in os.walk(lib_dir()):
        for f in fs:
            if os.path.splitext(f)[1].lower() == ".mp4" and not f.startswith("_"):
                p = os.path.join(r, f)
                k = os.path.relpath(p, lib_dir()).replace("\\", "/")
                out.append({"f": k, "n": os.path.splitext(f)[0], "dur": n.get(k, {}).get("dur", 0), "page": n.get(k, {}).get("page", ""), "m": os.path.getmtime(p)})
    return sorted(out, key=lambda x: -x["m"])


def lib_path(f):
    p = os.path.realpath(os.path.join(lib_dir(), str(f)))
    if not p.startswith(os.path.realpath(lib_dir()) + os.sep) or not p.lower().endswith(".mp4") or not os.path.isfile(p):
        raise ValueError("素材庫裡找不到這個片段")
    return p


def thumb(f):
    """片段中間的一張小圖"""
    p = lib_path(f)
    d = os.path.join(lib_dir(), "_縮圖")
    os.makedirs(d, exist_ok=True)
    o = os.path.join(d, re.sub(r"[^\w]+", "_", f) + f"_{int(os.path.getmtime(p))}.jpg")
    if not os.path.exists(o):
        G.run("-ss", f"{max(0, AS.dur(p) / 2):.2f}", "-i", p, "-frames:v", "1", "-vf", "scale=320:-2", o)
    return o


def remove(f):
    os.remove(lib_path(f))
    n = notes()
    n.pop(f, None)
    ST._write(os.path.join(lib_dir(), "來源.json"), n)


def use(f):
    """素材庫的片段 → 這支影片的素材。已經加過就直接用"""
    p, k = lib_path(f), None
    n = notes().get(f, {})
    al = ST._read(os.path.join(G.CTX["work"], "assets.json"), {})
    k = next((a["key"] for a in al.values() if a.get("anime") == f and not a.get("dup_of") and os.path.exists(a["path"])), None)
    if not k:
        import shutil
        dst = G.unique(AS.asset_dir(G.CTX["proj"]), os.path.splitext(os.path.basename(p))[0], ".mp4")
        shutil.copy(p, dst)
        k = AS.add_file(G.CTX["proj"], dst, os.path.splitext(os.path.basename(p))[0], "broll")["key"]
        G.patch_asset(k, keep_bg=True, anime=f, src_page=n.get("page", ""))
    return k


def used():
    """這支影片用到的片段 → [{n, page, src}]"""
    al, n = ST._read(os.path.join(G.CTX["work"], "assets.json"), {}), notes()
    on = {p["key"] for p in ST._read(os.path.join(G.CTX["work"], "placements.json"), []) if p.get("source") != "removed"} | {m.get("key") for m in ST._read(os.path.join(G.CTX["work"], "marks.json"), [])}
    out = {}
    for a in al.values():
        if a.get("anime") and a["key"] in on:
            out[a["anime"]] = {"n": a.get("user_title") or a["title"], "page": a.get("src_page", ""), "src": n.get(a["anime"], {}).get("src", "")}
    return list(out.values())


# ------------------------------------------------------------------ 下載一支、剪好、存起來
def _save(j, p):
    x = SEEN.get(int(p["id"]))
    if not x:
        raise ValueError("請重新搜尋一次，再選這個片段")
    a, b = max(0.0, float(p["a"])), float(p["b"])
    if not .3 <= b - a <= MAXS + .05:
        raise ValueError(f"片段要在 0.3 到 {MAXS:.0f} 秒之間")
    mute = bool(p.get("mute", True))
    os.makedirs(lib_dir(), exist_ok=True)
    page, n = f"{HOST}/post/show/{x['id']}", notes()
    for f, q in n.items():                                       # 一樣的片段存過了
        if q.get("id") == x["id"] and abs(q["a"] - a) < .05 and abs(q["b"] - b) < .05 and q.get("mute") == mute and os.path.exists(os.path.join(lib_dir(), f)):
            return f
    tmp = os.path.join(lib_dir(), f"_下載中_{x['id']}.{x['ext']}")
    out = None
    try:
        import webimg
        rq = urllib.request.Request(x["url"], headers={"User-Agent": UA})
        try:
            with urllib.request.build_opener(webimg._Safe).open(rq, timeout=30) as r, open(tmp, "wb") as w:
                tot, got = int(r.headers.get("Content-Length") or 0), 0
                for c in iter(lambda: r.read(1 << 18), b""):
                    if j["stop"]:
                        raise RuntimeError("已取消")
                    got += len(c)
                    if got > 300_000_000:
                        raise RuntimeError("這支檔案太大（超過 300 MB），請換一支")
                    w.write(c)
                    j["msg"] = f"下載中 {got * 100 // tot}%" if tot else f"下載中 {got >> 20} MB"
        except OSError as e:
            raise RuntimeError("下載沒有完成，請再試一次") from e
        d = AS.dur(tmp)
        if d <= 0 or a >= d - .2:
            raise ValueError("這支影片打不開，或選的時間超過片尾")
        b = min(b, d)
        j["msg"] = "剪片段…"
        nm = str(p.get("name") or x["name"] or "動畫片段").strip()
        out = G.unique(lib_dir(), nm, ".mp4")
        af = [] if not mute else ["-an"]
        r = subprocess.run([ST.FF, "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", tmp, "-map", "0:v:0", *(["-map", "0:a?"] if not mute else []), "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,format=yuv420p", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                            *af, *(["-c:a", "aac", "-b:a", "192k"] if not mute else []), "-movflags", "+faststart", out], capture_output=True, creationflags=G.NOWIN)
        if r.returncode or AS.dur(out) <= 0:
            raise RuntimeError("片段沒有剪成功，請換一支試試")
        f = os.path.relpath(out, lib_dir()).replace("\\", "/")
        n = notes()
        n[f] = {"id": x["id"], "a": round(a, 2), "b": round(b, 2), "mute": mute, "dur": round(b - a, 2), "page": page, "src": x["src"], "tags": x["tags"][:40], "time": time.strftime("%Y-%m-%d %H:%M")}
        ST._write(os.path.join(lib_dir(), "來源.json"), n)
        return f
    except BaseException:
        if out and os.path.exists(out):
            os.remove(out)
        raise
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def start(p):
    if JOB["running"]:
        raise ValueError("上一支還在下載，等它完成")
    JOB.update(id=JOB["id"] + 1, running=True, msg="準備下載…", err="", stop=False, result=None)

    def go():
        try:
            JOB["result"] = _save(JOB, p)
        except Exception as e:  # noqa: BLE001
            JOB["err"] = str(e)[:200] or type(e).__name__
        finally:
            JOB["running"] = False
    threading.Thread(target=go, daemon=True).start()
    return JOB["id"]
