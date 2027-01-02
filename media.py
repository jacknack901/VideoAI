# -*- coding: utf-8 -*-
"""聲音和影像的小工具，給 Claude 和介面共用：從影片取出聲音、跳過開頭沒聲音的地方、聽出拍子和段落、
在指定的成品秒數放東西、用 FFmpeg 自己做處理。
以前 Claude 只能選內建曲風，剪輯師給一支 MP4 說「只要它的音樂」，它只能回做不到。"""
import json
import os
import re
import shlex
import shutil
import subprocess

import studio as ST

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MUSIC = os.path.join("BGM", "我的音樂")                          # 跟 editor_server.MY_BGM、MY_SFX 一樣
SOUND = "我的音效"
AUD = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


def _ff(args, limit=300):
    r = subprocess.run([ST.FF, "-hide_banner", "-nostdin", "-v", "error", "-y", *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=limit, creationflags=NOWIN)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-300:] or "FFmpeg 沒有做成")


def has_sound(p):
    r = subprocess.run([ST.FF, "-hide_banner", "-nostdin", "-i", p], capture_output=True, stdin=subprocess.DEVNULL, timeout=60, creationflags=NOWIN)
    return b"Audio:" in r.stderr


def lead(p):
    """開頭幾秒沒有聲音 → 第一個真的有聲音的秒數"""
    import numpy as np
    r = subprocess.run([ST.FF, "-hide_banner", "-nostdin", "-v", "error", "-t", "180", "-i", p, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=180, creationflags=NOWIN)
    y = np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768
    n = len(y) // 160
    if n < 10:
        return 0.0
    db = 10 * np.log10((y[:n * 160].reshape(n, 160) ** 2).mean(1) + 1e-10)
    on = db > max(-55.0, float(np.percentile(db, 90)) - 32)
    for i in np.flatnonzero(on):
        if on[i:i + 10].mean() >= .7:                            # 連著 0.2 秒都有聲音，不是一聲雜訊
            return round(max(0.0, i * .02 - .02), 2)
    return 0.0


def _safe(n):
    return re.sub(r'[\\/:*?"<>|\s]+', " ", n).strip(" .")[:60] or "聲音"


def _free(d, stem, ext):
    p, k = os.path.join(d, stem + ext), 2
    while os.path.exists(p):
        p, k = os.path.join(d, f"{stem}_{k}{ext}"), k + 1
    return p


def take(src, name, ss=None, e=None, at=0.0, total=None, music=True):
    """只取聲音，存進素材庫 → (sound_path 用的路徑, 從原檔第幾秒開始)。ss 是 None 就跳過開頭沒聲音的地方。
    at：成品第幾秒才進來，前面補安靜的，預覽和輸出就不用另外算。total：成品多長，歌不夠長會接著重播。原檔不會動"""
    if not has_sound(src):
        raise ValueError("這支影片沒有聲音")
    ss = lead(src) if ss is None else max(0.0, ss)
    d = os.path.join(ST.library_root(), MUSIC if music else SOUND)
    os.makedirs(d, exist_ok=True)
    stem = _safe(name) + (f" 從{ss:g}秒" if ss >= .05 else "") + (f" 第{at:g}秒進" if at >= .05 else "")
    out = _free(d, stem, ".m4a")
    tmp = out[:-4] + "._tmp.wav"
    try:
        _ff([*(["-ss", f"{ss:.3f}"] if ss else []), "-i", src, *(["-t", f"{max(.05, e - ss):.3f}"] if e else []), "-vn", "-ac", "2", "-ar", "48000", "-af", "afade=t=in:d=0.01", tmp])
        if os.path.getsize(tmp) < 2000:
            raise ValueError("那一段沒有聲音")
        enc = ["-c:a", "aac", "-b:a", "256k"]
        if at >= .05:
            _ff(["-stream_loop", "-1", "-i", tmp, "-af", f"adelay={int(at * 1000)}:all=1", "-t", f"{max(total or 0, at + 5) + 3:.3f}", *enc, out], 600)
        else:
            _ff(["-i", tmp, *enc, out], 600)
    except Exception:
        if os.path.exists(out):
            os.remove(out)
        raise
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    for f in os.listdir(d):                                      # 同一段取過了就用原本那個，清單不會越來越長
        q = os.path.join(d, f)
        if q != out and f.startswith(stem) and f.endswith(".m4a") and os.path.getsize(q) == os.path.getsize(out):
            with open(q, "rb") as a, open(out, "rb") as b:
                same = a.read() == b.read()
            if same:
                os.remove(out)
                out = q
                break
    return os.path.relpath(out, ST.library_root()).replace("/", "\\"), ss


# ------------------------------------------------------------------ 聽音樂：拍子、段落
def hear(work, p):
    """→ dj.study 的結果加上 lead，記在 work\\claude\\songs.json"""
    f = os.path.join(work, "claude", "songs.json")
    k, M = f"{os.path.basename(p)}|{os.path.getsize(p)}", ST._read(f, {})
    if k not in M:
        import dj
        x = {"lead": lead(p)}
        try:
            x.update(dj.study(p))
        except Exception as e:  # noqa: BLE001                   太短、不是音樂
            x["why"] = str(e)[:60]
        M[k] = x
        os.makedirs(os.path.dirname(f), exist_ok=True)
        ST._write(f, M)
    return M[k]


def tell(x, total=None):
    """聽到的 → 給 Claude 看的字。秒數都是這個檔案自己的"""
    s = f"第一個聲音在 {x['lead']:.2f} 秒"
    if not x.get("beats"):
        return s + "，聽不出拍子"
    B, en, dn = x["beats"], x["en"], x["down"]
    bar = [(B[i], sum(en[i:i + 4]) / len(en[i:i + 4])) for i in range(dn, len(B), 4)]
    on = [b for b in bar if b[0] >= x["lead"] - .1]
    s += f"，長 {x['d']:.0f} 秒，BPM {x['bpm']:.1f}（{'拍子很穩' if x['sure'] >= .7 else '拍子抓得不太準，切點以聽到的為準'}），一拍 {60 / x['bpm']:.3f} 秒"
    s += "。每小節第一拍：" + " ".join(f"{t:.2f}" for t, _ in on[:48]) + (" …照一拍的秒數往後推" if len(on) > 48 else "")
    J = []
    for i in range(3, len(on) - 3):
        a, b = sum(v for _, v in on[max(0, i - 4):i]) / len(on[max(0, i - 4):i]), sum(v for _, v in on[i:i + 4]) / len(on[i:i + 4])
        J.append((b - a, on[i][0]))
    up = []
    for g, t in sorted(J, reverse=True):
        if g > 2 and all(abs(t - u) > 8 for _, u in up) and len(up) < 5:
            up.append((g, t))
    if up:
        s += "。突然變大聲、適合放高潮的地方：" + "、".join(f"{t:.2f} 秒（+{g:.0f}dB）" for g, t in sorted(up, key=lambda q: q[1]))
    return s


# ------------------------------------------------------------------ 成品第幾秒 → 原片的位置
def spot(job_path, t):
    """→ (c, 原片秒數)。跟時間軸上的秒數一樣（插入的片段算在裡面）"""
    import cover_pics as Q
    P, add = Q.plan(os.path.dirname(os.path.abspath(job_path))), 0.0
    for o, _, d, _, _, end in P["ins"]:
        if end or t < o + add:
            break
        add += min(d, t - o - add)                               # 落在插入的片段裡：放在它接著的地方
    return ST.src_time(P["spans"], min(max(0.0, t - add), max(0.0, P["body"] - .05)))


def length(job_path):
    import cover_pics as Q
    return Q.plan(os.path.dirname(os.path.abspath(job_path)))["total"]


# ------------------------------------------------------------------ 名稱 → 檔案
def songs(work, sounds):
    """配樂清單，編號記在 claude\\bgm_order.json，新的只加在後面"""
    f = os.path.join(work, "claude", "bgm_order.json")
    old = ST._read(f, [])
    have = [s["p"] for s in sounds or [] if s.get("kind") == "BGM"]
    L = old + sorted(set(have) - set(old))
    if L != old:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        ST._write(f, L)
    return L, set(have)


def find(work, ref):
    """素材7、#代號、原片2、曲12、音3、或名稱 → (檔案, 名稱, sound_path 用的路徑或 None)"""
    ref, root = ref.strip().strip("{}「」").strip(), ST.library_root()
    al = ST._read(os.path.join(work, "assets.json"), {})
    order = ST._read(os.path.join(work, "claude", "assets_order.json"), list(al))
    m = re.fullmatch(r"(素材|原片|曲|音)\s*(\d+)", ref)
    kind, n = (m[1], int(m[2]) - 1) if m else ("", -1)
    if ref.startswith("#") and ref[1:] in al or kind == "素材" and 0 <= n < len(order) and order[n] in al:
        a = al[ref[1:] if ref[0] == "#" else order[n]]
        return a["path"], a.get("user_title") or a.get("title") or a["file"], None
    if kind == "原片":
        C = ST._read(os.path.join(work, "clips.json"), [])
        return (C[n]["path"], f"原片{n + 1}", None) if 0 <= n < len(C) else None
    if kind:
        L = ST._read(os.path.join(work, "claude", "bgm_order.json" if kind == "曲" else "sfx_order.json"), [])
        if 0 <= n < len(L) and os.path.exists(ST.sound_path(root, L[n])):
            return ST.sound_path(root, L[n]), os.path.splitext(os.path.basename(L[n].replace("\\", "/")))[0], L[n]
        return None
    q = os.path.splitext(ref)[0].lower()
    if not q:
        return None
    for same in (True, False):                                   # 先找名稱一樣的，再找有包含的
        ok = lambda s: os.path.splitext(s)[0].lower() == q if same else len(q) > 1 and q in s.lower()  # noqa: E731,B023
        for a in reversed(list(al.values())):
            if any(ok(str(a.get(k) or "")) for k in ("user_title", "title", "file")):
                return a["path"], a.get("user_title") or a.get("title") or a["file"], None
        for d, _, fs in os.walk(root):
            for f in fs:
                if os.path.splitext(f)[1].lower() in AUD and ok(f):
                    p = os.path.join(d, f)
                    return p, os.path.splitext(f)[0], os.path.relpath(p, root).replace("/", "\\")
    return None


def put_music(job_path, ref, ss=None, at=0.0):
    """換成這首配樂 → 給使用者看的說明。影片會先取出聲音，原本的素材還在"""
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    x = find(work, ref)
    if not x:
        raise ValueError(f"找不到「{ref}」")
    path, name, rel = x
    n = lead(path) if ss is None else ss
    if not rel or n >= .05 or at >= .05:
        rel, n = take(path, name, n, None, at, length(job_path) if at >= .05 else None)
    ST.save_settings(work, {"bgm": rel, "bgm_segs": []})
    return f"「{name}」從 {n:g} 秒開始，成品 {at:g} 秒進來"


# ------------------------------------------------------------------ Claude 自己用 FFmpeg
OPT = {"-i", "-ss", "-t", "-to", "-vf", "-af", "-filter_complex", "-map", "-r", "-loop", "-stream_loop", "-itsoffset", "-frames:v"}
FLAG = {"-an", "-vn", "-shortest"}
BAD = re.compile(r"(?i)(?<![\w])(a?movie|subtitles|ass|a?sendcmd|a?zmq|ladspa|lv2|frei0r\w*|libvmaf\w*|dnn_\w+|sr|derain|whisper|signature|a?metadata|psnr|ssim|ssim360|xpsnr|identity|msad|vidstab\w*|haldclutsrc|ocv|ocr|coreimage\w*|\w*opencl\w*|\w*vulkan\w*|lut3d|lut1d|asr|arnndn|sofalizer|afir\w*|cropdetect)\s*[=@]"
                 r"|(?:file\w*|textfile|fontfile|stats_file|log_path|model\w*|plugin|uri|url|shaderc?\w*)\s*=|://|[A-Za-z]:\\|\.\.|%[A-Za-z]+%")
OUT = {".mp4": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"],
       ".webm": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-crf", "22", "-b:v", "0", "-deadline", "realtime", "-cpu-used", "5", "-auto-alt-ref", "0", "-c:a", "libopus"],
       ".png": ["-frames:v", "1"], ".jpg": ["-frames:v", "1", "-q:v", "2"], ".m4a": ["-vn", "-c:a", "aac", "-b:a", "256k"], ".wav": ["-vn", "-c:a", "pcm_s16le"]}


def args(work, text):
    """檢查 Claude 寫的參數：只能讀指定的素材，不能碰別的檔案、網路 → 參數"""
    lx = shlex.shlex(" ".join(x.strip().rstrip("\\") for x in text.splitlines() if x.strip()), posix=True)
    lx.whitespace_split, lx.escape, lx.commenters = True, "", ""     # 濾鏡裡的反斜線要原樣留著
    L, out, n, i = list(lx), [], 0, 0
    if L and re.fullmatch(r"(?i)ffmpeg(\.exe)?", L[0]):
        L = L[1:]
    while i < len(L):
        k = L[i]
        if k == "-y" or k in FLAG:
            out += [k] if k != "-y" else []
            i += 1
            continue
        if k not in OPT:
            raise ValueError(f"不能用 {k[:30]}，輸出檔名寫在區塊第一行就好")
        if i + 1 >= len(L):
            raise ValueError(f"{k} 後面少了東西")
        v = L[i + 1]
        if k == "-i":
            x = find(work, v) if re.fullmatch(r"\{[^{}]+\}", v) else None
            if not x or not os.path.exists(x[0]):
                raise ValueError(f"-i 只能用 {{素材7}}、{{原片1}}、{{曲3}} 這種，找不到 {v[:30]}")
            v, n = x[0], n + 1
        elif BAD.search(v):
            raise ValueError(f"{k} 裡面用了不能用的濾鏡")
        out += [k, v]
        i += 2
    if not n or n > 8:
        raise ValueError("要有 1～8 個 -i")
    return out


def adopt(work, out, stem):
    """做好的圖或影片放進素材，排進 Claude 看得到的清單 → 素材代號"""
    import assets as AS
    a = AS.add_file(os.path.dirname(work), out, stem, "broll")
    c = ST._read(os.path.join(work, "assets.json"), {})
    c[a["key"]].update(ext=True, made=True, **({"alpha": True} if out.lower().endswith(".webm") else {}))
    ST._write(os.path.join(work, "assets.json"), c)
    f = os.path.join(work, "claude", "assets_order.json")
    o = ST._read(f, [])
    ST._write(f, o + [a["key"]] * (a["key"] not in o))
    return a["key"]


def take_in(job_path, file, name):
    """Claude 在書桌上做好的檔案（圖、影片、聲音）→ 放進素材或自己的音樂。回傳怎麼用"""
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    f = os.path.join(work, "claude", "desk", os.path.basename(file))
    stem, ext = _safe(name or os.path.splitext(os.path.basename(file))[0]), os.path.splitext(f)[1].lower()
    stem = os.path.splitext(stem)[0] if stem.lower().endswith(ext) else stem
    if not os.path.isfile(f) or os.path.getsize(f) < 200:
        return "書桌上沒有這個檔案，或是空的"
    if ext not in OUT:
        return "只收 " + "、".join(OUT)
    d = os.path.join(ST.library_root(), MUSIC) if ext in AUD else os.path.join(work, "ai")
    os.makedirs(d, exist_ok=True)
    out = _free(d, ("" if ext in AUD else "ff_") + stem, ext)
    shutil.copyfile(f, out)
    if ext in AUD:
        return f"放進「我的音樂」了，用 B 指令就能當配樂：{os.path.splitext(os.path.basename(out))[0]}"
    return f"放進素材了，代號 #{adopt(work, out, stem)}（名稱 {stem}），P 或 I 指令可以直接用這個代號"


def craft(job_path, text, say=lambda m: None):
    """做完回答裡的 ```ffmpeg 名稱.mp4 區塊，結果放進素材；後面的指令用 {名稱} 就是它 → (換好的回答, [做好的], [沒做成的])"""
    made, bad, names = [], [], {}
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    blocks = re.findall(r"```ffmpeg[ \t]*([^\n]*)\n(.*?)```", text, re.S)
    text = re.sub(r"```ffmpeg.*?```", "", text, flags=re.S)
    for name, body in blocks[:6]:
        stem, ext = os.path.splitext(_safe(name))
        ext = ext.lower()
        try:
            if ext not in OUT:
                raise ValueError("檔名要是 mp4、webm、png、jpg、m4a、wav")
            say(f"製作「{stem}」…")
            for k, v in names.items():                           # 前面剛做好的可以接著用
                body = body.replace("{" + k + "}", "{" + v + "}")
            A = args(work, body)
            d = os.path.join(work, "ai")
            if ext in AUD:
                d = os.path.join(ST.library_root(), MUSIC)
            os.makedirs(d, exist_ok=True)
            out = _free(d, ("" if ext in AUD else "ff_") + stem, ext)
            try:
                _ff([*A, "-t", "600", *OUT[ext], out], 600)
                if os.path.getsize(out) < 200:
                    raise ValueError("做出來是空的")
            except Exception:
                if os.path.exists(out):
                    os.remove(out)
                raise
            if ext in AUD:
                names[stem] = os.path.splitext(os.path.basename(out))[0]
            else:
                names[stem] = "#" + adopt(work, out, stem)
            made.append(stem)
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            bad.append({"line": f"製作「{stem}」", "why": str(e)[:200]})
    for k, v in names.items():
        text = text.replace("{" + k + "}", v)
    return text, made, bad


# ------------------------------------------------------------------ 給 Claude 的說明
WANT = re.compile(r"(?i)音樂|配樂|bgm|歌|節奏|拍|聲音|音效|卡點|副歌|op\b|mp[34]|影片檔|重拍")
RULE = """

# 聲音、時間和自己處理檔案
B|素材7|起|6.5　背景音樂換成素材 7 的聲音（影片也可以，軟體會只取聲音，畫面不會出現）。第二欄是從那首歌的第幾秒開始：寫「起」會跳過開頭沒聲音的地方，也可以寫秒數（例如直接從副歌）。第三欄是成品第幾秒進來，從頭就寫 0。來源也可以寫 曲12（下面的配樂清單）或檔名。B|無 是拿掉
T|素材7|名稱|起|12.5|音效　只取聲音存進素材庫，不放進影片。後面是從第幾秒、到第幾秒（空的就是到最後）、音效或配樂
指定秒數放東西：C A P H Z I 都可以不寫行號，改寫 @成品秒數，沒有人講話的地方也能放。例如 Z@5.35||咻　H@6.5||名字|3　P@12||素材編號|全|2。秒數是鏡頭改好之後的成品時間（同時有 ```shots 的話，以新的鏡頭清單算）。每一刀各放一聲就寫很多行
音效除了情緒，也可以寫 音23（下面的音效清單）
自己處理檔案：倒轉、變速、裁切、疊畫面、分割畫面、閃白、晃動、混音、把兩段接起來這些，用 FFmpeg 自己做。第一行是做好的檔名，內容是參數，做好會變成素材，同一次回答後面就能用 {檔名}：
```ffmpeg 倒轉揭曉.mp4
-ss 3.2 -t 1.5 -i {素材7} -vf "reverse,setpts=0.5*PTS" -an
```
　放進影片：I@6.5||{倒轉揭曉}|0.8。-i 只能用 {素材7}、{原片1}、{曲3}、{音5} 或前面做好的 {檔名}，能用的參數有 -ss -t -to -vf -af -filter_complex -map -r -loop -an -vn。檔名用 mp4、webm（透明）、png、m4a、wav。
這些都是你自己能做的，不要叫他去轉檔、去剪音檔、去自己拉到軌道上。之前的對話說做不到的，現在可以做了，直接補做。
切點要對拍：下面有每首歌聽出來的拍子。成品的拍點＝進來的秒數＋（歌裡的拍點－歌的開始秒數），鏡頭長度照這個算，最重的一下放在最重要的畫面。"""


def text(job_path, say, hist, sounds):
    """放進提示：規則；有提到音樂才附上清單和聽到的拍子"""
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    import claude_pack as CP
    near = say + " ".join(h["say"] for h in (hist or [])[-2:])
    al = ST._read(os.path.join(work, "assets.json"), {})
    order = ST._read(os.path.join(work, "claude", "assets_order.json"), [])
    V = [(i + 1, al[k]) for i, k in enumerate(order) if k in al and al[k].get("type") == "video" and not al[k].get("alpha") and (al[k].get("dur") or 0) >= 15]
    if not WANT.search(near) and not any((a.get("title") or "?").lower() in near.lower() for _, a in V):
        return RULE
    out, root = RULE, ST.library_root()
    L, have = songs(work, sounds)
    T = [(i + 1, os.path.splitext(os.path.basename(p.replace("\\", "/")))[0][:28]) for i, p in enumerate(L) if p in have]
    if T:
        out += "\n\n配樂清單（曲）：" + "；".join(f"{i} {n}" for i, n in T[-160:])
    out += "\n\n音效清單（音）：" + CP.snd_text(CP.snd_list(work, sounds or []))
    V.sort(key=lambda x: (x[1].get("title") or "?").lower() not in near.lower())
    for i, a in V[:3]:
        try:
            if has_sound(a["path"]):
                out += f"\n\n素材{i}「{a.get('user_title') or a.get('title')}」的聲音，軟體聽過了：{tell(hear(work, a['path']))}"
        except (OSError, subprocess.SubprocessError) as e:
            print("聽素材略過：", repr(e)[:120], flush=True)
    b = ST.settings(work).get("bgm")
    p = ST.sound_path(root, b) if b else ""
    if p and os.path.exists(p):
        out += f"\n\n現在的背景音樂「{os.path.basename(p)}」，秒數就是成品的秒數：{tell(hear(work, p))}"
    elif not ST.settings(work).get("bgm_segs"):
        out += "\n\n現在沒有背景音樂。"
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps({"lead": lead(sys.argv[1])}), tell(hear(os.getcwd(), sys.argv[1])))
