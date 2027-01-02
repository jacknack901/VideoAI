"""VideoAI transcript editor - local server.
usage: python editor_server.py <project>/job.json
Builds a 540p working copy (first run only), then opens http://localhost:<port> in the browser.
"""
import base64
import hashlib
import http.server
import json
import mimetypes
import re
import urllib.parse
import urllib.request
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import appwin  # noqa: E402
import frame as FR  # noqa: E402
import roughcut as R  # noqa: E402
import learn  # noqa: E402
import brand_id as BI  # noqa: E402
import proofread as PR  # noqa: E402
import assets as AS  # noqa: E402
import ai_tools as AT  # noqa: E402
import aigen as AG  # noqa: E402
import hyper as HY  # noqa: E402
import insert as IN  # noqa: E402
import fixed as FX  # noqa: E402
import sakuga as SK  # noqa: E402
import pick as PK  # noqa: E402
import studio as ST0  # noqa: E402
import quick as QK  # noqa: E402
import vcut as VC  # noqa: E402
import bgmskip as BK  # noqa: E402

JOB = os.path.abspath(sys.argv[1])
PROJ = os.path.dirname(JOB)
AG.setup(PROJ, JOB, lambda: threading.Thread(target=run_cut, daemon=True).start(), ST0.library_root())
WORK = os.path.join(PROJ, "work")
EDL = os.path.join(WORK, "edl_final.json")
HTML = os.path.join(BASE, "editor", "index.html")
FF = shutil.which("ffmpeg")
FP = shutil.which("ffprobe")

job = json.load(open(JOB, encoding="utf-8"))
clips = json.load(open(os.path.join(WORK, "clips.json"), encoding="utf-8"))
AUTO = R.fix_phrases(WORK)
NOTES = os.path.join(WORK, "notes.json")
NOTEDIR = os.path.join(WORK, "notes")
STYLE = os.path.join(BASE, "config", "style_profile.json")
ASSETS_IDX = os.path.join(BASE, "analysis", "assets.json")
_style = json.load(open(STYLE, encoding="utf-8")) if os.path.exists(STYLE) else {}
ASSET_ROOT = ST0.library_root()
SFX_DIR = os.path.join(ASSET_ROOT, "最常使用")
NOTE_LOCK = threading.Lock()
def run_export(cmd, log):
    """開始輸出。stdin 一定要接空的，不然 ffmpeg 可能會停下來等鍵盤"""
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


import onejob  # noqa: E402

render_proc = {"p": None, "log": os.path.join(WORK, "render_log.txt")}
PROXY = None
PROOF = {"running": False, "pct": 0, "msg": "", "result": None}
ASCAN = {"running": False, "pct": 0, "msg": ""}
CGEN = {"running": False, "pct": 0, "msg": ""}
CLOCK = threading.Lock()
SJOB = {"running": False, "what": "", "pct": 0, "msg": "", "err": ""}      # AI 製作 background job
SF_SEM = threading.Semaphore(3)
FRESH_LOCK = threading.RLock()
CARD_LOCK = threading.Lock()
PIPE = {"queue": []}


MARKS = os.path.join(WORK, "marks.json")
MARK_LOCK = threading.Lock()


def dump_json(obj, path):
    """寫完才換上去：別人不會讀到寫一半的檔案，當機也不會弄壞專案"""
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    for i in range(40):
        try:
            return os.replace(tmp, path)
        except PermissionError:                # Windows：剛好有人在讀
            time.sleep(0.05)
    os.replace(tmp, path)


def load_marks():
    return json.load(open(MARKS, encoding="utf-8")) if os.path.exists(MARKS) else []


def CV():
    """cover module, reloaded when its file changes (updates without restarting the editor)"""
    import importlib
    import cover
    m = os.path.getmtime(cover.__file__)
    if getattr(CV, "_m", None) not in (None, m):
        cover = importlib.reload(cover)
    CV._m = m
    return cover


def run_cover_gen():
    CGEN.update(running=True, pct=0, msg="準備中…")
    try:
        st = CV().run(JOB, lambda f, m: CGEN.update(pct=round(100 * f), msg=m))
        CGEN.update(msg=f"完成：{len(st['variants'])} 個封面，點一下可以修改")
    except Exception as e:  # noqa: BLE001
        CGEN.update(msg=f"產生失敗：{e}")
    CGEN["running"] = False
EST_OFFSETS, _t = [], 0.0
for _c in clips:
    EST_OFFSETS.append(round(_t, 3))
    _t += _c["duration"]
EST_TOTAL = round(_t, 3)
PROG = {"msg": "準備中…", "done": 0, "total": len(clips) + 1, "error": ""}


def dur(path):
    out = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def build_proxy():
    def cb(frac, msg):
        if frac is not None:
            PROG.update(done=round(frac * len(clips), 3))
        PROG.update(msg=msg)
    return R.build_proxy(clips, WORK, cb)


def load_notes():
    return json.load(open(NOTES, encoding="utf-8")) if os.path.exists(NOTES) else []


def save_notes(n):
    tmp = NOTES + ".tmp"
    json.dump(n, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, NOTES)


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name)[-120:] or "file"


AUD = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")
MY_SFX, MY_BGM = "我的音效", os.path.join("BGM", "我的音樂")
AS_LOCK = threading.Lock()


def import_asset(name, n, read, only=""):
    """從電腦拖進來的檔案：圖片、影片進這支影片的素材資料夾；聲音進素材庫（45 秒以上當配樂）。only 是 bgm 或 sfx：影片只留聲音"""
    stem, ext = os.path.splitext(os.path.basename(name.replace("\\", "/")))
    ext = {".jpeg": ".jpg", ".jfif": ".jpg"}.get(ext.lower(), ext.lower())
    aud = ext in AUD
    if not aud and ext not in AS.IMG | AS.VID:
        return {"error": f"「{name[-30:]}」不是圖片、影片或聲音檔"}
    if ASCAN["running"]:
        return {"error": "正在更新素材，等它跑完再拖進來"}
    d = os.path.join(ASSET_ROOT, MY_SFX) if aud else AS.asset_dir(PROJ)
    os.makedirs(d, exist_ok=True)
    if shutil.disk_usage(d).free < n + 2e9:
        return {"error": "磁碟空間不夠"}
    tmp = os.path.join(d, f".{AG.new_id()}.part")
    try:
        with open(tmp, "wb") as f:
            left = n
            while left > 0:
                b = read(min(1 << 20, left))
                if not b:
                    return {"error": "檔案沒有傳完，請再拖一次"}
                f.write(b)
                left -= len(b)
        with AS_LOCK:
            sec = AS.dur(tmp) if ext not in AS.IMG else 0
            if ext not in AS.IMG and sec <= 0:
                return {"error": f"「{name[-30:]}」打不開"}
            if only and ext in AS.VID:
                try:
                    rel, ss = fresh("media").take(tmp, stem, None, music=only == "bgm")
                except (ValueError, RuntimeError) as e:
                    return {"error": f"「{name[-30:]}」{e}"}
                return {"sound": rel, "bgm": only == "bgm", "lead": ss}
            if aud:
                sub = MY_BGM if sec >= 45 else MY_SFX
                os.makedirs(os.path.join(ASSET_ROOT, sub), exist_ok=True)
                dst = AG.unique(os.path.join(ASSET_ROOT, sub), stem, ext)
                os.replace(tmp, dst)
                return {"sound": os.path.relpath(dst, ASSET_ROOT).replace("/", "\\"), "bgm": sub == MY_BGM, "dur": round(sec, 1)}
            if ext in AS.IMG:
                from PIL import Image
                try:
                    with Image.open(tmp) as im:
                        gif = ext == ".gif" and getattr(im, "is_animated", False)
                        im.load()
                except Exception:  # noqa: BLE001
                    return {"error": f"「{name[-30:]}」不是可以用的圖片"}
                if gif:                                          # 會動的 GIF 轉成影片才會動
                    g = tmp[:-5] + ".gif"
                    os.replace(tmp, g)
                    try:
                        tmp, ext = IN.normal(g), ".mp4"
                    finally:
                        os.remove(g)
            dst = AG.unique(d, stem, ext)
            os.replace(tmp, dst)
            a = AS.import_file(PROJ, dst)
        return {"key": a["key"], "type": a["type"], "dur": a.get("dur"), "title": a["title"]}
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def sound_library():
    out = []
    if os.path.exists(ASSETS_IDX) and not ST0._read(ST0.SETTINGS, {}).get("library"):
        for a in json.load(open(ASSETS_IDX, encoding="utf-8")):
            if a.get("type") == "audio":
                rel = a["path"].replace("/", "\\")
                out.append({"p": rel, "d": a.get("dur"), "kind": "BGM" if rel.upper().startswith("BGM") else "SFX"})
    else:
        for root, _, files in os.walk(ASSET_ROOT):
            for f in files:
                if os.path.splitext(f)[1].lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"):
                    rel = os.path.relpath(os.path.join(root, f), ASSET_ROOT)
                    out.append({"p": rel, "d": None, "kind": "BGM" if rel.upper().startswith("BGM") else "SFX"})
        have = {o["p"].replace("/", "\\") for o in out}
        for sub in (MY_SFX, MY_BGM):                            # 自己拖進來的，不在舊的索引裡
            if os.path.isdir(os.path.join(ASSET_ROOT, sub)):
                for f in sorted(os.listdir(os.path.join(ASSET_ROOT, sub))):
                    rel = f"{sub}\\{f}".replace("/", "\\")
                    if os.path.splitext(f)[1].lower() in AUD and rel not in have:
                        out.append({"p": rel, "d": None, "kind": "BGM" if sub == MY_BGM else "SFX"})
    if os.path.isdir(ST0.AI_MUSIC):
        for f in sorted(os.listdir(ST0.AI_MUSIC), reverse=True):
            if f.lower().endswith((".mp3", ".wav")):
                out.append({"p": ST0.AI_PRE + f, "d": None, "kind": "BGM", "ai": True})
    try:                                                         # 整理過的音效：長度寫真正有聲音的那一段
        import sfx
        ix = sfx._index()
        for o in out:
            if o["kind"] == "SFX" and (r := ix.get(sfx._key(ST0.sound_path(ASSET_ROOT, o["p"])))):
                o["d"] = r["d"]
    except Exception:  # noqa: BLE001
        pass
    favs = {n for v in (_style.get("audio", {}).get("sfx_map") or {}).values() for n in (v if isinstance(v, list) else [v])}
    for o in out:
        o["fav"] = os.path.splitext(os.path.basename(o["p"].replace("\\", "/")))[0] in favs
    return out


AG.CTX["sounds"] = sound_library


FXSCAN = {"on": False}


def scan_sfx():
    """打開剪輯器時在背景把還沒整理過的音效整理好，用的時候才不用等"""
    if FXSCAN["on"]:
        return
    FXSCAN["on"] = True
    try:
        n = fresh("sfx").scan([ST0.sound_path(ASSET_ROOT, s["p"]) for s in sound_library() if s["kind"] == "SFX"])
        if n:
            print(f"整理好 {n} 個音效（拿掉前面的空白、大小聲調成一樣）", flush=True)
    except Exception as e:  # noqa: BLE001
        print("音效整理略過：", repr(e)[:200], flush=True)
    finally:
        FXSCAN["on"] = False


def voice_gain():
    """輸出時人聲會調到 -16；預覽播的是原音，所以音效要反過來縮放，聽起來的比例才跟成品一樣"""
    def go():
        n = t = 0.0
        for i, c in enumerate(json.load(open(os.path.join(WORK, "clips.json"), encoding="utf-8"))):
            f = os.path.join(WORK, f"clip{i}.wav")
            if os.path.exists(f):
                n += ST0.level(f) * c["duration"]
                t += c["duration"]
        return max(.3, min(1.6, 10 ** (-(n / t if t else 0) / 20)))
    return QK.cached("voice_gain", go, 1e9)


AIBASE = os.path.join(WORK, "ai_base.json")


def keep_base(old):
    """使用者第一次動 AI 剪好的版本之前，先記下它的樣子。之後的差別就是「AI 剪錯的地方」"""
    if old.get("state") and old.get("_saved_by") != "transcript editor":
        dump_json({"t": old.get("_saved_at") or 0, "sig": learn.sig(AUTO), **{k: old["state"].get(k) or {} for k in ("status", "wkeep")}, "cuts": old.get("cuts") or [], "extra": old.get("extra") or []}, AIBASE)


def distill_soon():
    """輸出成品代表剪接定案了：學到的夠多就請 Claude 歸納成規則"""
    def go():
        try:
            r = fresh("learn").distill(job.get("brand"))
            print("學到新的剪接規則：" + "；".join(r) if r else "剪接習慣：還沒有新規則", flush=True)
        except Exception as e:  # noqa: BLE001
            print("歸納習慣略過：", str(e)[:200], flush=True)
    threading.Thread(target=go, daemon=True).start()


def learn_now(state=None, ins=None, cuts=None, extra=None):
    """record the user's corrections for the learning system (never blocks editing)."""
    if NOCUT():
        return   # 已剪好的影片不是自動粗剪的結果，不拿來學習
    try:
        if state is None:
            if not os.path.exists(EDL):
                return
            e = json.load(open(EDL, encoding="utf-8"))
            if "state" not in e:
                return
            state, ins, cuts, extra = e["state"], e.get("insert_after", {}), e.get("cuts"), e.get("extra")
        learn.record(os.path.basename(PROJ), job.get("brand"), AUTO, state, ins, load_notes(), json.load(open(AIBASE, encoding="utf-8")) if os.path.exists(AIBASE) else None, cuts, extra, WORK)
    except Exception as ex:  # noqa: BLE001
        print("學習紀錄略過：", ex, flush=True)


def output_state():
    """is the rough-cut / final file older than the latest edit?"""
    import onejob
    edl_t = os.path.getmtime(EDL) if os.path.exists(EDL) else 0
    res = {}
    for key, pat in (("rough", "粗剪_預覽_*.mp4"), ("final", "成品_*.mp4"), ("bili", "B站版_*.mp4")):
        fs = [f for o_ in ST0.outdirs(PROJ) for f in __import__("glob").glob(os.path.join(__import__("glob").escape(o_), pat)) if "_預覽_" not in f or key == "rough"]
        if fs:
            t = max(os.path.getmtime(f) for f in fs)
            res[key] = {"time": time.strftime("%m/%d %H:%M", time.localtime(t)), "outdated": t < (edl_t if key == "rough" else max(onejob.edited(WORK), os.path.getmtime(os.path.join(WORK, "bili.json")) if key == "bili" and os.path.exists(os.path.join(WORK, "bili.json")) else 0))}
    return res


def fix_text(man, ai_mem, pid, i, orig):
    v = man.get(str(pid), {}).get(str(i))
    if v is None:
        v = ai_mem.get(str(pid), {}).get(str(i))
    return orig if v is None else v


def reload_proofread():
    global PR
    t = os.path.getmtime(os.path.join(BASE, "proofread.py"))
    if t != getattr(PR, "_loaded_mtime", None):
        import importlib
        PR = importlib.reload(PR)
        PR._loaded_mtime = t


def refresh_subtitles():
    """rewrite output/粗剪_逐字稿.srt right away (seconds) so it always matches the edit + text fixes."""
    try:
        hot_reload()
        phrases = json.loads(json.dumps(AUTO))
        edl = json.load(open(EDL, encoding="utf-8")) if os.path.exists(EDL) else {}
        R.apply_edl(phrases, edl)
        PR.apply_to_phrases(phrases, WORK)
        spans = R.final_spans(phrases, clips, WORK, edl)
        R.write_srt(phrases, spans, os.path.join(PROJ, "output"))
        SUBS["time"] = time.strftime("%H:%M:%S")
    except Exception as e:  # noqa: BLE001
        print("字幕檔更新失敗：", e, flush=True)


SUBS = {"time": None}
_sub_timer = [None]


def en_look(SB, ch, kind):
    """英文字幕的大小和位置，跟輸出一樣"""
    if not any(x.get("en") for x in ch):
        return {}
    for x in ch:
        if x.get("en"):
            x["ek"] = SB.en_fit(x["en"], kind)
    size, y, ey = SB.EN[kind]
    return {"en": {"size": size / SB.LINE, "y": y, "ey": ey}}


def refresh_subtitles_soon():
    if _sub_timer[0]:
        _sub_timer[0].cancel()
    _sub_timer[0] = threading.Timer(1.0, refresh_subtitles)
    _sub_timer[0].start()


def pv_state(items, pls):
    """用到的大影片在背景做預覽用的小影片。→ {key: 做好了沒}"""
    try:
        with open(MARKS, encoding="utf-8") as f:
            used = {m.get("key") for m in json.load(f) if m.get("kind") == "insert"}
    except (OSError, ValueError):
        used = set()
    used |= {p["key"] for p in pls if p.get("source") != "removed"}
    out = {}
    for a in items:
        if a["key"] in used and a.get("type") == "video" and not VC.ready(a, WORK):
            r = QK.pv_need(WORK, a)
            if r is not None:
                out[a["key"]] = r
                if not r:
                    QK.pv_make(WORK, dict(a))
    return out


def assets_state():
    try:
        with MARK_LOCK:
            fresh("automarks").endmark(JOB)                      # 品牌的結尾影片：排在時間軸最後面
            fresh("automarks").ctamark(JOB)                      # 講到「訂閱」時的按鈕動畫
    except Exception as e:  # noqa: BLE001
        print("結尾畫面略過：", e, flush=True)
    d = AS.asset_dir(PROJ)
    cache_p = os.path.join(WORK, "assets.json")
    cache = json.load(open(cache_p, encoding="utf-8")) if os.path.exists(cache_p) else {}
    files = {os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs if os.path.splitext(f)[1].lower() in AS.IMG | AS.VID}
    known = {a["path"]: a for a in cache.values() if a["path"] in files or ((a.get("motion") or a.get("dup_of") or a.get("ext")) and os.path.exists(a["path"]))}
    new_files = sorted(f for f in files if f not in known)
    pl_p = os.path.join(WORK, "placements.json")
    pls = json.load(open(pl_p, encoding="utf-8")) if os.path.exists(pl_p) else []
    rep_p = os.path.join(WORK, "asset_report.json")
    rep = json.load(open(rep_p, encoding="utf-8")) if os.path.exists(rep_p) else None
    for a in known.values():
        a["cut"] = a.get("type") == "image" and not a.get("keep_bg") and os.path.exists(AS.cut_path(WORK, a["key"]))
        a["cutv"] = bool(VC.ready(a, WORK))
    return {"assets": sorted(known.values(), key=lambda a: a["file"]), "new_files": [os.path.basename(f) for f in new_files],
            "cutting": CUT,
            "placements": [p for p in pls if p.get("source") != "removed"], "removed": [p["key"] for p in pls if p.get("source") == "removed"],
            "report": rep, "scan": ASCAN, "folder": d, "vlm": bool(QK.cached("vlm", AS.vlm_ok, 30)), "pv": pv_state(known.values(), pls)}


CUT = {"running": False, "msg": ""}


def export_now():
    """正在跑的輸出。剪輯器中途重開過，或是從工作台按的，也找得到"""
    p = render_proc["p"]
    return p if p and p.poll() is None else onejob.found(WORK)


def kill_tree(p):
    """連同它開的 ffmpeg 一起停"""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        p.terminate()
        subprocess.run(["pkill", "-P", str(p.pid)])
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()


def movie_kind():
    return FR.kind(job, clips)


def is_tall():
    return FR.tall(clips, job)


def fixed_state():
    return FX.state(job.get("brand"), WORK, movie_kind())


def run_cut():
    """remove backgrounds of all image assets in the background (the editor keeps working)."""
    if CUT["running"]:
        return
    CUT.update(running=True, msg="去背中…")
    try:
        import importlib
        importlib.reload(AS)
        n = AS.cut_all(PROJ, lambda f, m: CUT.update(msg=m))
        CUT.update(msg=f"去背完成（{n} 張）" if n else "")
    except Exception as e:  # noqa: BLE001
        CUT.update(msg=f"去背失敗：{e}")
    CUT["running"] = False


def run_assets():
    global AS
    ASCAN.update(running=True, pct=0, msg="準備中…")
    try:
        import importlib
        AS = importlib.reload(AS)
        r = AS.run(JOB, lambda f, m: ASCAN.update(pct=round(100 * f), msg=m))
        ASCAN.update(msg=f"完成：素材 {r['assets']} 個，配好 {r['placed']} 個，還缺 {len(r['missing'])} 項")
    except Exception as e:  # noqa: BLE001
        ASCAN.update(msg=f"分析失敗：{e}")
    ASCAN["running"] = False


def run_proofread():
    PROOF.update(running=True, pct=0, msg="AI 校稿中…", result=None)
    try:
        reload_proofread()
        r = PR.run(JOB, lambda f: PROOF.update(pct=round(100 * f)))
        refresh_subtitles()
        PROOF.update(result=r, msg="完成" if r.get("ai") else f"專有名詞修正 {r.get('glossary', 0)} 處（沒有登入 Claude，只用專有名詞表）")
    except Exception as e:  # noqa: BLE001
        PROOF.update(msg=f"校稿失敗：{e}")
    PROOF["running"] = False


_AUTO_M = [os.path.getmtime(os.path.join(WORK, "phrases.json"))]


def auto_sync():
    """逐字稿被改過（Claude 重新聽過、還原）→ 重新讀"""
    m = os.path.getmtime(os.path.join(WORK, "phrases.json"))
    if m != _AUTO_M[0]:
        AUTO[:] = R.fix_phrases(WORK)
        _AUTO_M[0] = os.path.getmtime(os.path.join(WORK, "phrases.json"))


def current_state():
    auto_sync()
    phrases = json.loads(json.dumps(AUTO))
    edl = json.load(open(EDL, encoding="utf-8")) if os.path.exists(EDL) else {}
    R.apply_edl(phrases, edl)
    return phrases, edl.get("insert_after", {})


_RC_MTIME = [os.path.getmtime(os.path.join(BASE, "roughcut.py"))]
def fresh(name):
    """import a helper module, reloading it when its file was updated (no editor restart needed)."""
    import importlib
    with FRESH_LOCK:
        mod = importlib.import_module(name)
        f = getattr(mod, "__file__", None)
        if f and os.path.exists(f):
            m = os.path.getmtime(f)
            if getattr(mod, "_va_mtime", m) != m:
                mod = importlib.reload(mod)
            mod._va_mtime = m
        return mod


CODE_FILES = ("editor_server.py", "voicecut.py", "frame.py", "appwin.py", "binlib.py", "claude_call.py", "agent.py", "taste.py", "styles.py", "autocut.py", "longcut.py", "polish.py", "steady.py", "bilingual.py", "subtitles.py", "ears.py", "review.py", "teaser.py", "sfx.py", "edit_ai.py", "talk.py", "cover_ai.py", "cover_pics.py", "media.py", "claude_pack.py", "reel.py", "reel_edit.py", "learn.py", "brand_id.py", "ai_tools.py", "aigen.py", "hyper.py", "insert.py", "pick.py", "quick.py", "vcut.py", "bgmskip.py", "sakuga.py", "anime_name.py", "fixed.py", "onejob.py", "safe.py")   # roughcut.py / proofread.py reload by themselves


def code_mtime():
    return max(os.path.getmtime(os.path.join(BASE, f)) for f in CODE_FILES if os.path.exists(os.path.join(BASE, f)))


STARTED_CODE = code_mtime()


def hot_reload():
    """pick up a fixed roughcut.py without restarting the editor."""
    global R
    t = os.path.getmtime(os.path.join(BASE, "roughcut.py"))
    if t != _RC_MTIME[0]:
        import importlib
        R = importlib.reload(R)
        _RC_MTIME[0] = t
        print("已載入更新後的剪輯程式。", flush=True)


def run_studio(what):
    """AI 導演／找精華／檢查 — 都在本機背景執行"""
    try:
        ST = fresh("studio")
        ctx = ST.context(JOB)
        cb = lambda f, m: SJOB.update(pct=round(100 * f), msg=m)  # noqa: E731
        if what == "direct":
            r = ST.direct(ctx, sound_library(), cb)
            SJOB.update(msg=f"找到 {len(r['items'])} 個適合加字卡的地方" + ("" if r["ai"] else "（沒有登入 Claude，只用規則找）"))
        elif what == "shorts":
            r = ST.find_shorts(ctx, progress=cb)
            SJOB.update(msg=f"找到 {len(r['items'])} 段精華" + ("" if r["ai"] else "（沒有登入 Claude，只用規則評分）"))
        elif what == "precheck":
            r = ST.precheck(ctx, ASSET_ROOT)
            w_, h_ = FR.size(is_tall(), 1080)
            T_ = FX.tops(job.get("brand"), WORK, movie_kind(), w_ / h_)
            hit = [p for p in ST0._read(os.path.join(WORK, "placements.json"), []) if p.get("source") != "removed" and p.get("c") is not None and FX.clear(T_, p) is not None]
            if w_ < h_:
                import safe
                bad = [p for p in ST0._read(os.path.join(WORK, "placements.json"), []) if p.get("source") != "removed" and p.get("c") is not None and p.get("x") is not None and safe.out(p["x"], p["y"], p["w"])]
                if bad:
                    r.insert(0, {"lv": "warn", "msg": f"{len(bad)} 張圖超出短影音的安全範圍，會被平台的按鈕或文字蓋住", "c": bad[0]["c"], "t": bad[0]["t"], "fix": "dodge"})
            if hit:
                r.insert(0, {"lv": "warn", "msg": f"{len(hit)} 張圖和角落的固定圖示疊在一起", "c": hit[0]["c"], "t": hit[0]["t"], "fix": "dodge"})
            ST._write(os.path.join(WORK, "precheck.json"), {"items": r, "time": time.strftime("%m-%d %H:%M")})
            SJOB.update(msg="檢查完成")
    except Exception as e:  # noqa: BLE001
        SJOB.update(err=str(e), msg=f"沒有完成：{e}")
    SJOB.update(running=False, pct=100)


CLJ = {"running": False, "id": 0}


# ---- 美顏：先在背景找出整支影片的臉在哪裡（本機算）
FACE = {"running": False, "pct": 0, "err": ""}


def face_state():
    return {**FACE, "ready": bool(fresh("beauty").load(WORK, False))}


def run_faces():
    try:
        if not os.path.exists(os.path.join(WORK, "proxy.json")):
            raise ValueError("影片還在準備，等可以播放了再試")
        BE = fresh("beauty")
        BE.track(WORK, json.load(open(os.path.join(WORK, "clips.json"), encoding="utf-8")), lambda p: FACE.update(pct=int(p * 100)))
    except Exception as e:  # noqa: BLE001
        FACE.update(err="找臉沒有成功：" + str(e)[:160])
    finally:
        FACE["running"] = False


# ---- 配樂混音：章節配樂或剪接改了，就在背景重混一條（本機算，不花用量）
MIX = {"running": False, "sig": None, "k": "", "msg": "", "err": "", "rep": []}


def mix_sig():
    o = []
    for n in ("edl_final.json", "marks.json", "studio.json", "assets.json", "phrases.json", "../job.json"):
        try:
            o.append(os.path.getmtime(os.path.join(WORK, n)))
        except OSError:
            o.append(0)
    return o


def run_mix():
    try:
        while True:
            sig = mix_sig()
            if MIX["k"]:                                        # 已經有一條可以聽，等你改完再混
                time.sleep(3)
                if mix_sig() != sig:
                    continue
            try:
                MU, DJ = fresh("music"), fresh("dj")
                parts, total = MU.timeline(JOB)
                k = DJ.key(parts, total, ASSET_ROOT) if parts else ""
                rep = []
                if k and k != MIX["k"]:
                    _, rep = DJ.ensure(WORK, parts, total, ASSET_ROOT, lambda m: MIX.update(msg=m))
                    MIX.update(rep=rep)
                MIX.update(k=k, err="")
            except Exception as e:  # noqa: BLE001
                MIX.update(err=str(e)[:200])
            MIX.update(sig=sig, msg="")
            if mix_sig() == sig:
                return
    finally:
        MIX["running"] = False


ALLOW = {"all": False, "ev": threading.Event(), "yes": False}     # 對話裡的 Claude 要執行自己寫的程式：每次問；按過「都允許」就到剪輯器關掉為止


def code_gate(jid):
    def gate(why, code):
        if ALLOW["all"]:
            return True
        ALLOW["ev"].clear()
        ALLOW["yes"] = False
        CLJ.update(ask={"why": why, "code": code[:20000], "n": int(time.time() * 1000)}, msg="Claude 在等你允許")
        t0 = time.time()
        while CLJ["id"] == jid and not ALLOW["ev"].wait(.5) and time.time() - t0 < 900:      # 一直沒人按就當作不允許
            pass
        CLJ.pop("ask", None)
        return CLJ["id"] == jid and ALLOW["yes"]
    return gate


def run_claude(jid, task, say, at=None):
    alive = lambda: CLJ["id"] == jid  # noqa: E731
    msg = lambda m: CLJ.update(msg=m) if alive() else None  # noqa: E731
    CLJ["th"] = threading.get_ident()
    try:
        if task == "ask":                                       # 照你說的改：看畫面 → 改 → 自己檢查。這裡直接套用，畫面重新載入就好
            r = fresh("edit_ai").run(JOB, f"http://127.0.0.1:{port}/", say, sound_library(), at, msg, alive, refresh_subtitles_soon, gate=code_gate(jid))
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task == "teaser":                                    # 開頭預告
            r = fresh("teaser").make(JOB, say, sound_library(), msg, alive)
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task in ("rough", "first") and fresh("claude_call").fast():      # 快速粗剪：讀逐字稿一次剪完，十幾秒。要細看的在「檢查剪接」
            msg("Claude 正在讀逐字稿、粗剪…")
            r, use = fresh("claude_pack").run(JOB, task, [], "", lambda f, m: msg(m))
            refresh_subtitles_soon()
            if alive():
                CLJ.update(running=False, task=task, applied=r, use={**use, "note": ""}, reply="")
            return
        if task in ("rough", "first", "card", "full"):          # 粗剪、字卡、全部一次做：也讓 Claude 自己做、自己看、自己改
            E = fresh("edit_ai")
            r = E.run(JOB, f"http://127.0.0.1:{port}/", E.JOBS[task], sound_library(), None, msg, alive, refresh_subtitles_soon, name=fresh("claude_pack").TASKS[task][0])
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task == "style":                                     # 照我的風格剪主影片：直式挑鏡頭重剪，橫式走全部一次做
            q, AU, LC = json.loads(say or "{}"), fresh("autocut"), fresh("longcut")
            if LC.fits(JOB):                                   # 長片、素材好幾段：看完全部 → 寫大綱 → 照故事剪
                r = LC.run(JOB, sound_library(), ASSET_ROOT, str(q.get("say") or ""), msg, alive)
                clips[:] = json.load(open(os.path.join(WORK, "clips.json"), encoding="utf-8"))
                refresh_subtitles_soon()
                if alive():
                    CLJ.update(running=False, task=task, **(r or {}))
                return
            tall, has = AU.ready(JOB)
            if not has:
                raise ValueError("這個方向還沒有風格，先學一種")
            if q.get("style") and q["style"] != "auto":
                fresh("styles").choose(JOB, tall, q["style"])
            if tall:
                r = AU.run(JOB, sound_library(), str(q.get("say") or ""), msg, alive, q.get("style") or "auto")
                refresh_subtitles_soon()
            else:
                E = fresh("edit_ai")
                r = E.run(JOB, f"http://127.0.0.1:{port}/", E.JOBS["full"] + (f"\n剪輯師另外說（最重要）：{q['say'][:800]}" if q.get("say") else ""), sound_library(), None, msg, alive, refresh_subtitles_soon, name="照我的風格剪")
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task == "english":                                   # 字幕順一遍、配英文
            r = fresh("bilingual").make(JOB, msg, alive, say == "missing")
            refresh_subtitles_soon()
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task == "polish":                                    # 收停頓、修接點、整支重聽比對（都在本機，不用 Claude）
            t = fresh("polish").run(JOB, msg, alive)
            refresh_subtitles_soon()
            if alive():
                CLJ.update(running=False, task=task, applied={"count": {}, "bad": [], "found": [], "say": t, "go": 0}, reply=t)
            return
        if task == "long_apply":                                # 直接套用 work\\long\\plan.json（已經寫好的鏡頭清單）
            LC = fresh("longcut")
            P = json.load(open(os.path.join(WORK, "long", "plan.json"), encoding="utf-8"))
            bad = LC.check(P, clips, json.load(open(os.path.join(WORK, "phrases.json"), encoding="utf-8")), pics=os.path.join(WORK, "long"))
            if bad:
                raise ValueError("、".join(bad[:8]))
            LC.gather(JOB)
            r = LC.apply(JOB, P, sound_library(), msg, None, ASSET_ROOT)
            refresh_subtitles_soon()
            if alive():
                CLJ.update(running=False, task=task, applied={"count": r, "bad": [], "found": [], "say": str(P.get("outline") or ""), "go": 0}, reply=str(P.get("outline") or ""))
            return
        if task == "reel":                                      # 一鍵精華短影音：剪好、看過試片，再排進輸出
            q = json.loads(say or "{}")
            r = fresh("reel").make(JOB, str(q.get("say") or ""), sound_library(), bool(q.get("wide")), msg, alive, q.get("id"), q.get("style"))
            if alive() and r:
                queue_shorts([r["first"]])
                CLJ.update(running=False, task=task, **r)
            return
        if task == "style_learn":                               # 看使用者喜歡的影片，學剪法
            q = json.loads(say or "{}")
            r = fresh("styles").learn(q.get("folder") or "", str(q.get("name") or ""), msg, alive)
            if alive() and r:
                CLJ.update(running=False, task=task, style=r["id"], reply=r["reply"], use=r["use"])
            return
        if task == "bili":                                      # B 站版：找業配和導流的段落
            r = fresh("bili").find(JOB, msg)
            if alive():
                CLJ.update(running=False, task=task, **r)
            return
        if task in ("cover", "cover_edit"):                     # 封面
            q, CA = json.loads(say or "{}"), fresh("cover_ai")
            v = next((x for x in fresh("cover").load_state(os.path.dirname(os.path.abspath(JOB))).get("variants", []) if x["id"] == str(q.get("id"))), None) if task == "cover_edit" else None
            if v and v["spec"].get("ai") and q.get("to") != "bili" and fresh("claude_call").full():      # 跟右邊的對話是同一個 Claude、同一段對話
                try:
                    r = fresh("edit_ai").run(JOB, f"http://127.0.0.1:{port}/", "", sound_library(), None, msg, alive, refresh_subtitles_soon, gate=code_gate(jid), cover=q)
                    if alive():
                        CLJ.update(running=False, task=task, **(r or {}))
                    return
                except fresh("agent").Unsupported as e:
                    print("改用一問一答的方法：", e, flush=True)
            f = (lambda: CA.make(JOB, str(q.get("say") or ""), q.get("layout"), 3, lambda _, m: msg(m), alive, q.get("refs") or [], q.get("now"))) if task == "cover" else (lambda: CA.revise(JOB, str(q.get("id")), str(q.get("say") or ""), "bili" if q.get("to") == "bili" else None, lambda _, m: msg(m), alive, q.get("refs") or [], q.get("boxes") or [], q.get("now")))
            r = f()
            if alive():
                CLJ.update(running=False, task=task, **(r or {}))
            return
        if task == "music":                                     # 一鍵配樂：不走指令，直接回傳每一段
            segs, use = fresh("music").plan(JOB, sound_library(), ASSET_ROOT, lambda m: CLJ.update(msg=m) if CLJ["id"] == jid else None)
            if CLJ["id"] == jid:
                CLJ.update(running=False, task=task, segs=segs, use=use)
            return
        if task == "post":                                      # 發佈文案
            q = json.loads(say or "{}")
            _, use = fresh("posts").make(JOB, q.get("id") or "main", q.get("plats"), str(q.get("hint") or ""), lambda m: CLJ.update(msg=m) if CLJ["id"] == jid else None)
            if CLJ["id"] == jid:
                CLJ.update(running=False, task=task, use=use)
            return
        text, use = fresh("claude_pack").run(JOB, task, sound_library() if task == "pick" else [], say, lambda f, m: CLJ.update(msg=m) if CLJ["id"] == jid else None, apply_now=False, url=f"http://127.0.0.1:{port}/")
        res = {"text": text, "use": use}
    except Exception as e:  # noqa: BLE001
        res = {"error": str(e)}
    if CLJ["id"] == jid:                     # 按過取消的就不理它
        CLJ.update(running=False, task=task, **res)


def queue_shorts(ids):
    start = not PIPE["queue"]
    PIPE["failed"] = {k: v_ for k, v_ in PIPE.get("failed", {}).items() if k not in ids}
    PIPE["queue"].extend(i for i in ids if i not in PIPE["queue"])
    if start:
        threading.Thread(target=run_short_queue, daemon=True).start()


def run_short_queue():
    """精華短片一支一支輸出"""
    ids = PIPE["queue"]
    while ids:
        sid = ids[0]
        with open(render_proc["log"], "w", encoding="utf-8") as log:
            p = run_export([sys.executable, os.path.join(BASE, "finish.py"), JOB, "--short", sid], log)
            render_proc["p"] = p
            p.wait()
        if p.returncode:
            PIPE.setdefault("failed", {})[sid] = open(render_proc["log"], encoding="utf-8", errors="replace").read()[-300:]
        ids.pop(0)


STRIP = {"running": False, "failed": False}


def strip_state():
    """時間軸縮圖：整支工作檔每 2 秒一格，拼成一張圖（只做一次）"""
    fp, mp = os.path.join(WORK, "strip.jpg"), os.path.join(WORK, "strip.json")
    if os.path.exists(fp) and os.path.exists(mp):
        return {"ready": True, **json.load(open(mp))}
    if PROXY and not STRIP["running"] and not STRIP["failed"]:
        STRIP["running"] = True

        def job_():
            try:
                total = PROXY["total"]
                step = max(2.0, total / 1500)
                n, cols = int(total / step) + 1, 40
                rows = -(-n // cols)
                vert = FR.tall(clips, job)
                tw, th = (30, 54) if vert else (96, 54)
                tmp = fp + ".tmp.jpg"
                r = subprocess.run([FF, "-v", "error", "-y", "-skip_frame", "nokey" if total > 3600 else "default", "-i", os.path.join(WORK, "proxy.mp4"), "-an", "-frames:v", "1",
                                    "-vf", f"fps=1/{step:.4f}:round=up,scale={tw}:{th},tile={cols}x{rows}", "-q:v", "4", tmp], capture_output=True,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if r.returncode or not os.path.exists(tmp):
                    raise RuntimeError(r.stderr.decode("utf-8", "replace")[-200:])
                os.replace(tmp, fp)
                json.dump({"step": step, "cols": cols, "tw": tw, "th": th, "n": n}, open(mp, "w"))
            except Exception as e:  # noqa: BLE001
                STRIP["failed"] = True
                print("時間軸縮圖略過：", e, flush=True)
            STRIP["running"] = False
        threading.Thread(target=job_, daemon=True).start()
    return {"ready": False, "failed": STRIP["failed"]}


def line_text(ids, text):
    """整行字幕直接改：把新文字對回這一行的每個字（時間不變），標點留著，斷行才不會亂"""
    PUN = "，。！？、,.!?；;：:"
    byid = {str(p["id"]): p for p in AUTO}
    corr = PR.load_corr(WORK)
    man = corr.setdefault("manual", {})
    shown = PR.merged(corr)
    ws, tails = [], []
    for pid, k in ids:
        t = byid[str(pid)]["words"][k]["t"]
        core = t.rstrip(PUN + " ")
        ws.append({"t": core or t})
        tails.append(t[len(core):] if core else "")
    before = "".join(shown.get(str(pid), {}).get(str(k), byid[str(pid)]["words"][k]["t"]) for pid, k in ids)
    pids = list(dict.fromkeys(str(pid) for pid, _ in ids))
    prev = {pid: dict(man.get(pid, {})) for pid in pids}
    ch = PR.align(ws, text)
    for i, (pid, k) in enumerate(ids):
        pid, k = str(pid), str(k)
        orig, new = byid[pid]["words"][int(k)]["t"], ch.get(i, ch.get(str(i)))
        val = orig if new is None else (new.rstrip(PUN) + tails[i] if new else "")
        auto = PR.merged({x: corr.get(x, {}) for x in ("memory", "glossary", "ai")}).get(pid, {}).get(k)
        m = man.setdefault(pid, {})
        if val == (auto if auto is not None else orig):
            m.pop(k, None)
        else:
            m[k] = val
    for pid in pids:
        if not man.get(pid):
            man.pop(pid, None)
    import difflib
    strip = lambda x: re.sub(f"[{re.escape(PUN)}\\s]", "", x)  # noqa: E731
    a, b = strip(before), strip(text)
    terms = None
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "replace" and a2 - a1 == b2 - b1 and a2 - a1 <= 6:        # 同長度的替換才學（真的是錯字，不是改寫）
            lo, hi = a1, a2
            while hi - lo < 2 and hi < len(a):
                hi += 1
            w, r = a[lo:hi], b[b1:b1 + hi - lo]
            terms = PR.glossary_terms(job, WORK) if terms is None else terms
            if a2 - a1 >= 3 or any(r in t for t in terms):                 # 太短又不是專有名詞就不記，免得下次改錯
                PR.remember(w, r)
    PR.save_corr(WORK, corr)
    refresh_subtitles_soon()
    return {"ok": True, "prev": prev, "next": {pid: dict(man.get(pid, {})) for pid in pids}}


def scene_frame(t):
    """分鏡縮圖（從工作檔抓，存起來下次就快）"""
    d = os.path.join(WORK, "_frames")
    os.makedirs(d, exist_ok=True)
    fp = os.path.join(d, f"{int(t * 100)}.jpg")
    if not os.path.exists(fp):
        with SF_SEM:
            subprocess.run([FF, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", os.path.join(WORK, "proxy.mp4"), "-frames:v", "1", "-vf", "scale=-2:200",
                            "-q:v", "5", fp], capture_output=True)
    return fp


def NOCUT():
    """「已剪好」project: nothing is cut automatically (only what the user deletes)."""
    if job.get("mode") == "nocut":
        return True
    try:
        return bool(json.load(open(EDL, encoding="utf-8")).get("nocut")) if os.path.exists(EDL) else False
    except ValueError:
        return False


def SEQ():
    """照風格剪好的鏡頭順序（autocut.py），存檔和算片段都要帶著"""
    e = ST0._read(EDL, {}) if os.path.exists(EDL) else {}
    return {k: e[k] for k in ("seq", "seq_on", "mute", "zoom") if e.get(k)}


def REV():
    """現在鏡頭順序的代號：畫面打開以後，剪接被別的地方（Claude、還原、手動換檔）換掉就會不一樣"""
    return hashlib.md5(json.dumps(SEQ().get("seq") or []).encode()).hexdigest()[:10]


OKEYS = ("seq", "seq_on", "mute", "zoom", "insert_after", "extra", "cuts", "splits")


def set_order(b):
    """b.seq：照新順序播的 [[c, s, e]…]；b.back：上一次回傳的 old，用來復原。→ {"old", "now"}"""
    e = ST0._read(EDL, {}) if os.path.exists(EDL) else {}
    if not e.get("state"):
        return {"error": "還沒存檔，請再試一次"}
    old, new = {k: e.get(k) for k in OKEYS}, dict(e)
    if b.get("back") is not None:
        for k in OKEYS:
            if b["back"].get(k):
                new[k] = b["back"][k]
            else:
                new.pop(k, None)
    else:
        L = []
        for c, s, t in b.get("seq") or []:
            c, s, t = int(c), round(float(s), 3), round(float(t), 3)
            if not 0 <= c < len(clips) or t - s < .03:
                continue
            if any(x[0] == c and min(x[2], t) - max(x[1], s) > .03 for x in L):
                return {"error": "同一段原片不能出現兩次"}
            if L and L[-1][0] == c and abs(L[-1][2] - s) < .002:         # 又接回去的就合成一段
                L[-1][2] = t
            else:
                L.append([c, s, t])
        if not L:
            return {"error": "沒有片段"}
        ph = json.loads(json.dumps(AUTO))
        R.apply_edl(ph, {"state": e["state"]})
        on = [f"{p['id']}:{i}" for p in ph if p["status"] == "K" for i, k in enumerate(p.get("wkeep") or [True] * len(p["words"])) if k]
        new.update(seq=L, seq_on=on, insert_after={}, extra=[])
    keep_base(e)
    new["_saved_by"], new["_saved_at"] = "transcript editor", time.strftime("%Y-%m-%d %H:%M:%S")
    dump_json(new, EDL)
    return {"ok": True, "old": old, "now": {k: new.get(k) for k in OKEYS}, "rev": REV()}


def spans_for(state, insert_after, extra=None, cuts=None):
    hot_reload()
    phrases = json.loads(json.dumps(AUTO))
    R.apply_edl(phrases, {"state": state})
    return R.final_spans(phrases, clips, WORK, {"insert_after": insert_after, "extra": extra or [], "cuts": cuts or [], "nocut": NOCUT(), **SEQ()})


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            b = open(HTML, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/presence":
            self._json({"proj": os.path.basename(PROJ)})
        elif path in ("/ai.js", "/ui.js", "/fx.js", "/sakuga.js", "/fixed.js", "/reel.js", "/review.js", "/sound.js", "/layout.js", "/app.js", "/bin.js", "/mobile.js", "/mobile.css", "/ui.css"):
            b = open(os.path.join(BASE, "editor", path[1:]), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ("text/css" if path.endswith(".css") else "text/javascript") + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/proxy_status":
            self._json({"ready": PROXY is not None, "proxy": PROXY, **PROG})
        elif path == "/api/data":
            reload_proofread()
            phrases, ins = current_state()
            corr = PR.load_corr(WORK)
            man, ai_mem = corr.get("manual", {}), PR.merged({"memory": corr.get("memory", {}), "glossary": corr.get("glossary", {}), "ai": corr.get("ai", {})})
            self._json({
                "proof": {"has_ai": bool(corr.get("ai_time")), "ai_time": corr.get("ai_time"),
                          "available": None},
                "title": job.get("title", ""), "nocut": NOCUT(), "subtitles": job.get("subtitles", True), "proxy": PROXY or {"offsets": EST_OFFSETS, "total": EST_TOTAL},
                "proxy_ready": PROXY is not None, "outputs": output_state(), "spec": {**ST0.out_spec(), "to": ST0.outdir(PROJ), "lost": bool(ST0.out_spec()["dir"]) and not os.path.isdir(ST0.out_spec()["dir"]), "sizes": ST0.SIZE_ZH, "fpss": ST0.FPS_ZH},
                "rev": REV(), "insert_after": ins, **{k: (json.load(open(EDL, encoding="utf-8")).get(k, []) if os.path.exists(EDL) else []) for k in ("extra", "cuts", "splits", "mute", "zoom")}, "styled": bool(SEQ()),
                "phrases": [{"id": p["id"], "c": p["c"], "why": p.get("why", ""), "flag": p.get("flag", ""),
                             "auto": p.get("why", "") if p["status"] == "D" else "",
                             "w": [[round(w["s"], 2), round(w["e"], 2),
                                    fix_text(man, ai_mem, p["id"], i, w["t"]),
                                    1 if (p["status"] == "K" and k) else 0,
                                    w["t"] if fix_text(man, ai_mem, p["id"], i, w["t"]) != w["t"] else "",
                                    "manual" if str(i) in man.get(str(p["id"]), {}) else
                                    ("ai" if str(i) in ai_mem.get(str(p["id"]), {}) else "")]
                                   for i, (w, k) in enumerate(zip(p["words"], p["wkeep"]))]} for p in phrases]})
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        elif path == "/proxy.mp4":
            self._file(os.path.join(WORK, "proxy.mp4"), "video/mp4")
        elif path == "/report":
            rp = learn.REPORT
            txt = open(rp, encoding="utf-8").read() if os.path.exists(rp) else "還沒有學習紀錄。在剪輯器按「儲存」之後就會開始累積。"
            b = ("<!DOCTYPE html><meta charset='utf-8'><title>學習報告</title><body style='background:#16171b;color:#e6e6ea;"
                 "font:16px/1.8 Microsoft JhengHei,sans-serif;max-width:900px;margin:30px auto;padding:0 20px'><pre style="
                 "'white-space:pre-wrap;font:inherit'>" + txt.replace("&", "&amp;").replace("<", "&lt;") + "</pre>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/assets":
            self._json(assets_state())
        elif path.startswith("/athumb/"):
            fp = os.path.realpath(os.path.join(WORK, "asset_thumbs", urllib.parse.unquote(path[8:])))
            if not fp.startswith(os.path.realpath(os.path.join(WORK, "asset_thumbs"))) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "image/jpeg", 3600)
        elif path == "/afile":
            key = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("key", [""])[0]
            a = QK.assets(WORK).get(key)
            if not a or not os.path.exists(a["path"]):
                return self.send_error(404)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            cp = AS.cut_path(WORK, key)
            vc = VC.ready(a, WORK)
            if vc and not q.get("org"):
                return self._file(vc, "video/webm")
            if q.get("pv") and os.path.exists(QK.pv_path(WORK, key)):
                return self._file(QK.pv_path(WORK, key), "video/mp4")
            if q.get("cut") and a.get("type") == "image" and not a.get("keep_bg") and os.path.exists(cp):
                if q.get("th"):
                    try:
                        return self._file(QK.thumb(cp, os.path.join(WORK, "asset_cut", "th", key + ".webp")), "image/webp", 600)
                    except Exception:  # noqa: BLE001
                        pass
                return self._file(cp, "image/png")
            self._file(a["path"], mimetypes.guess_type(a["path"])[0] or "application/octet-stream")
        elif path == "/cardpng":
            # exact preview of a 字卡 (same drawing code as the export)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            text, style, vert = q.get("text", [""])[0][:60], q.get("style", ["white"])[0], q.get("v", ["0"])[0] == "1"
            import hashlib
            F_ = fresh("finish")
            d = os.path.join(WORK, "_cardcache")
            os.makedirs(d, exist_ok=True)
            hl = q.get("hl", [""])[0][:20]
            try:
                big = round(max(.3, min(4.0, float(q.get("s", ["1"])[0]))), 2)      # 放多大也要一起畫：太寬時會縮到畫面裡，跟輸出一樣
            except ValueError:
                big = 1.0
            fp = os.path.join(d, hashlib.md5(f"{text}|{hl}|{style}|{vert}|{big}|{os.path.getmtime(F_.__file__)}|{os.path.getmtime(F_.cards.__file__)}".encode()).hexdigest() + ".png")
            if not os.path.exists(fp):
                try:
                    with CARD_LOCK:                      # one at a time: the drawing code is loaded on first use
                        if not os.path.exists(fp):
                            F_.text_card_png(text or " ", style, 1080 if vert else 1920, 1920 if vert else 1080, vert, fp + ".tmp.png", big, hl)
                            os.replace(fp + ".tmp.png", fp)
                except Exception as e:  # noqa: BLE001
                    print("字卡預覽失敗：", e, flush=True)
                    return self.send_error(500)
            self._file(fp, "image/png")
        elif path == "/api/card_styles":
            self._json(fresh("finish").MARK_STYLES)
        elif path.startswith("/font/"):
            f = path[6:]
            f = f if re.fullmatch(r"[\w\-]+\.(ttf|otf)", f) and os.path.isfile(os.path.join(BASE, "fonts", f)) else "MantouSans-Regular.ttf"
            self._file(os.path.join(BASE, "fonts", f), "font/ttf", 86400)
        elif path == "/api/suggestions":
            reload_proofread()
            import importlib
            importlib.reload(AS)
            self._json(AS.suggestions(PROJ, job))
        elif path == "/api/glossary":
            reload_proofread()
            self._json({"terms": PR.read_glossary(), "auto": [t for t in PR.glossary_terms(job, WORK) if t not in PR.read_glossary()]})
        elif path == "/api/subs":
            import copy
            SB = fresh("subtitles")
            phrases, _ins = current_state()
            ph2 = json.loads(json.dumps(phrases))              # 比 deepcopy 快好幾倍
            PR.apply_to_phrases(ph2, WORK)
            kind = FR.kind(job, clips)
            st = SB.style_for(kind)
            edl = json.load(open(EDL, encoding="utf-8")) if os.path.exists(EDL) else {}
            sp = R.final_spans(phrases, clips, WORK, {**edl, "nocut": NOCUT()})
            ch = SB.apply_overrides(SB.chunks(ph2, job, st.get("max_chars_per_line", 16), sp, SB.breaks(WORK)), WORK)
            for x_ in ch:
                x_["k"] = SB.fit(x_["text"], kind, st)
            self._json({"on": job.get("subtitles", True), "kind": kind, "lines": ch,
                        "style": {"size": st.get("font_size", 64) / SB.LINE, "x": (st.get("position") or {}).get("x"),
                                  "y": (st.get("position") or {}).get("y")}, **en_look(SB, ch, kind)})
        elif path == "/api/en":                                  # 英文字幕
            self._json(fresh("bilingual").state(JOB))
        elif path == "/api/marks":
            try:
                automarks = fresh("automarks")
                learn.things(WORK)                               # AI 剛放好的先記下原本的樣子
                with MARK_LOCK:
                    n = automarks.generate(JOB)
                    automarks.endmark(JOB)
                if n:
                    print(f"自動放上品牌標籤 {n} 個（例如講到 A賞 就出現 A賞 標籤）", flush=True)
            except Exception as e:  # noqa: BLE001
                print("品牌自動標籤略過：", e, flush=True)
            self._json(load_marks())
        elif path == "/brandfile":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            root = os.path.realpath(os.path.join(BASE, "brands"))
            fp = os.path.realpath(os.path.join(root, q.get("b", [""])[0], q.get("f", [""])[0]))
            if not fp.startswith(root) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path == "/api/covers":
            C = CV()
            st = C.load_state(PROJ)
            st["products"] = C.products(PROJ)
            st["gen"] = CGEN
            st["styles"] = C.STYLES
            self._json(st)
        elif path.startswith("/cimg/"):
            fp = os.path.realpath(os.path.join(WORK, "covers", urllib.parse.unquote(path[6:])))
            if not fp.startswith(os.path.realpath(os.path.join(WORK, "covers"))) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "image/jpeg")
        elif path == "/api/ping":
            self._json({"started": STARTED_CODE, "current": code_mtime(), "project": os.path.basename(PROJ)})
        elif path == "/api/proofread_status":
            self._json({**PROOF, "available": bool(QK.cached("ollama", PR.ollama_ok, 30)), "subs": SUBS["time"]})
        elif path == "/api/brand":
            self._json({"brand": job.get("brand"), "auto": job.get("brand_auto", False),
                        "guess": job.get("brand_guess"), "options": BI.brand_names()})
        elif path == "/api/notes":
            self._json(load_notes())
        elif path == "/api/sounds":
            self._json(sound_library())
        elif path == "/asset":
            rel = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("p", [""])[0]
            fp = os.path.realpath(ST0.sound_path(ASSET_ROOT, rel))
            if not fp.startswith((os.path.realpath(ASSET_ROOT), os.path.realpath(ST0.AI_MUSIC))) or not os.path.isfile(fp):
                return self.send_error(404)
            if "fx=1" in self.path and not rel.upper().startswith("BGM"):       # 整理過的音效：前面沒有空白、大小聲一致，跟輸出用同一份
                x = fresh("sfx").get(fp)
                with open(x["file"], "rb") as f_:
                    b_ = f_.read()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(x["file"])[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(b_)))
                self.send_header("X-Lead", str(x["lead"]))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                return self.wfile.write(b_)
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path == "/api/fx":                                    # 音效的狀況、預覽時要配合人聲的大小
            L_ = [ST0.sound_path(ASSET_ROOT, s["p"]) for s in sound_library() if s["kind"] == "SFX"]
            self._json({"g": voice_gain(), "busy": FXSCAN["on"], "list": fresh("sfx").report(L_) if "list" in self.path else None})
        elif path.startswith("/notes/"):
            fp = os.path.realpath(os.path.join(NOTEDIR, urllib.parse.unquote(path[7:])))
            if not fp.startswith(os.path.realpath(NOTEDIR)) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path == "/api/peaks":
            # 時間軸波形：每段素材每 40ms 一個 0~99 的音量
            import numpy as np
            fp = os.path.join(WORK, "peaks.json")
            if not os.path.exists(fp):
                out = []
                for i in range(len(clips)):
                    try:
                        r = np.asarray(R.load_rms(os.path.join(WORK, f"clip{i}.wav")))
                        r = r[:len(r) // 4 * 4].reshape(-1, 4).max(1)
                        out.append(np.clip((r / max(1.0, np.percentile(r, 98))) ** 0.6 * 99, 0, 99).astype(int).tolist())
                    except Exception:  # noqa: BLE001
                        out.append([])
                if all(out):
                    json.dump(out, open(fp, "w"))
                return self._json({"hz": 25, "clips": out})
            self._json({"hz": 25, "clips": json.load(open(fp))})
        elif path == "/api/strip":
            self._json(strip_state())
        elif path == "/strip.jpg":
            fp = os.path.join(WORK, "strip.jpg")
            if not os.path.exists(fp):
                return self.send_error(404)
            self._file(fp, "image/jpeg")
        elif path == "/api/studio":
            ST = fresh("studio")
            rd = lambda n: ST._read(os.path.join(WORK, n), None)  # noqa: E731
            self._json({"set": ST.settings(WORK), "opt": ST.options(), "job": SJOB, "ai": ST.ai_ok(), "director": rd("director.json"),
                        "shorts": rd("shorts.json"), "qc": rd("qc.json"), "precheck": rd("precheck.json"), "queue": list(PIPE["queue"]),
                        "failed": PIPE.get("failed", {}), "bgm": [{"p": s["p"], "d": s.get("d")} for s in ST.usable_bgm(sound_library())]})
        elif path == "/api/claude":
            CP = fresh("claude_pack")
            d = os.path.join(WORK, "claude")
            op = os.path.join(d, "out.txt")
            CC = fresh("claude_call")
            rd = lambda n: fresh("studio")._read(os.path.join(WORK, n), None)  # noqa: E731
            self._json({"st": CC.status(), "models": CC.MODELS, "efforts": CC.EFFORT, "month": CC.month_use(), "tasks": {k: x[0] for k, x in CP.TASKS.items()},
                        "tokens": {k: CP.export(JOB, k, sounds=sound_library())["tokens"] for k in CP.TASKS if k != "ask"}, "quiz": len((rd("claude/quiz.json") or {}).get("items") or []), "applied": rd("claude/applied.json"),
                        "can_restore": CP.can_restore(WORK), "talk": bool(fresh("talk").get(WORK).get("id")), "chat": (rd("claude/chat.json") or [])[-8:], "auto": rd("claude_auto.json"),
                        "out": open(op, encoding="utf-8-sig").read() if os.path.exists(op) else ""})
        elif path == "/lut":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            CO = fresh("color")
            if q.get("all"):
                d = b""
                for k in [*CO.LOOKS, *CO.user_luts()]:
                    try:
                        t = CO.table(k, {}, 17)
                    except (ValueError, OSError):               # 壞掉的 .cube
                        t = CO.table("none", {}, 17)
                    d += (t * 255 + .5).astype("uint8").tobytes()
            else:
                try:
                    d = (CO.table(q.get("look", ["none"])[0], json.loads(q.get("adj", ["{}"])[0])) * 255 + .5).astype("uint8").tobytes()
                except (ValueError, OSError):
                    return self.send_error(400)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(d)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(d)
        elif path == "/api/look_tips":
            try:
                CO, ST = fresh("color"), fresh("studio")
                fc = fresh("beauty").load(WORK, False)
                sp = ST.context(JOB)["spans"]
                off = (ST._read(os.path.join(WORK, "proxy.json"), {}) or {}).get("offsets") or [0] * 99
                sp = sp[::max(1, len(sp) // 8)][:9]
                m = CO.look_at(os.path.join(WORK, "proxy.mp4"), [off[c] + (s + e) / 2 for c, s, e in sp])
                jb = ST._read(JOB, {})
                self._json({"m": m, "fix": CO.fix(m), "tips": CO.suggest(m, f"{jb.get('title', '')} {jb.get('brand', '')} " + " ".join(x["text"] for x in ST.context(JOB)["lines"][:60]), not fc or bool(fc["tracks"]))})
            except Exception as e:  # noqa: BLE001
                self._json({"err": str(e)[:200]})
        elif path == "/api/faces":
            self._json(face_state())
        elif path == "/facebin":
            fp = os.path.join(WORK, "faces.bin")
            if not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "application/octet-stream")
        elif path == "/facedata":
            fp = os.path.join(WORK, "faces.json")
            if not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "application/json")
        elif path == "/api/bgm_skip":
            pl_ = os.path.join(WORK, "placements.json")
            self._json(BK.state(WORK, QK.assets(WORK), load_marks(), fresh("studio")._read(pl_, [])))
        elif path == "/api/mix":
            if not MIX["running"] and MIX["sig"] != mix_sig():
                MIX["running"] = True
                threading.Thread(target=run_mix, daemon=True).start()
            self._json({x: MIX[x] for x in ("running", "k", "msg", "err", "rep")})
        elif path == "/voicecut":                                # 接好的人聲（voicecut.py）
            k = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("k", [""])[0]
            fp = os.path.join(WORK, "_voicecut", k + ".wav")
            if not re.fullmatch(r"[0-9a-f]{14}", k) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "audio/wav", keep=86400)
        elif path == "/mixfile":
            k = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("k", [""])[0]
            fp = os.path.join(WORK, "mix", k + ".m4a")
            if not re.fullmatch(r"[0-9a-f]{14}", k) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "audio/mp4", keep=86400)
        elif path == "/api/post":
            try:
                self._json(fresh("posts").state(JOB))
            except Exception as e:  # noqa: BLE001
                self._json({"error": str(e)})
        elif path == "/api/quiz":
            self._json(fresh("claude_pack").quiz(WORK, sound_library()))
        elif path == "/api/claude_status":
            self._json(fresh("claude_call").status(fresh=True))
        elif path == "/api/claude_job":
            self._json(CLJ)
        elif path == "/api/studio_job":
            self._json({**SJOB, "queue": list(PIPE["queue"])})
        elif path == "/reelshot":                               # 精華編輯器：每個鏡頭的小圖
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                self._file(fresh("reel_edit").thumb(WORK, int(q["c"][0]), float(q["t"][0])), "image/jpeg")
            except Exception:  # noqa: BLE001
                self.send_error(404)
        elif path == "/api/scenes":
            ST = fresh("studio")
            ctx = ST.context(JOB)
            self._json({"scenes": ST.scenes(ctx), "total": ctx["total"]})
        elif path == "/sframe":
            try:
                fp = scene_frame(max(0.0, float(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("t", ["0"])[0])))
            except ValueError:
                return self.send_error(400)
            if not os.path.exists(fp):
                return self.send_error(404)
            self._file(fp, "image/jpeg")
        elif path == "/shortfile":
            sid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            it = next((x for x in fresh("studio")._read(os.path.join(WORK, "shorts.json"), {}).get("items", []) if x["id"] == sid), None)
            fp = os.path.join(PROJ, it["file"]) if it and it.get("file") else ""
            if not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "video/mp4")
        elif path.startswith("/reelpic/"):                       # /reelpic/<代號>/pic/<檔名>
            root = os.path.realpath(os.path.join(WORK, "reels"))
            fp = os.path.realpath(os.path.join(root, urllib.parse.unquote(path[9:])))
            if not fp.startswith(root + os.sep) or not fp.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) or not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, mimetypes.guess_type(fp)[0] or "image/jpeg", 600)
        elif path == "/reelclip":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            i = q.get("id", [""])[0]
            x = fresh("studio")._read(os.path.join(WORK, "reels", i, "plan.json"), {}).get("vids", {}).get(q.get("v", [""])[0]) if re.fullmatch(r"r[0-9a-f]+", i) else None
            if not x or not os.path.isfile(x[0]):
                return self.send_error(404)
            self._file(x[0], mimetypes.guess_type(x[0])[0] or "video/mp4")
        elif path == "/api/ai":
            self._json({"tools": AT.status(), "gallery": AG.gallery(), "jobs": AG.jobs(), "anim": HY.catalog(), "vert": AG.vertical(), "patches": AG.voice_data()["patches"],
                        "sizes": {k: x[0] for k, x in AT.SIZES.items()}, "styles": {k: x[0] for k, x in AT.IMG_STYLE.items()}, "moods": list(AT.MOODS)})
        elif path == "/api/pv":
            pp = os.path.join(WORK, "placements.json")
            self._json({"pv": pv_state(QK.assets(WORK).values(), ST0._read(pp, []))})
        elif path == "/api/ai_jobs":
            self._json({"jobs": AG.jobs(), "install": AT.running() or {}})
        elif path == "/api/fixed":
            self._json(fixed_state())
        elif path == "/fixedfile":
            i_ = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            x_ = next((x for x in FX.items(job.get("brand"), WORK) if x["id"] == i_), None)
            self._file(x_["path"], mimetypes.guess_type(x_["path"])[0] or "image/png") if x_ else self.send_error(404)
        elif path == "/api/sakuga":
            self._json({"items": SK.library(), "used": SK.used(), "fx": SK.FX})
        elif path == "/api/sakuga_job":
            self._json({k: SK.JOB[k] for k in ("id", "running", "msg", "err", "result")})
        elif path in ("/sakuga/thumb", "/sakuga/file"):
            f_ = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("f", [""])[0]
            try:
                self._file(SK.thumb(f_), "image/jpeg") if path == "/sakuga/thumb" else self._file(SK.lib_path(f_), "video/mp4")
            except (ValueError, RuntimeError):
                self.send_error(404)
        elif path == "/api/lib":                                   # 素材欄的「素材庫」：迷因、動畫片段、網路圖片
            self._json({"items": fresh("binlib").items()})
        elif path in ("/libfile", "/libthumb"):
            try:
                fp = fresh("binlib").path(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("f", [""])[0])
                fp = fresh("binlib").thumb(fp) if path == "/libthumb" else fp
            except (ValueError, OSError):
                return self.send_error(404)
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream", 3600)
        elif path == "/api/memes":
            self._json({"items": IN.library(), "dir": IN.lib_dir(), "claude": bool(fresh("claude_call").status().get("ok"))})
        elif path == "/api/sources":
            self._json({"items": PK.sources()})
        elif path.startswith("/api/src/"):
            try:
                self._json(PK.view(path[9:]))
            except ValueError as e:
                self._json({"error": str(e)})
        elif path.startswith("/src/"):                      # /src/<id>/play|strip.jpg|sc_0001.jpg
            try:
                _, _, i_, f_ = path.split("/", 3)
                d_ = PK.info(i_)
                if f_ == "play":
                    fp = os.path.join(PK.sdir(i_), d_["play"]) if d_["play"] else PK.src_path(i_)
                elif re.fullmatch(r"(strip|sc_\d+)\.jpg", f_):
                    fp = os.path.join(PK.sdir(i_), f_)
                else:
                    raise ValueError
                if not os.path.isfile(fp):
                    raise ValueError
            except ValueError:
                return self.send_error(404)
            self._file(fp, {".mov": "video/mp4", ".m4v": "video/mp4"}.get(os.path.splitext(fp)[1].lower()) or mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path == "/meme":
            try:
                fp = IN.lib_path(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("f", [""])[0])
            except ValueError:
                return self.send_error(404)
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path == "/api/voice":
            if "fresh" in self.path:
                QK.drop("voice", "profiles")
            st_ = {**(QK.cached("voice", AT.voice_state, 20, 25) or {"up": False, "installed": False, "page": AT.VOICE_PAGE, "engines": [], "engine": None, "note": ""})}
            st_["profiles"], st_["voice"] = {}, None
            if st_["up"]:
                try:
                    st_["profiles"] = QK.cached("profiles", AT.voice_profiles, 10, 15) or {}
                    st_["voice"] = AG.cur_voice(st_["profiles"])
                except Exception as e:  # noqa: BLE001
                    st_["note"] = f"讀不到聲音清單：{e}"
            self._json({**st_, "patches": AG.voice_data()["patches"]})
        elif path == "/aigen":
            i_ = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            it = next((x for x in AG.gallery() if x["id"] == i_), None)
            if not it:
                return self.send_error(404)
            fp = os.path.join(AG.adir(), it["file"])
            self._file(fp, mimetypes.guess_type(fp)[0] or "application/octet-stream")
        elif path.startswith("/voice/"):
            f_ = os.path.basename(urllib.parse.unquote(path[7:]))
            fp = os.path.join(WORK, "voice", f_)
            if not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, "audio/wav")
        elif path.startswith("/hf/"):
            f_ = os.path.basename(path)
            fp = os.path.join(BASE, "fonts", f_) if f_.endswith((".ttf", ".otf")) else os.path.join(HY.TDIR, f_)
            if not os.path.isfile(fp):
                return self.send_error(404)
            self._file(fp, {".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf", ".otf": "font/otf", ".webp": "image/webp"}.get(os.path.splitext(f_)[1], "application/octet-stream"))
        elif path == "/hfprev":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                k_ = q["kind"][0]
                b = HY.page(k_, HY.clean(k_, json.loads(q["p"][0])), max(1.0, min(20.0, float(q.get("sec", ["3"])[0]))), live=True, base="/hf/").encode("utf-8")
            except (KeyError, ValueError) as e:
                b = f"<meta charset=utf-8><body style='color:#999;font:14px sans-serif'>{e}".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif path == "/api/bili":
            self._json(fresh("bili").state(JOB))
        elif path == "/api/render_status":
            p = export_now() or render_proc["p"]
            log = open(render_proc["log"], encoding="utf-8", errors="replace").read()[-1500:] \
                if os.path.exists(render_proc["log"]) else ""
            self._json({"running": bool(p and p.poll() is None), "log": log, "ok": (bool(p) and p.poll() == 0) if not isinstance(p, onejob.Other) and p else "成品完成" in log})
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/api/presence":
            return self._json(presence(self._body()))
        if path == "/api/quit":
            return self._json(quit_soon(self._body()))
        cid = self.headers.get("X-VA-Client")
        if cid and path != "/api/spans" and (stale(cid) or EDIT["id"] and EDIT["id"] != cid and time.time() - EDIT["t"] < EDIT_TTL):      # 別台接手了：這裡的舊畫面不能再存檔
            n = int(self.headers.get("Content-Length") or 0)
            self.close_connection = True
            if n < 5_000_000:
                self.rfile.read(n)
            return self._json({"error": "這支影片正在另一台電腦編輯"}, 409)
        if path == "/api/upload":
            name = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", ["file"])[0]
            n = int(self.headers.get("Content-Length", 0))
            os.makedirs(os.path.join(NOTEDIR, "files"), exist_ok=True)
            fn = f"{int(time.time() * 1000)}_{safe_name(name)}"
            with open(os.path.join(NOTEDIR, "files", fn), "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            return self._json({"file": "files/" + fn, "name": name})
        if path == "/api/reel_pic":                              # 精華編輯器：從電腦選一張圖換上去
            i = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            n = int(self.headers.get("Content-Length") or 0)
            if not 20 < n < 40_000_000:
                self.close_connection = True
                return self._json({"error": "圖片是空的，或超過 40 MB"})
            try:
                return self._json({"name": fresh("reel_edit").add_pic(JOB, i, self.rfile.read(n))})
            except (RuntimeError, OSError, ValueError) as e:
                return self._json({"error": f"這張圖打不開：{e}"})
        if path == "/api/asset_upload":
            n = int(self.headers.get("Content-Length") or 0)
            name = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0]
            got = [0]

            def rd(k):
                b = self.rfile.read(k)
                got[0] += len(b)
                return b
            r = {"error": "檔案是空的，或超過 12 GB"} if not 20 < n < 12_000_000_000 else import_asset(name, n, rd, urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("only", [""])[0])
            if got[0] < n:                                       # 沒收完就關掉連線
                self.close_connection = True
                if n - got[0] < 50_000_000:
                    self.rfile.read(n - got[0])
            if r.get("type") == "image":
                threading.Thread(target=run_cut, daemon=True).start()
            return self._json(r)
        if path == "/api/cover_ref":                            # 封面：他附的參考圖
            name = os.path.basename(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0].replace("\\", "/"))
            n = int(self.headers.get("Content-Length") or 0)
            if not 20 < n < 60_000_000:
                self.close_connection = True
                return self._json({"error": "圖片是空的，或超過 60 MB"})
            try:
                import io
                from PIL import Image
                im = Image.open(io.BytesIO(self.rfile.read(n)))
                al = im.mode in ("RGBA", "LA", "P")
                im = im.convert("RGBA" if al else "RGB")
                im.thumbnail((3000, 3000))
                d = os.path.join(WORK, "covers", "ref")
                os.makedirs(d, exist_ok=True)
                f = f"{int(time.time() * 1000)}{'.png' if al else '.jpg'}"
                im.save(os.path.join(d, f), **({} if al else {"quality": 93}))
            except Exception:  # noqa: BLE001
                return self._json({"error": "這個檔案不是圖片"})
            return self._json({"ok": True, "file": f, "name": name})
        if path == "/api/fixed_upload":
            name = os.path.basename(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0].replace("\\", "/"))
            stem, ext = os.path.splitext(name)
            n = int(self.headers.get("Content-Length") or 0)
            if ext.lower() not in FX.IMG or not 20 < n < 60_000_000:
                self.close_connection = True
                return self._json({"error": "只能放圖片（PNG、JPG、WebP，60 MB 以內）"})
            tmp = os.path.join(WORK, f"_fixed_{AG.new_id()}{ext.lower()}")
            try:
                with open(tmp, "wb") as f:
                    f.write(self.rfile.read(n))
                n_ = FX.add(tmp, stem, "brand", job.get("brand"), WORK, movie_kind(), vertical=is_tall())
                return self._json({**fixed_state(), "added": n_})
            except (ValueError, OSError) as e:
                return self._json({"error": str(e)})
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        if path == "/api/ins_upload":
            ext = os.path.splitext(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0])[1].lower()
            n = int(self.headers.get("Content-Length", 0))
            if ext not in IN.EXT or n > 12_000_000_000 or n < 50:
                self.close_connection = True
                return self._json({"error": "只能放圖片或影片（12 GB 以內）"})
            if shutil.disk_usage(AG.adir()).free < n + 3e9:
                self.close_connection = True
                return self._json({"error": "磁碟空間不夠，放不下這支影片"})
            fn = f"up_{AG.new_id()}{ext}"
            with open(os.path.join(AG.adir(), fn), "wb") as f:
                while n > 0:
                    chunk = self.rfile.read(min(1 << 20, n))
                    if not chunk:
                        break
                    f.write(chunk)
                    n -= len(chunk)
            return self._json({"f": fn})
        body = self._body()
        if path == "/api/correct":
            pid, k0, k1, text = str(body["pid"]), int(body["k0"]), int(body["k1"]), body["text"].strip()
            p = next(x for x in AUTO if str(x["id"]) == pid)
            corr = PR.load_corr(WORK)
            man = corr.setdefault("manual", {}).setdefault(pid, {})
            prev_manual = dict(man)                 # for 復原 (Ctrl+Z)
            orig = "".join(w["t"] for w in p["words"][k0:k1 + 1])
            shown_m = PR.merged(corr)
            before = "".join(shown_m.get(pid, {}).get(str(k), p["words"][k]["t"]) for k in range(k0, k1 + 1))
            for k in range(k0, k1 + 1):
                man.pop(str(k), None)
            if text != orig:                     # empty edit or back to original = revert
                # map the new text back onto the words char by char, so every word keeps its own time
                # (line breaks / Enter still work inside the sentence)
                if text:
                    ch = PR.align(p["words"][k0:k1 + 1], text)
                    for rk, v in ch.items():
                        man[str(k0 + int(rk))] = v
                else:
                    for k in range(k0, k1 + 1):
                        man[str(k)] = "" if k > k0 else p["words"][k]["t"]
                import difflib
                for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, orig, text, autojunk=False).get_opcodes():
                    if op == "replace" and a2 - a1 <= 10:        # learn the small fix (假修→賈修), not the whole sentence
                        lo, hi = a1, a2
                        while hi - lo < 2 and hi < len(orig):
                            hi += 1
                        PR.remember(orig[lo:hi], text[b1:b1 + (hi - lo) + (b2 - b1) - (a2 - a1)])
            if not man:
                corr["manual"].pop(pid, None)
            PR.save_corr(WORK, corr)
            refresh_subtitles_soon()
            return self._json({"ok": True, "before": before, "prev_manual": prev_manual,
                               "manual": corr.get("manual", {}).get(pid, {})})
        if path == "/api/line_text":
            return self._json(line_text(body["ids"], str(body.get("text") or "").strip()))
        if path == "/api/correct_multi":         # 復原／重做一整行
            corr = PR.load_corr(WORK)
            for pid, m in body["set"].items():
                if m:
                    corr.setdefault("manual", {})[pid] = m
                else:
                    corr.setdefault("manual", {}).pop(pid, None)
            PR.save_corr(WORK, corr)
            refresh_subtitles_soon()
            return self._json({"ok": True})
        if path == "/api/correct_set":           # 復原／重做 an edit exactly
            pid = str(body["pid"])
            corr = PR.load_corr(WORK)
            if body.get("manual"):
                corr.setdefault("manual", {})[pid] = {str(k): v for k, v in body["manual"].items()}
            else:
                corr.setdefault("manual", {}).pop(pid, None)
            PR.save_corr(WORK, corr)
            refresh_subtitles_soon()
            return self._json({"ok": True, "manual": corr["manual"].get(pid, {})})
        if path == "/api/cut_all":
            threading.Thread(target=run_cut, daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/suggest_dismiss":
            dp = os.path.join(WORK, "suggest_dismissed.json")
            d = set(json.load(open(dp, encoding="utf-8"))) if os.path.exists(dp) else set()
            d.add(str(body["id"]))
            json.dump(sorted(d), open(dp, "w", encoding="utf-8"))
            return self._json({"ok": True})
        if path == "/api/asset_from":                            # 從瀏覽器拖圖片連結進來：先抓好的檔案搬進素材庫
            if not re.fullmatch(r"up_[0-9a-f]+\.\w+", str(body.get("f"))):
                return self._json({"error": "檔案不對"})
            src = os.path.join(AG.adir(), body["f"])
            with open(src, "rb") as f:
                r = import_asset((body.get("name") or "網路素材") + os.path.splitext(src)[1], os.path.getsize(src), f.read)
            os.remove(src)
            if r.get("type") == "image":
                threading.Thread(target=run_cut, daemon=True).start()
            return self._json(r)
        if path == "/api/sub_max":                               # 短影音字幕一行最多幾個字
            if body.get("n"):
                ST0._write(ST0.SETTINGS, {**ST0._read(ST0.SETTINGS, {}), "sub_max": min(10, max(7, int(body["n"])))})
            return self._json({"n": fresh("subtitles").most()})
        if path == "/api/open_url":
            if self.headers.get("X-VA") != "1":
                return self._json({"error": "請重新整理"})
            return self._json(appwin.link(body.get("url"), "http://" + str(self.headers.get("Host") or "")))
        if path == "/api/asset_lib":                             # 從素材庫拖進來：放一份到這支影片（放過的不再放）
            try:
                bl = fresh("binlib")
                fp = bl.path(body.get("f"))
                used = os.path.join(WORK, "lib_used.json")
                u, st = ST0._read(used, {}), os.stat(fp)
                k = u.get(body["f"])
                if k and k in QK.assets(WORK) and os.path.exists(QK.assets(WORK)[k]["path"]):
                    return self._json({"key": k})
                with open(fp, "rb") as f:
                    r = import_asset(os.path.basename(fp), st.st_size, f.read)
                if r.get("key"):
                    ST0._write(used, {**u, body["f"]: r["key"]})
                    if r.get("type") == "image":
                        threading.Thread(target=run_cut, daemon=True).start()
                return self._json(r)
            except (ValueError, OSError) as e:
                return self._json({"error": str(e)})
        if path == "/api/order":                                 # 時間軸拖動片段換順序，或還原成之前的
            return self._json(set_order(body))
        if path == "/api/take_audio":                           # 影片素材只取聲音：當配樂（跳過開頭沒聲音的）或存成音效
            a = (ST0._read(os.path.join(WORK, "assets.json"), {}).get(body.get("key")) or {})
            if not os.path.exists(a.get("path") or ""):
                return self._json({"error": "找不到這個素材"})
            try:
                rel, ss = fresh("media").take(a["path"], a.get("user_title") or a.get("title") or a["file"], None, music=body.get("as") != "sfx")
            except (ValueError, RuntimeError, OSError) as e:
                return self._json({"error": str(e)[:160]})
            return self._json({"sound": rel, "bgm": body.get("as") != "sfx", "lead": ss})
        if path == "/api/asset_dup":
            with AS_LOCK:
                return self._json({"key": AS.duplicate(PROJ, body["key"])["key"]})
        if path == "/api/asset_add":
            # a picture for a suggestion: pasted / dropped file (base64) or an image link dragged from the browser
            import importlib
            importlib.reload(AS)
            name = re.sub(r'[\\/:*?"<>|]+', "_", (body.get("name") or "素材").strip())[:40] or "素材"
            raw, ext = None, ".jpg"
            try:
                if body.get("data"):
                    head, b64 = body["data"].split(",", 1) if "," in body["data"] else ("", body["data"])
                    raw = base64.b64decode(b64)
                    ext = "." + (re.search(r"image/(\w+)", head).group(1) if re.search(r"image/(\w+)", head) else "jpg")
                elif body.get("url"):
                    u = body["url"]
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
                    u = q.get("imgurl", [u])[0]          # Google's /imgres?imgurl=… link → the real picture
                    if u.startswith("data:"):
                        head, b64 = u.split(",", 1)
                        raw = base64.b64decode(b64)
                        ext = "." + (re.search(r"image/(\w+)", head).group(1) if re.search(r"image/(\w+)", head) else "jpg")
                    else:
                        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=20) as r:
                            ct = r.headers.get("Content-Type", "")
                            if not ct.startswith("image/"):
                                return self._json({"error": "這個連結不是圖片。請在 Google 圖片點開大圖後，再把大圖拖進來（或按右鍵複製圖片、再貼上）"})
                            raw = r.read(25_000_000)
                            ext = "." + ct.split("/")[1].split(";")[0]
            except Exception as e:  # noqa: BLE001
                return self._json({"error": f"拿不到這張圖片：{e}。可以改用：在圖片上按右鍵「複製圖片」，再點這格按 Ctrl+V"})
            if not raw or len(raw) < 500:
                return self._json({"error": "圖片太小或是空的"})
            ext = {".jpeg": ".jpg", ".svg+xml": ".png"}.get(ext.lower(), ext.lower())
            if ext not in AS.IMG:
                ext = ".jpg"
            d = AS.asset_dir(PROJ)
            path_ = os.path.join(d, name + ext)
            k = 2
            while os.path.exists(path_):
                path_ = os.path.join(d, f"{name}_{k}{ext}")
                k += 1
            open(path_, "wb").write(raw)
            try:
                from PIL import Image
                Image.open(path_).verify()
            except Exception:  # noqa: BLE001
                os.remove(path_)
                return self._json({"error": "這不是可以用的圖片格式"})
            a = AS.add_file(PROJ, path_, name)
            pp = os.path.join(WORK, "placements.json")
            pls = json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else []
            np_ = {"key": a["key"], "pid": int(body["pid"]), "mode": "pip", "dur": float(body.get("dur") or 4.0),
                   "how": body.get("how") or "你從建議加的", "source": "manual"}
            if body.get("c") is not None and body.get("t") is not None:
                np_.update(c=int(body["c"]), t=float(body["t"]))
            pls.append(np_)
            json.dump(pls, open(pp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            threading.Thread(target=run_cut, daemon=True).start()
            return self._json({"ok": True, "file": os.path.basename(path_), "key": a["key"]})
        if path == "/api/asset_edit":
            reload_proofread()
            import importlib
            importlib.reload(AS)
            cp = os.path.join(WORK, "assets.json")
            cache = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
            a = next((v for v in cache.values() if v["key"] == body["key"]), None)
            if not a:
                return self._json({"error": "找不到這個素材，請先按「分析素材」"})
            if "keep_bg" in body:
                a["keep_bg"] = bool(body["keep_bg"])
                a.pop("cut_fail", None)
            if "vcut" in body and a.get("vcut"):                 # 影片去背：先關掉或再打開，做好的檔案留著
                a["vcut"]["on"] = bool(body["vcut"])
            for k, f in (("title", "user_title"), ("kind", "user_kind"), ("note", "user_note")):
                if k in body:
                    v = (body[k] or "").strip()
                    if v and not (k == "title" and v == a.get("title")) and not (k == "kind" and v == a.get("kind")):
                        a[f] = v
                    else:
                        a.pop(f, None)
            json.dump(cache, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            logf = os.path.join(WORK, "assets_log.txt")

            def alog(m):
                with open(logf, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + m + "\n")
            try:   # the corrected name also fixes the subtitles (sound-alike typos of it)
                PR.quick(JOB)
                refresh_subtitles_soon()
            except Exception as e:  # noqa: BLE001
                alog(f"字幕同步略過：{e!r}")
            sents = AS.sentences(PROJ)
            pp = os.path.join(WORK, "placements.json")
            pls = [x for x in (json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else []) if x["key"] != a["key"]]
            title, _k, _n, note = AS.eff(a)
            if AS.note_rules(note).get("skip"):
                pls.append({"key": a["key"], "source": "removed"})
                msg, pl = "好，這個素材不會用。", None
            else:
                pl = AS.place_one(a, sents, alog)
                if pl:
                    pl["source"] = "manual"
                    pls.append(pl)
                    s0 = next((x for x in sents if x["id"] == pl["pid"]), {})
                    msg = f"已放到 #{pl['pid']}「{s0.get('text', '')[:20]}」（{pl['how']}）"
                else:
                    msg = f"逐字稿裡找不到講到「{title}」的地方。可以在說明寫要放哪（例如：講到某某時放、開頭、結尾），或先點逐字稿那句再按「放到選取的句子」。"
            json.dump(pls, open(pp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            threading.Thread(target=run_cut, daemon=True).start()
            return self._json({"ok": True, "msg": msg, "placement": pl})
        if path == "/api/glossary":
            reload_proofread()
            PR.write_glossary(body.get("terms") or [])
            ch = PR.quick(JOB)
            refresh_subtitles()
            return self._json({"ok": True, "changes": len(ch), "examples": [f"{a}→{b}" for a, b in ch[:12]]})
        if path == "/api/en":                                    # 英文字幕：開關、自己改一行
            B = fresh("bilingual")
            if "on" in body:
                B.show(JOB, body["on"])
            if body.get("w0"):
                B.set_line(JOB, str(body["w0"]), str(body.get("en") or ""))
            return self._json({"ok": True})
        if path == "/api/subset":
            # set line-break / glue flags for several words at once (Enter / Backspace in the transcript) → exact lines
            sp = os.path.join(WORK, "subs.json")
            ov = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
            br, jn = set(ov.get("_breaks", [])), set(ov.get("_joins", []))
            prev = {}
            for wid, st in (body.get("set") or {}).items():
                prev[wid] = {"br": wid in br, "jn": wid in jn}
                (br.add if st.get("br") else br.discard)(wid)
                (jn.add if st.get("jn") else jn.discard)(wid)
            ov["_breaks"], ov["_joins"] = sorted(br), sorted(jn)
            dump_json(ov, sp)
            refresh_subtitles_soon()
            return self._json({"ok": True, "prev": prev})
        if path == "/api/subbreak":
            # Enter in the transcript: start a new subtitle line at this word / or join it back to the line before
            sp = os.path.join(WORK, "subs.json")
            ov = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
            br, jn = set(ov.get("_breaks", [])), set(ov.get("_joins", []))
            wid = body["w"]
            prev = {"br": wid in br, "jn": wid in jn}
            if body.get("op") == "set":
                (br.add if body.get("br") else br.discard)(wid)
                (jn.add if body.get("jn") else jn.discard)(wid)
            elif body.get("op") == "break":
                br.add(wid)
                jn.discard(wid)
            else:
                br.discard(wid)
                jn.add(wid)
            ov["_breaks"], ov["_joins"] = sorted(br), sorted(jn)
            dump_json(ov, sp)
            refresh_subtitles_soon()
            return self._json({"ok": True, "prev": prev})
        if path == "/api/sub":
            sp = os.path.join(WORK, "subs.json")
            ov = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
            o = ov.get(body["id"], {})
            for k in ("key", "hide", "text"):
                if k in body:
                    o[k] = body[k]
            ov[body["id"]] = o
            dump_json(ov, sp)
            return self._json({"ok": True})
        if path == "/api/review":                                 # 檢查剪接：清單、記下看過的
            try:
                RV = fresh("review")
                if body.get("keys"):
                    RV.mark(WORK, [str(k) for k in body["keys"]], bool(body.get("ok", True)))
                    if not body.get("list"):
                        return self._json({"ok": True})
                return self._json(RV.build(JOB))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300] or type(e).__name__})
        if path == "/api/teaser":                                 # 開頭預告：看、換一種、拿掉
            try:
                TZ = fresh("teaser")
                if body.get("off"):
                    TZ.off(WORK)
                elif isinstance(body.get("i"), int):
                    TZ.put(JOB, body["i"], sound_library())
                return self._json(TZ.load(WORK) or {"plans": []})
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300] or type(e).__name__})
        if path == "/api/bili_keep":
            if body.get("r"):
                fresh("bili").skip(WORK, body["r"], bool(body.get("v")))
            elif str(body.get("id")).startswith("k:"):
                fresh("bili").drop(WORK, body["id"][2:], bool(body.get("v")))
            else:
                fresh("bili").keep(job.get("brand"), body.get("id"), body.get("v"))
            return self._json({"ok": True})
        if path == "/api/out_spec":
            try:
                return self._json({**ST0.set_out_spec(body), "to": ST0.outdir(PROJ)})
            except (ValueError, OSError) as e:
                return self._json({"error": str(e)})
        if path == "/api/voicecut":
            try:
                return self._json({"k": fresh("voicecut").make(WORK, body.get("spans") or [], body.get("mute") or [], (PROXY or {})["offsets"])})
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)})              # 做不出來就用原本的播法，不要擋住剪輯
        if path == "/api/pick":                                  # 選資料夾的視窗開在主電腦上；遠端由 remote.js 接手
            return self._json({"paths": fresh("appwin").pick_dir(str(body.get("title") or "選擇資料夾"), str(body.get("at") or ""))})
        if path == "/api/claude_set":
            return self._json(fresh("claude_call").set_conf(body))
        if path in ("/api/claude_install", "/api/claude_login", "/api/claude_pick"):
            try:
                getattr(fresh("claude_call"), path.rsplit("_", 1)[1])()
                return self._json({"ok": True})
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)})
        if path == "/api/claude_run":
            if CLJ["running"]:
                return self._json({"error": "Claude 還在處理上一件事"})
            CLJ.clear()
            CLJ.update(running=True, id=int(time.time() * 1000), t0=time.time())
            threading.Thread(target=run_claude, args=(CLJ["id"], body["task"], str(body.get("say") or ""), body["at"] if isinstance(body.get("at"), (int, float)) else None), daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/quiz_save":                             # 選到一半也記得，下次接著選
            ST, qp = fresh("studio"), os.path.join(WORK, "claude", "quiz.json")
            q = ST._read(qp, None)
            if q and isinstance(body.get("ans"), dict):
                ST._write(qp, {**q, "ans": body["ans"], "done": bool(body.get("done"))})
            return self._json({"ok": True})
        if path == "/api/quiz_more":                             # 這一題再多給一些做法
            try:
                return self._json(fresh("claude_pack").more_quiz(JOB, int(body["i"]), str(body.get("say") or ""), sound_library()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300] or type(e).__name__})
        if path == "/api/anime_name":
            try:
                return self._json({"name": SK.official(str(body.get("q") or ""))})
            except (RuntimeError, OSError) as e:
                return self._json({"name": None, "error": str(e)})
        if path == "/api/render_cancel":
            p = export_now()
            PIPE["queue"][1:] = []
            if p and p.poll() is None:
                kill_tree(p)
                onejob.done(WORK)
                for r_, _, fs_ in (w_ for o_ in ST0.outdirs(PROJ) for w_ in os.walk(o_)):
                    for f_ in fs_:
                        if f_.startswith("_輸出中_"):
                            try:
                                os.remove(os.path.join(r_, f_))
                            except OSError:
                                pass
                with open(render_proc["log"], "a", encoding="utf-8") as f_:
                    f_.write("\n已取消輸出\n")
            return self._json({"ok": True})
        if path == "/api/fixed":
            try:
                if body.get("op") == "asset":
                    a_ = ST0._read(os.path.join(WORK, "assets.json"), {}).get(str(body.get("key"))) or {}
                    if a_.get("type") != "image" or not os.path.isfile(a_.get("path", "")):
                        raise ValueError("找不到這張圖片")
                    n_ = FX.add(a_["path"], a_.get("user_title") or a_.get("title") or "圖示", "brand", job.get("brand"), WORK, movie_kind(), bool(a_.get("keep_bg")), vertical=is_tall())
                    return self._json({**fixed_state(), "added": n_})
                FX.do(body, job.get("brand"), WORK, movie_kind())
                return self._json(fixed_state())
            except (ValueError, OSError, KeyError) as e:
                return self._json({"error": str(e)})
        if path == "/api/sakuga_find":
            try:
                t_, tg = str(body.get("tag") or ""), None
                if not t_ and str(body.get("q") or "").strip():
                    tg = SK.tags(str(body["q"])[:80])
                    if not tg:
                        return self._json({"items": [], "more": False, "page": 1, "tags": [], "tag": ""})
                    t_ = tg[0]["t"]
                r_ = SK.search(t_, str(body.get("fx") or ""), int(body.get("page") or 1), str(body.get("order") or "score"))
                return self._json({**r_, **({"tags": tg, "tag": t_} if tg else {})})
            except (ValueError, RuntimeError) as e:
                return self._json({"error": str(e)})
        if path == "/api/sakuga_save":
            try:
                return self._json({"job": SK.start(body)})
            except (ValueError, KeyError) as e:
                return self._json({"error": str(e)})
        if path == "/api/sakuga_stop":
            SK.JOB["stop"] = True
            return self._json({"ok": True})
        if path in ("/api/sakuga_use", "/api/sakuga_del"):
            try:
                return self._json({"key": SK.use(str(body.get("f"))), "mute": SK.notes().get(str(body.get("f")), {}).get("mute", True)} if path.endswith("use") else {"ok": SK.remove(str(body.get("f"))) is None})
            except (ValueError, OSError) as e:
                return self._json({"error": str(e)})
        if path == "/api/face_track":
            if not FACE["running"] and not face_state()["ready"]:
                FACE.update(running=True, pct=0, err="")
                threading.Thread(target=run_faces, daemon=True).start()
            return self._json(face_state())
        if path == "/api/lut_upload":
            CO = fresh("color")
            n = re.sub(r'[\\/:*?"<>|&#%\']+', "_", os.path.splitext(os.path.basename(str(body.get("name") or "LUT").replace("\\", "/")))[0]).strip(" .")[:60] or "LUT"
            os.makedirs(CO.user_dir(), exist_ok=True)
            p = os.path.join(CO.user_dir(), n + ".cube")
            tmp = p + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(str(body.get("text") or ""))
                CO.cube(tmp)
                os.replace(tmp, p)
            except (ValueError, OSError, IndexError) as e:
                if os.path.exists(tmp):
                    os.remove(tmp)
                return self._json({"error": str(e)[:120] or "這個檔案讀不懂"})
            return self._json({"ok": True, "key": "u:" + n})
        if path == "/api/post_save":
            fresh("posts").save(JOB, str(body.get("id") or "main"), str(body.get("plat")), body.get("d") or {})
            return self._json({"ok": True})
        if path == "/api/post_foot":
            fresh("posts").set_foot(str(body.get("brand") or ""), body.get("foot") or {})
            return self._json({"ok": True})
        if path == "/api/claude_allow":                         # 允許 Claude 執行它寫的程式
            a = CLJ.get("ask")
            if not a or body.get("n") != a["n"]:
                return self._json({"error": "這一題已經過了"})
            ALLOW["all"] = ALLOW["all"] or body.get("yes") == "all"
            ALLOW["yes"] = body.get("yes") in ("once", "all")
            ALLOW["ev"].set()
            return self._json({"ok": True})
        if path == "/api/talk_new":                             # 開新的一段對話
            if CLJ["running"]:
                return self._json({"error": "Claude 還在做，等它做完"})
            fresh("talk").new(WORK)
            return self._json({"ok": True})
        if path == "/api/claude_cancel":
            fresh("claude_call").stop(CLJ.get("th"))
            CLJ.update(running=False, id=0)
            return self._json({"ok": True})
        if path == "/api/claude_export":
            return self._json(fresh("claude_pack").export(JOB))
        if path == "/api/claude_parse":
            r = fresh("claude_pack").parse(JOB, str(body.get("text") or ""), body.get("task") or "full")
            return self._json({"ops": [{"op": o["op"], "id": o["id"], "label": o["label"]} for o in r["ops"]], "bad": r["bad"]})
        if path in ("/api/claude_apply", "/api/claude_restore"):
            CP = fresh("claude_pack")
            try:
                if path.endswith("restore"):
                    CP.restore(JOB, body.get("which"))
                    r = {}
                else:
                    r = CP.apply(JOB, str(body.get("text") or ""), sound_library(), task=body.get("task") or "full")
                    op = os.path.join(WORK, "claude", "out.txt")
                    if os.path.exists(op):
                        os.replace(op, os.path.join(WORK, "claude", "out_done.txt"))
                refresh_subtitles_soon()
                return self._json({"ok": True, **r})
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                return self._json({"error": str(e)})
        if path == "/api/studio_set":
            return self._json({"ok": True, "set": fresh("studio").save_settings(WORK, body)})
        if path == "/api/bgm_find":
            BK.find(WORK, clips)
            return self._json({"ok": True})
        if path == "/api/studio_run":
            if not SJOB["running"]:
                SJOB.update(running=True, what=body.get("what"), pct=0, msg="準備中…", err="")
                threading.Thread(target=run_studio, args=(body.get("what"),), daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/studio_ask":
            ST = fresh("studio")
            try:
                return self._json(ST.ask(ST.context(JOB), str(body.get("text") or ""), sound_library(), bool(body.get("rules_only"))))
            except Exception as e:  # noqa: BLE001
                return self._json({"reply": f"沒有成功：{e}", "actions": []})
        if path == "/api/short_edit":
            ST = fresh("studio")
            sp = os.path.join(WORK, "shorts.json")
            sj = ST._read(sp, {"items": []})
            for x in sj["items"]:
                if x["id"] == body.get("id"):
                    x.update({k: body[k] for k in ("title", "frame", "show_title") if k in body})
            ST._write(sp, sj)
            return self._json({"ok": True})
        if path == "/api/reel_del":                              # 只從清單拿掉，輸出好的影片留在資料夾
            ST, i = fresh("studio"), str(body.get("id") or "")
            sp = os.path.join(WORK, "shorts.json")
            sj = ST._read(sp, {"items": []})
            if re.fullmatch(r"r[0-9a-f]+", i) and i not in PIPE["queue"] and any(x["id"] == i and x.get("reel") for x in sj["items"]):
                ST._write(sp, {**sj, "items": [x for x in sj["items"] if x["id"] != i]})
                shutil.rmtree(os.path.join(WORK, "reels", i), ignore_errors=True)
            return self._json({"ok": True})
        if path == "/api/styles":                               # 剪輯風格：看、改、刪
            S = fresh("styles")
            if isinstance(body.get("put"), dict):
                S.put(body["put"])
            if body.get("drop"):
                S.drop(str(body["drop"]))
            return self._json({"styles": S.load()})
        if path == "/api/listen":                               # 重新聽某一段（Claude 用的耳朵，不改任何東西）
            E = fresh("ears")
            if body.get("cut"):                                 # 聽剪好的（成品秒數），確認有沒有剪到字
                c_ = fresh("studio").context(JOB)
                return self._json(E.cut_audio(WORK, c_["spans"], json.load(open(EDL, encoding="utf-8")).get("mute"), float(body["s"]), float(body["e"])))
            return self._json(E.listen(WORK, int(body["clip"]) - 1, float(body["s"]), float(body["e"]), str(body.get("names") or "")))
        if path == "/api/taste":                                # Claude 記得的喜好：看、改
            T, b = fresh("taste"), json.load(open(JOB, encoding="utf-8")).get("brand")
            if isinstance(body.get("all"), list):
                T.put(b, body["all"], body.get("brand"))
            return self._json({**T.get(b), "name": b})
        if path in ("/api/reel_open", "/api/reel_calc", "/api/reel_save", "/api/reel_orig"):      # 精華短影音的編輯器
            RE, i = fresh("reel_edit"), str(body.get("id") or "")
            try:
                if path == "/api/reel_open":
                    return self._json(RE.open_(JOB, i))
                if path == "/api/reel_calc":
                    return self._json(RE.calc(JOB, bool(body.get("wide")), body.get("parts"), body.get("fix"), i, body.get("mute")))
                if i in PIPE["queue"]:
                    return self._json({"error": "這支正在輸出，等它完成再存"})
                return self._json(RE.orig(JOB, i) if path == "/api/reel_orig" else RE.save(JOB, i, body))
            except (RuntimeError, ValueError, KeyError, OSError) as e:
                return self._json({"error": f"沒有成功：{e}"})
        if path == "/api/short_render":
            p = render_proc["p"]
            if not PIPE["queue"] and p and p.poll() is None:
                return self._json({"error": "正在輸出別的影片，等它完成再按一次"})
            queue_shorts(body["ids"])
            return self._json({"ok": True})
        if path == "/api/open_output":
            d = os.path.join(ST0.outdir(PROJ), "精華短片") if body.get("what") == "shorts" else ST0.outdir(PROJ)
            os.makedirs(d, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(d)
            return self._json({"ok": True})
        if path == "/api/job_opt":
            j = json.load(open(JOB, encoding="utf-8"))
            for k in ("subtitles",):
                if k in body:
                    j[k] = body[k]
                    job[k] = body[k]
            dump_json(j, JOB)
            return self._json({"ok": True})
        if path.startswith("/api/ai_") or path.startswith("/api/voice_"):
            try:
                return self._json(ai_post(path[5:], body))
            except (RuntimeError, ValueError, KeyError, OSError) as e:
                return self._json({"error": str(e) or type(e).__name__})
        if path == "/api/mark":
            m = body["mark"]
            m["id"] = m.get("id") or f"m{int(time.time() * 1000)}"
            if m.get("auto"):
                m["edited"] = True
            with MARK_LOCK:
                old = load_marks()                              # 改過的放回原來的順位，同一個位置的先後才不會變
                ms = [m if x["id"] == m["id"] else x for x in old if x["id"] == m["id"] or not (m["kind"] == "intro" and x["kind"] == "intro")]
                if not any(x["id"] == m["id"] for x in old):
                    ms.append(m)
                ms.sort(key=lambda x: (x["c"], x["t"]))
                dump_json(ms, MARKS)
            return self._json({"ok": True, "mark": m})
        if path == "/api/mark_delete":
            old = next((x for x in load_marks() if x["id"] == body["id"]), None)
            if old and (old.get("auto") or old["id"] == "endcard"):
                automarks = fresh("automarks")
                automarks.forget(WORK, old["id"])
            with MARK_LOCK:
                dump_json([x for x in load_marks() if x["id"] != body["id"]], MARKS)
            return self._json({"ok": True})
        if path == "/api/cover_gen":
            if not CGEN["running"]:
                threading.Thread(target=run_cover_gen, daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/cover_frame":
            t = float(body.get("t", 0))
            offs = (PROXY or {}).get("offsets") or EST_OFFSETS
            c = max(i for i, o in enumerate(offs) if o <= t + 1e-6)
            fr = CV().frame_at(PROJ, c, t - offs[c])
            if not fr:
                return self._json({"error": "抓不到這個畫面"})
            C = CV()
            with CLOCK:
                st = C.load_state(PROJ)
                st["frames"] = [fr] + [f for f in st.get("frames", []) if f["id"] != fr["id"]]
                C.save_state(PROJ, st)
            return self._json({"ok": True, "frame": fr})
        if path == "/api/cover_render":
            C = CV()
            spec = body["spec"]
            vid = body.get("id") or f"c{int(time.time() * 1000)}"
            if spec.get("layout") == "bili" and not spec.get("ai"):      # 介面上直接看到、改到簡體字
                spec.update({k: C.sc(spec[k]) for k in ("main", "top", "tag", "num") if spec.get(k)})
            out = os.path.join(WORK, "covers", f"{vid}.jpg")
            try:
                C.need_libs()
                C.render(PROJ, spec, out)
            except Exception as e:  # noqa: BLE001
                return self._json({"error": f"排版失敗：{e}"})
            v = {"id": vid, "spec": spec, "file": os.path.relpath(out, WORK), "time": time.time()}
            with CLOCK:
                st = C.load_state(PROJ)
                vs = st.get("variants", [])
                st["variants"] = [v if x["id"] == vid else x for x in vs] + ([] if any(x["id"] == vid for x in vs) else [v])
                C.save_state(PROJ, st)
            return self._json({"ok": True, "variant": v})
        if path == "/api/cover_delete":
            C = CV()
            with CLOCK:
                st = C.load_state(PROJ)
                st["variants"] = [x for x in st.get("variants", []) if x["id"] != body["id"]]
                C.save_state(PROJ, st)
            return self._json({"ok": True})
        if path == "/api/cover_export":
            C = CV()
            st = C.load_state(PROJ)
            v = next((x for x in st.get("variants", []) if x["id"] == body["id"]), None)
            if not v:
                return self._json({"error": "找不到這個封面"})
            p = C.export(PROJ, v["spec"], os.path.join(WORK, v["file"]), json.load(open(JOB, encoding="utf-8")))
            if body.get("open") and hasattr(os, "startfile"):
                os.startfile(os.path.dirname(p))  # noqa: S606
            return self._json({"ok": True, "path": p, "name": os.path.basename(p)})
        if path == "/api/assets_scan":
            if not ASCAN["running"]:
                threading.Thread(target=run_assets, daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/assets_folder":
            d = AS.asset_dir(PROJ)
            if hasattr(os, "startfile"):
                os.startfile(d)  # noqa: S606
            return self._json({"ok": True, "folder": d})
        if path == "/api/placement_set":          # 復原／重做: put a placement back exactly as it was (or remove it)
            pl_p = os.path.join(WORK, "placements.json")
            pls = [p for p in (json.load(open(pl_p, encoding="utf-8")) if os.path.exists(pl_p) else []) if p["key"] != body["key"]]
            if body.get("pl"):
                pls.append(body["pl"])
            dump_json(pls, pl_p)
            return self._json({"ok": True})
        if path == "/api/placement":
            pl_p = os.path.join(WORK, "placements.json")
            pls = json.load(open(pl_p, encoding="utf-8")) if os.path.exists(pl_p) else []
            key = body["key"]
            cur = next((p for p in pls if p["key"] == key), None)
            a = next((x for x in assets_state()["assets"] if x["key"] == key), {})
            if body.get("remove"):
                pls = [p for p in pls if p["key"] != key] + [{"key": key, "source": "removed"}]
            else:
                if cur is None or cur.get("source") == "removed":
                    pls = [p for p in pls if p["key"] != key]
                    cur = {"key": key, "mode": AS.MODE.get(a.get("kind"), "pip"),
                           "dur": (a.get("dur") or 4) if a.get("type") == "video" else 4, "how": "手動"}
                    pls.append(cur)
                for k in ("pid", "mode", "dur", "x", "y", "w", "c", "t", "anim_in", "anim_out", "anim_loop", "vol", "duck", "bgm", "hide_sub", "hide_sub_off"):
                    if k in body:
                        if body[k] is None:
                            cur.pop(k, None)          # 回到預設位置
                        else:
                            cur[k] = body[k]
                cur["source"] = "manual"
            dump_json(pls, pl_p)
            return self._json({"ok": True})
        if path == "/api/proofread":
            if not PROOF["running"]:
                threading.Thread(target=run_proofread, daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/brand":
            b = body.get("brand") or None
            BI.set_brand(JOB, b)
            job.update(json.load(open(JOB, encoding="utf-8")))
            job["brand_auto"] = False
            dump_json(job, JOB)
            learn_now()
            return self._json({"ok": True, "brand": b})
        if path == "/api/note":
            with NOTE_LOCK:
                notes = load_notes()
                os.makedirs(NOTEDIR, exist_ok=True)
                nid = body.get("id") or (max([x["id"] for x in notes], default=0) + 1)
                img = body.pop("image", None)
                if img and img.startswith("data:image"):
                    fn = f"note_{nid:03d}.jpg"
                    open(os.path.join(NOTEDIR, fn), "wb").write(base64.b64decode(img.split(",", 1)[1]))
                    body["image"] = fn
                else:
                    old = next((x for x in notes if x["id"] == nid), {})
                    body["image"] = old.get("image")
                body["id"] = nid
                body["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
                notes = [x for x in notes if x["id"] != nid] + [body]
                notes.sort(key=lambda x: (x.get("c", 0), x.get("t", 0)))
                save_notes(notes)
            learn_now()
            return self._json(body)
        if path == "/api/note_delete":
            with NOTE_LOCK:
                save_notes([x for x in load_notes() if x["id"] != body["id"]])
            return self._json({"ok": True})
        if path == "/api/spans":
            self._json({"spans": spans_for(body["state"], body.get("insert_after", {}), body.get("extra"), body.get("cuts"))})
        elif path == "/api/save" and body.get("rev") and body["rev"] != REV():
            return self._json({"error": "剪接剛才更新過，這個畫面是舊的", "stale": True}, 409)
        elif path == "/api/save":
            old = json.load(open(EDL, encoding="utf-8")) if os.path.exists(EDL) else {}
            if os.path.exists(EDL):
                shutil.copy(EDL, EDL + f".bak{int(time.time())}")
                for f_ in sorted(x for x in os.listdir(WORK) if x.startswith("edl_final.json.bak"))[:-20]:      # 只留最近 20 份備份
                    os.remove(os.path.join(WORK, f_))
            new = {"_saved_by": "transcript editor", "_saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "state": body["state"], "insert_after": body.get("insert_after", {}),
                   "extra": body.get("extra", old.get("extra", [])), "cuts": body.get("cuts", old.get("cuts", [])),
                   "splits": body.get("splits", old.get("splits", [])), "_notes": old.get("_notes", {}),
                   "nocut": NOCUT(), **SEQ()}
            keep_base(old)
            dump_json(new, EDL)
            if not NOCUT():
                learn_now(body["state"], body.get("insert_after", {}), body.get("cuts"), body.get("extra"))
            refresh_subtitles_soon()
            if job.get("brand"):
                try:
                    BI.enroll(JOB, job["brand"])
                except Exception as ex:  # noqa: BLE001
                    print("品牌學習略過：", ex, flush=True)
            if body.get("render"):
                p = export_now()
                if p or PIPE["queue"]:
                    return self._json({"ok": True, "render": "already running"})
                log = open(render_proc["log"], "w", encoding="utf-8")
                script = "finish.py" if str(body.get("render")).startswith("finish") else "roughcut.py"
                if script == "finish.py":
                    distill_soon()
                more = {"finish_bili": ["--bili"], "finish_both": ["--both"]}.get(body.get("render"), [])
                render_proc["p"] = run_export([sys.executable, os.path.join(BASE, script), JOB, *more], log)
            self._json({"ok": True, "outputs": output_state()})
        else:
            self.send_error(404)

    def _file(self, fp, ctype, keep=0):
        size = os.path.getsize(fp)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng and rng.startswith("bytes="):
            a, b = rng[6:].split("-")[:2]
            start = int(a) if a else 0
            end = int(b) if b else size - 1
            end = min(end, size - 1, start + 8 * 1024 * 1024 - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        if keep:
            self.send_header("Cache-Control", f"private, max-age={keep}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        with open(fp, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass


SEEN = set()                                                     # 這次開著的時候編輯過的畫面
EDIT, EDIT_TTL, EDIT_LOCK = {"id": None, "tab": None, "who": "", "t": 0.0, "last": None}, 20, threading.Lock()


def take_over(port):
    """同一支影片之前留下的舊剪輯器程式（例如工作台重開過）：請它關掉，不要占資源"""
    p = os.path.join(WORK, "editor.json")
    old = ST0._read(p, {})
    if old.get("port") and old["port"] != port:
        try:
            import urllib.request
            op, u = urllib.request.build_opener(urllib.request.ProxyHandler({})), f"http://127.0.0.1:{old['port']}"
            if json.load(op.open(u + "/api/ping", timeout=3)).get("project") == os.path.basename(PROJ):
                op.open(urllib.request.Request(u + "/api/quit", data=json.dumps({"pid": old.get("pid")}).encode()), timeout=3)
        except Exception:  # noqa: BLE001
            pass
    ST0._write(p, {"port": port, "pid": os.getpid()})


def quit_soon(b):
    """只有同一支影片的新剪輯器會叫（要帶對的 pid）。正在忙就不關"""
    busy = ASCAN["running"] or CUT["running"] or CGEN["running"] or QK.WANT or any(j.get("state") in ("run", "wait") for j in AG.jobs())
    if b.get("pid") != os.getpid() or busy:
        return {"ok": False}
    threading.Timer(.5, lambda: os._exit(0)).start()
    return {"ok": True}


def stale(i):
    return i in SEEN and EDIT["last"] not in (None, i)


def presence(b):
    """同一支影片一次只讓一個畫面編輯。take：接手；leave：離開"""
    with EDIT_LOCK:
        i, now = str(b.get("id") or ""), time.time()
        if b.get("leave"):
            if EDIT["id"] == i:
                EDIT.update(id=None, t=0)
            return {"ok": True}
        free = not EDIT["id"] or now - EDIT["t"] > EDIT_TTL
        if b.get("peek"):
            return {"mine": free}
        if free or EDIT["id"] == i or b.get("take") or (b.get("reload") and b.get("tab") and b["tab"] == EDIT["tab"]):
            if stale(i):                                         # 你離開的時候別的畫面改過：先重新載入，才不會用舊的蓋掉新的
                SEEN.discard(i)
                return {"mine": True, "stale": True}
            EDIT.update(id=i, tab=b.get("tab"), who=str(b.get("who") or "")[:40], t=now, last=i)
            SEEN.add(i)
            return {"mine": True}
        return {"mine": False, "who": EDIT["who"]}


def ai_post(op, b):
    """本機 AI 工具（圖片、影片、配樂、動畫、配音）"""
    if op == "ai_install":
        AT.start_install(b["what"])
    elif op == "ai_install_cancel":
        AT.cancel_install()
    elif op == "ai_dir":
        AT.set_root(b["dir"])
    elif op == "ai_make":
        return {"ok": True, "id": AG.push(b["kind"], b.get("p") or {})}
    elif op == "ai_cancel":
        AG.cancel(b["id"])
    elif op == "ai_dismiss":
        AG.dismiss()
    elif op == "ai_use":
        return {"ok": True, "key": AG.use(b["id"], b, b.get("title", ""))}
    elif op == "ai_del":
        AG.delete(b["id"])
    elif op == "ai_src_del":
        PK.delete(b["id"])
    elif op == "ai_memes_open":
        os.makedirs(IN.lib_dir(), exist_ok=True)
        if os.name == "nt":
            os.startfile(IN.lib_dir())
    elif op == "voice_start":
        AT.voice_start()
    elif op == "voice_pick":
        if b.get("voice") is not None:
            AG.set_voice(b["voice"])
        if b.get("engine"):
            AT._write(AT.CONF, {**AT._read(AT.CONF, {}), "voice_engine": b["engine"]})
    elif op == "voice_samples":
        return {"ok": True, "items": AG.samples((int(b["c"]), float(b["t"])) if b.get("c") is not None else None)}
    elif op == "voice_set":
        AG.voice_set(b["patches"])
    else:
        raise ValueError("沒有這個功能")
    return {"ok": True}


def free_port(p=8765):
    while True:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
        p += 1


def prepare():
    global PROXY
    try:
        meta = build_proxy()
        PROG.update(msg="完成", done=len(clips))
        if not job.get("brand") and not job.get("brand_guess"):
            try:
                PROG.update(msg="判斷品牌…")
                g = BI.detect(JOB)
                job["brand_guess"] = {k: g[k] for k in ("brand", "confidence", "sure")}
                if g["sure"]:
                    job["brand"], job["brand_auto"] = g["brand"], True
                dump_json(job, JOB)
            except Exception as ex:  # noqa: BLE001
                print("品牌判斷略過：", ex, flush=True)
        phrases, ins = current_state()
        R.tighten(R.build_spans(phrases, clips, WORK, ins), WORK)
        PROXY = meta
        print("剪輯器影片準備完成。", flush=True)
    except Exception as e:  # noqa: BLE001
        PROG.update(error=str(e), msg="準備失敗")
        print("準備失敗：", e, flush=True)


if __name__ == "__main__":
    R.set_title(f"VideoAI 剪輯器 - {job.get('title', '')}（剪輯時請勿關閉）")
    port = free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://localhost:{port}/"
    threading.Thread(target=prepare, daemon=True).start()
    threading.Thread(target=scan_sfx, daemon=True).start()
    threading.Thread(target=lambda: (take_over(port), QK.cached("vlm", AS.vlm_ok, 30), QK.cached("ollama", PR.ollama_ok, 30), AT.status()), daemon=True).start()   # 先查好，打開時不用等
    print(f"剪輯器網址：{url}\n剪輯時請保持這個視窗開著，剪完再關掉。\n修改會自動儲存。\n", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: appwin.open_(url)).start()
    srv.serve_forever()
