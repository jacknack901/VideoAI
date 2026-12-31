"""VideoAI 自動封面：挑表情最好的畫面 → 人物去背加白邊 → 商品圖 → 大標題（黃綠漸層黑邊）。
全部在本機跑：OpenCV 找臉、rembg 去背、本機 AI（Ollama）想標題和挑畫面；沒有 AI 也能用。

python cover.py <job.json>            自動產生幾個版本到 work/covers/
"""
import functools
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import assets as AS  # noqa: E402
import cover_pro as CP  # noqa: E402

FF = shutil.which("ffmpeg") or "ffmpeg"
FP = shutil.which("ffprobe") or "ffprobe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FONT_CANDIDATES = [os.path.join(BASE, "fonts", "NotoSansTC-Black.otf"),
                   r"C:\Windows\Fonts\msjhbd.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"]
STYLES = {"yg": "黃綠漸層", "yellow": "亮黃", "white": "白字", "red": "紅白"}
TPLS = {**CP.NAMES, "burst": "爆炸大臉", "drama": "暗色故事", "price": "天價數字", "rank": "排行榜", "versus": "二選一對決", "circle": "紅圈箭頭", "variety": "綜藝色塊", "classic": "原本的版型"}
SIZES = {"long": (1920, 1080), "short": (1080, 1920), "bili": (1920, 1080)}      # bili 是 B 站：16:9 之外另外有一張 4:3（pair43）
EXPORT = {"long": (1280, 720), "short": (1080, 1920)}

TITLE_PROMPT = """你是台灣 YouTube 頻道的封面標題專家。依照影片逐字稿，寫 4 組「封面標題」。
風格參考（學語氣跟長度，不要照抄內容）：
- 標籤「模人開箱」／上標「Logitech G RS50賽車模擬方向盤!!」／主標「偷買賽車老闆娘氣炸！」
- 標籤「老喬跟你拼了」／上標「LEGO 21375 傳奇哥吉拉!!」／主標「到底還會不會組樂高?!」
- 上標「騙Joeman要拍片」／主標「結果全公司翹班！」
- 上標「四年花了多少錢」／主標「電動車心得結果是」／標籤「電池衰退了?」
- 上標「讓員工體驗」／主標「20萬的商務艙」
規則：主標 5～9 個字，中間用一個半形空格分成前後兩段（封面會排成兩行，不要切開詞語），要有衝突、好奇或情緒（驚訝、誇張、反差），句尾可用！或?!；
上標寫主題或商品名（最多 16 字）；標籤 2～6 字，可留空。用台灣繁體中文，不要 emoji。
影片標題：{title}
逐字稿（節錄）：
{text}
只輸出 JSON：[{{"tag": "", "top": "", "main": ""}}, ...]"""

PICK_PROMPT = """這張圖拼了同一支 YouTube 影片的 {n} 個截圖，左上角是編號 1～{n}。
請選出最適合當影片封面的 3 張：人物表情最誇張生動（驚訝、大笑、張嘴）、眼睛睜開、臉清楚不模糊、沒有被手或東西擋住。
只輸出 JSON：{{"best": [編號, 編號, 編號]}}"""


# ---------------------------------------------------------------- helpers
LOC = threading.local()                                       # LOC.sc：現在畫的是 B 站封面，要用簡體字型


def pair43(p):
    """B 站封面的 4:3 那張"""
    return re.sub(r"\.jpg$", "_43.jpg", p)


def sc(t):
    """台灣繁體 → 簡體，順便換成大陸用詞（影片 → 视频）。本來就是簡體的只補漏掉的繁體字，不換詞（不然 什么 → 什幺、程序 → 进程）"""
    t = t or ""
    if not hasattr(sc, "f"):
        try:
            import opencc
            sc.f = [opencc.OpenCC(k).convert for k in ("tw2sp", "tw2s", "s2t")]
        except Exception as e:  # noqa: BLE001
            print("簡體轉換略過：", e, flush=True)
            sc.bad = 1
            return t
    ph, ch, back = sc.f

    def simp(c):                                             # 只有簡體才有的字
        try:
            c.encode("big5")
            return False
        except UnicodeEncodeError:
            return back(c) != c
    t = t.replace("么", "\ue000")
    if any(simp(c) for c in t):
        t = "".join(c if c in "乾著徵" else ch(c) for c in t)
    else:
        t = ph(t)
    return t.replace("\ue000", "么")


def chars(t):
    """繁體字 → 簡體字，只換字不換詞（B 站版的字幕要跟講的話一樣）"""
    sc("")
    return sc.f[1]((t or "").replace("么", "\ue000").replace("鑛", "矿")).replace("\ue000", "么") if hasattr(sc, "f") else t or ""


def loc(t):
    """版型裡寫死的字（售價、實測）畫 B 站封面時也要變簡體。LOC.sc 是 "c" 時（B 站版影片）只換字"""
    m = getattr(LOC, "sc", 0)
    return chars(t) if m == "c" else sc(t) if m else t


def font(size):
    p = os.path.join(BASE, "fonts", "NotoSansSC-Black.ttf")
    if getattr(LOC, "sc", 0) and os.path.exists(p):
        from PIL import ImageFont
        return ImageFont.truetype(p, size)
    return _font_tc(size)


def _font_tc(size):
    from PIL import ImageFont
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, size, index=3 if f.endswith("NotoSansCJK-Black.ttc") else 0)
            except OSError:
                continue
    return ImageFont.load_default()


def need_libs(progress=None):
    """rembg / onnxruntime / opencv are installed on first use (free, ~400MB with models)."""
    try:
        import cv2  # noqa: F401
        import rembg  # noqa: F401
        return True
    except ImportError:
        pass
    if progress:
        progress(0.02, "第一次使用：安裝去背工具（免費，約幾分鐘）…")
    # keep numpy at the version speech recognition already uses, so nothing else breaks
    cons = os.path.join(BASE, "work_cover_constraints.txt")
    try:
        import numpy
        open(cons, "w").write(f"numpy=={numpy.__version__}\n")
        extra = ["-c", cons]
    except ImportError:
        extra = []
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "rembg", "onnxruntime", "opencv-python-headless<5", *extra],
                       capture_output=True, text=True, creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError("去背工具安裝失敗：" + (r.stderr or "")[-300:])
    import importlib
    importlib.invalidate_caches()
    return True


_SESS = {}


def cutout(img, kind="person"):
    """PIL RGB -> RGBA with clean alpha (largest blob kept)."""
    import cv2
    import numpy as np
    from PIL import Image
    from rembg import new_session, remove
    name = "u2net_human_seg" if kind == "person" else "isnet-general-use"
    if name not in _SESS:
        _SESS[name] = new_session(name)
    small = img.copy()
    small.thumbnail((1280, 1280))
    m = remove(small, session=_SESS[name], only_mask=True, post_process_mask=True)
    m = np.array(m.resize(img.size, Image.BILINEAR))
    n, lab, stats, _ = cv2.connectedComponentsWithStats((m > 128).astype(np.uint8))
    if n > 1:
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = (lab == big).astype(np.uint8)
        keep = cv2.dilate(keep, np.ones((9, 9), np.uint8))
        m = (m * keep).astype(np.uint8)
    out = img.convert("RGBA")
    out.putalpha(Image.fromarray(m))
    return out


def faces(img):
    """[(x,y,w,h)] biggest first, using OpenCV's bundled detector (no download)."""
    import cv2
    import numpy as np
    g = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    sc = 640 / max(g.shape)
    gs = cv2.resize(g, None, fx=sc, fy=sc) if sc < 1 else g
    sc = min(sc, 1)
    det = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    fs = det.detectMultiScale(gs, 1.1, 5, minSize=(24, 24))
    return sorted([tuple(int(v / sc) for v in f) for f in fs], key=lambda f: -f[2] * f[3])


def sharpness(img):
    import cv2
    import numpy as np
    g = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def outline(rgba, px, color=(255, 255, 255, 255), shadow=True):
    """add a solid outline (and soft drop shadow) around an RGBA cut-out."""
    import cv2
    import numpy as np
    from PIL import Image
    pad = px * 3
    w, h = rgba.size
    canvas = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    a = np.zeros((h + 2 * pad, w + 2 * pad), np.uint8)
    a[pad:pad + h, pad:pad + w] = np.array(rgba.split()[3])
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1))
    ring = cv2.GaussianBlur(cv2.dilate(a, k), (3, 3), 0)
    if shadow:
        sh = cv2.GaussianBlur(ring, (0, 0), px * 1.2)
        sh = np.roll(np.roll(sh, px // 2 + 4, 0), px // 3 + 3, 1)
        canvas.alpha_composite(Image.merge("RGBA", [Image.new("L", canvas.size, 0)] * 3 + [Image.fromarray((sh * 0.6).astype(np.uint8))]))
    col = Image.new("RGBA", canvas.size, color)
    col.putalpha(Image.fromarray(ring))
    canvas.alpha_composite(col)
    canvas.alpha_composite(rgba, (pad, pad))
    return canvas


# ---------------------------------------------------------------- 1) frames
def source_for(clips, c, work):
    src = clips[c].get("path") or clips[c].get("src")
    if src and os.path.exists(src):
        return src, False
    px = os.path.join(work, f"proxy_c{c}.mp4")
    return (px, True) if os.path.exists(px) else (None, True)


@functools.lru_cache(512)
def hlg(src):
    r = subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer", "-of", "csv=p=0", src], capture_output=True, text=True, creationflags=NOWIN)
    return "arib-std-b67" in r.stdout


def grab(src, t, out, width=1920):
    import frame
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{max(0, t):.2f}", "-i", src, "-frames:v", "1",
                    "-vf", f"scale='min({width},iw)':-2" + ("," + frame.HLG if hlg(src) else ""), "-q:v", "2", out], capture_output=True, creationflags=NOWIN)
    return os.path.exists(out)


def pick_frames(proj, sents, log, progress, n_cand=48, ai=True):
    from PIL import Image
    work = os.path.join(proj, "work")
    d = os.path.join(work, "covers", "frames")
    os.makedirs(d, exist_ok=True)
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    import frame
    tall = frame.tall(clips, work=work)
    # candidate moments: middle of kept sentences, spread over the whole video
    step = max(1, len(sents) // n_cand)
    moments = [(s["c"], (s["s"] + s["e"]) / 2) for s in sents[::step]][:n_cand]
    cands = []
    for i, (c, t) in enumerate(moments):
        progress(0.05 + 0.35 * i / max(len(moments), 1), f"找表情最好的畫面 {i + 1}/{len(moments)}")
        px = os.path.join(work, f"proxy_c{c}.mp4")
        src = px if os.path.exists(px) and not frame.odd(clips[c], tall) else source_for(clips, c, work)[0]      # 橫直混拍的工作檔有補邊，封面要用原本的畫面
        if not src:
            continue
        f = os.path.join(d, f"s_{c}_{t:.2f}.jpg")
        if not os.path.exists(f) and not grab(src, t, f, 640):
            continue
        im = Image.open(f)
        fs = faces(im)
        if not fs:
            continue
        x, y, w, h = fs[0]
        sc = (h / im.height) * min(sharpness(im.crop((x, y, x + w, y + h))) / 120, 1.5)
        cands.append({"c": c, "t": round(t, 2), "small": f, "score": round(sc, 4), "face": [x, y, w, h]})
    cands.sort(key=lambda x: -x["score"])
    picked = []
    for x in cands:   # different moments (≥ 8 s apart)
        if all(x["c"] != p["c"] or abs(x["t"] - p["t"]) > 8 for p in picked):
            picked.append(x)
        if len(picked) >= 8:
            break
    import brain
    if ai and len(picked) > 3 and AS.vlm_ok():
        progress(0.42, "AI 挑選最生動的表情…")
        try:
            j = AS.first_json(AS.ask_vision(PICK_PROMPT.format(n=len(picked)), [contact(picked, d)]))
            best = [int(re.sub(r"\D", "", str(v))) - 1 for v in (j or {}).get("best", []) if re.sub(r"\D", "", str(v))]
            best = [b for b in dict.fromkeys(best) if 0 <= b < len(picked)]
            if best:
                picked = [picked[b] for b in best] + [p for k, p in enumerate(picked) if k not in best]
                log(f"看圖 AI 選了：{[b + 1 for b in best]}")
        except brain.NoClaude:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"看圖 AI 挑畫面失敗，改用自動評分：{e!r}")
    if not picked and moments:   # nobody's face found: just use a few moments
        picked = [{"c": c, "t": round(t, 2), "score": 0} for c, t in moments[:: max(1, len(moments) // 4)][:4]]
    out = []
    for k, p in enumerate(picked[:6]):
        src, _ = source_for(clips, p["c"], work)
        f = os.path.join(d, f"f_{p['c']}_{p['t']:.2f}.jpg")
        if src and (os.path.exists(f) or grab(src, p["t"], f)):
            out.append({"id": f"f{p['c']}_{p['t']:.2f}", "c": p["c"], "t": p["t"], "file": os.path.relpath(f, work)})
    return out


def frame_at(proj, c, t):
    """extra candidate from the editor's current position"""
    work = os.path.join(proj, "work")
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    src, _ = source_for(clips, c, work)
    d = os.path.join(work, "covers", "frames")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, f"f_{c}_{t:.2f}.jpg")
    if src and (os.path.exists(f) or grab(src, t, f)):
        return {"id": f"f{c}_{t:.2f}", "c": c, "t": round(t, 2), "file": os.path.relpath(f, work)}
    return None


def contact(picked, d):
    """候選畫面拼成一張有編號的圖（一次傳很多張，有些看圖模型會拒收）"""
    from PIL import Image, ImageDraw
    sheet = Image.new("RGB", (4 * 480, math.ceil(len(picked) / 4) * 270), (0, 0, 0))
    dr = ImageDraw.Draw(sheet)
    for i, p in enumerate(picked):
        x, y = i % 4 * 480, i // 4 * 270
        im = Image.open(p["small"]).convert("RGB")
        im.thumbnail((480, 270))
        sheet.paste(im, (x + (480 - im.width) // 2, y))
        dr.rectangle((x, y, x + 62, y + 62), fill=(255, 220, 0))
        dr.text((x + 16, y), str(i + 1), font=font(46), fill=(0, 0, 0))
    f = os.path.join(d, "pick.jpg")
    sheet.save(f, quality=88)
    return f


# ---------------------------------------------------------------- 2) titles
def clean(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip("「」\"'")
    return s[:n]


def make_titles(job, sents, log):
    title = job.get("title") or ""
    out = []
    import brain
    brain.need()
    if AS.PR.ollama_ok():
        text = "".join(s["text"] + "\n" for s in sents)
        if len(text) > 2600:   # beginning + spread samples keeps the prompt small (fast on local AI)
            k = max(1, len(sents) // 40)
            text = "".join(s["text"] + "\n" for s in sents[:25]) + "…\n" + "".join(s["text"] + "\n" for s in sents[25::k])
            text = text[:2600]
        try:
            j = AS.first_json(AS.ask_text(TITLE_PROMPT.format(title=title, text=text)))
            if isinstance(j, dict):
                j = next((v for v in j.values() if isinstance(v, list)), [j])
            for x in j or []:
                if isinstance(x, dict) and clean(x.get("main"), 14):
                    out.append({"tag": clean(x.get("tag"), 8), "top": clean(x.get("top"), 20), "main": clean(x.get("main"), 14)})
            log(f"AI 標題：{[o['main'] for o in out]}")
        except brain.NoClaude:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"AI 想標題失敗：{e!r}")
    if not out:   # no local AI: use the project title
        parts = [x for x in re.split(r"[｜|:：!！?？]", title) if x.strip()]
        main = clean(parts[0] if parts else title, 14) or "影片標題"
        out = [{"tag": "", "top": clean(" ".join(parts[1:]), 20), "main": main}]
    return out[:4]


# ---------------------------------------------------------------- 3) render
def text_layer(size, text, px, style, stroke_ratio=0.15, skew=0.0, max_w=None):
    """big title text: gradient fill + thick black stroke + drop shadow, returned as RGBA image."""
    text = loc(text)
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    f = font(px)
    while max_w and px > 30:
        f = font(px)
        l, t, r, b = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f, stroke_width=int(px * stroke_ratio))
        if r - l <= max_w:
            break
        px = int(px * 0.94)
    sw = max(2, int(px * stroke_ratio))
    tmp = ImageDraw.Draw(Image.new("L", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=f, stroke_width=sw)
    pad = sw * 3
    W, H = r - l + 2 * pad, b - t + 2 * pad
    org = (pad - l, pad - t)
    stroke = Image.new("L", (W, H), 0)
    ImageDraw.Draw(stroke).text(org, text, font=f, fill=255, stroke_width=sw, stroke_fill=255)
    fill = Image.new("L", (W, H), 0)
    ImageDraw.Draw(fill).text(org, text, font=f, fill=255)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = stroke.filter(ImageFilter.GaussianBlur(sw * 0.6))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 200), (int(sw * 0.5), int(sw * 0.8)), sh)
    out.alpha_composite(shadow)
    out.paste((10, 10, 10, 255), (0, 0), stroke)
    yy = np.linspace(0, 1, H)[:, None, None]
    top_c, bot_c = {"yg": ((255, 246, 0), (110, 235, 40)), "yellow": ((255, 236, 0), (255, 214, 0)),
                    "white": ((255, 255, 255), (232, 232, 232)), "red": ((255, 70, 60), (215, 20, 20)),
                    "money": ((255, 238, 120), (255, 158, 0)), "gold": ((255, 252, 240), (210, 170, 100)), "cyan": ((235, 255, 255), (40, 200, 255))}.get(style, ((255, 246, 0), (110, 235, 40)))
    # gradient mostly in the lower half so the top of each character stays bright yellow
    k = np.clip((yy - 0.38) / 0.5, 0, 1)
    grad = (np.array(top_c) * (1 - k) + np.array(bot_c) * k).astype(np.uint8)
    grad = np.repeat(grad, W, axis=1)
    g = Image.fromarray(grad, "RGB").convert("RGBA")
    g.putalpha(fill)
    out.alpha_composite(g)
    if skew:
        out = out.transform((W + int(abs(skew) * H), H), Image.AFFINE, (1, skew, -abs(skew) * H if skew > 0 else 0, 0, 1, 0),
                            resample=Image.BICUBIC)
    return out


def tag_layer(text, px):
    from PIL import Image, ImageDraw
    text = loc(text)
    f = font(px)
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    padx, pady = int(px * 0.45), int(px * 0.22)
    W, H = r - l + 2 * padx, b - t + 2 * pady
    im = Image.new("RGBA", (W + 8, H + 8), (0, 0, 0, 0))
    dd = ImageDraw.Draw(im)
    dd.rounded_rectangle((4, 4, W + 4, H + 4), radius=int(px * 0.18), fill=(225, 30, 40, 255), outline=(255, 255, 255, 255), width=max(3, px // 14))
    dd.text((4 + padx - l, 4 + pady - t), text, font=f, fill=(255, 255, 255, 255))
    return im.rotate(4, expand=True, resample=Image.BICUBIC)


def without_person(img, work, key):
    """背景用：把人物的位置用旁邊的顏色補起來，去背人物疊上去時才不會有第二張臉"""
    import cv2
    import numpy as np
    from PIL import Image
    f = os.path.join(work, "covers", "cut", f"{key}.png")
    if not os.path.exists(f):
        return img
    w, h = 480, max(2, int(480 * img.height / img.width))
    a = cv2.resize(np.array(Image.open(f).split()[3]), (w, h))
    keep = 1 - cv2.dilate((a > 30).astype(np.float32), np.ones((19, 19), np.uint8))
    b = cv2.resize(np.array(img.convert("RGB")), (w, h)).astype(np.float32)
    out, done = b * keep[..., None], keep.copy()
    for sig in (12, 30, 70, 160):
        den = cv2.GaussianBlur(keep, (0, 0), sig)
        fill = cv2.GaussianBlur(b * keep[..., None], (0, 0), sig) / np.maximum(den, 1e-4)[..., None]
        k = np.clip((den - .04) / .1, 0, 1) * (1 - done)
        out += fill * k[..., None]
        done += k
    out = np.where(done[..., None] > .02, out / np.maximum(done, .02)[..., None], b.mean((0, 1)))
    m = cv2.GaussianBlur(1 - keep, (0, 0), 5)[..., None]
    soft = cv2.GaussianBlur(out, (0, 0), 6)
    return Image.fromarray(np.clip(b * (1 - m) + soft * m, 0, 255).astype(np.uint8)).resize(img.size, Image.BICUBIC)


def background(img, W, H):
    import cv2
    import numpy as np
    from PIL import Image, ImageEnhance
    sc = max(W / img.width, H / img.height)
    bg = img.convert("RGB").resize((int(img.width * sc) + 1, int(img.height * sc) + 1), Image.LANCZOS)
    x0, y0 = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((x0, y0, x0 + W, y0 + H))
    small = cv2.resize(np.array(bg), (W // 4, H // 4))
    small = cv2.GaussianBlur(small, (0, 0), 3)
    bg = Image.fromarray(cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR))
    bg = ImageEnhance.Color(bg).enhance(1.35)
    bg = ImageEnhance.Contrast(bg).enhance(1.12)
    bg = ImageEnhance.Brightness(bg).enhance(0.62)
    return bg.convert("RGBA")


def rays(W, H, cx, cy, color=(255, 236, 160), alpha=46, n=22):
    import cv2
    import numpy as np
    from PIL import Image
    w4, h4 = W // 4, H // 4
    m = np.zeros((h4, w4), np.uint8)
    R = math.hypot(w4, h4)
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n * 0.55
        pts = np.array([[cx / 4, cy / 4], [cx / 4 + R * math.cos(a0), cy / 4 + R * math.sin(a0)],
                        [cx / 4 + R * math.cos(a1), cy / 4 + R * math.sin(a1)]], np.int32)
        cv2.fillPoly(m, [pts], 255, lineType=cv2.LINE_AA)
    yy, xx = np.mgrid[0:h4, 0:w4]
    fade = np.clip(1 - np.hypot(xx - cx / 4, yy - cy / 4) / (R * 0.8), 0, 1)
    m = cv2.GaussianBlur((m * fade).astype(np.uint8), (0, 0), 1.2)
    m = cv2.resize(m, (W, H))
    lay = Image.new("RGBA", (W, H), color + (0,))
    lay.putalpha(Image.fromarray((m.astype(np.float32) * alpha / 255).astype(np.uint8)))
    return lay


def vignette(W, H, strength=0.55):
    import numpy as np
    from PIL import Image
    yy, xx = np.mgrid[0:H // 4, 0:W // 4]
    d = np.hypot((xx - W / 8) / (W / 8), (yy - H / 8) / (H / 8)) / 1.414
    a = (np.clip(d - 0.35, 0, 1) / 0.65) ** 1.6 * 255 * strength
    lay = Image.new("RGBA", (W // 4, H // 4), (0, 0, 0, 0))
    lay.putalpha(Image.fromarray(a.astype(np.uint8)))
    return lay.resize((W, H))


def person_crop(frame_img, work, key, layout):
    """cut the person out once (cached) and crop to head + upper body."""
    from PIL import Image
    cache = os.path.join(work, "covers", "cut", f"{key}.png")
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    if os.path.exists(cache):
        cut = Image.open(cache)
    else:
        cut = cutout(frame_img, "person")
        cut.save(cache)
    a = cut.split()[3]
    bb = a.point(lambda v: 255 if v > 60 else 0).getbbox()
    if not bb:
        return None
    import numpy as np
    x0, y0, x1, y1 = bb
    mh = y1 - y0
    al = np.array(a)
    # a real face sits inside the cut-out, near its top (ignores T-shirt prints etc.)
    good = [f for f in faces(frame_img)
            if al[min(al.shape[0] - 1, f[1] + f[3] // 2), min(al.shape[1] - 1, f[0] + f[2] // 2)] > 128 and f[1] < y0 + 0.4 * mh]
    if good:
        fx, fy, fw, fh = good[0]
        cx = fx + fw // 2
    else:   # no face: assume the head is the top of the cut-out
        rows = al[y0:y0 + max(1, mh // 8)] > 128
        xs = np.where(rows.any(0))[0]
        cx = int(xs.mean()) if len(xs) else (x0 + x1) // 2
        fh = max(20, int(len(xs) * 1.0) if len(xs) else (x1 - x0) // 3)
    top = max(0, y0 - int(fh * 0.08))
    bottom = min(cut.height, top + int(fh * (4.4 if layout == "long" else 5.6)))
    half = int(fh * (2.7 if layout == "long" else 2.5))
    return cut.crop((max(x0, cx - half), top, min(x1, cx + half), bottom))


def product_cut(path, work):
    from PIL import Image
    cache = os.path.join(work, "covers", "cut", "p_" + AS.file_key(path) + ".png")
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    if os.path.exists(cache):
        return Image.open(cache)
    im = Image.open(path).convert("RGB")
    if im.mode == "RGBA" and im.split()[3].getextrema()[0] < 250:
        cut = im
    else:
        cut = cutout(im, "product")
        bb = cut.split()[3].point(lambda v: 255 if v > 60 else 0).getbbox()
        cut = cut.crop(bb) if bb else im.convert("RGBA")
    cut.save(cache)
    return cut


# ---------------------------------------------------------------- 版型（spec.tpl）
def split_title(t, n=2):
    """主標拆行：有空格就照空格，沒有就找靠近中間、不切開數字和英文的位置"""
    t = (t or "").strip()
    parts = [x for x in re.split(r"[\s|｜]+", t) if x]
    if len(parts) > 1 or len(t) <= 4 or n < 2:
        return (parts[:n - 1] + ["".join(parts[n - 1:])]) if len(parts) > n else (parts or [""])
    best, bs = None, 1e9
    for i in range(2, len(t) - 1):
        a, b = t[i - 1], t[i]
        if re.match(r"[0-9A-Za-z.,]", a) and re.match(r"[0-9A-Za-z.,萬元塊%]", b) or b in "的了嗎吧呢啊!！?？，。、」":
            continue
        sc = abs(i - len(t) / 2) - (1.2 if a in "的了是，！!?？" else 0) - (1.6 if b in "花到誰氣竟卻要買賣被把讓老全最超我你他她有沒不" else 0)
        if sc < bs:
            best, bs = i, sc
    return [t[:best], t[best:]] if best else [t]


def find_number(sents):
    """逐字稿裡最大的金額，例如 日幣36500、20萬。找不到回空字串"""
    top, out = 0, ""
    for s in sents:
        for m in re.finditer(r"(日幣|台幣|美金)?\s*(\d[\d,]*(?:\.\d+)?)\s*(萬|億)?\s*(多)?\s*(元|塊|日幣|台幣|美金|円)?", s.get("text", "")):
            cur, num, unit, _, tail = m.groups()
            if not (cur or tail):
                continue
            try:
                v = float(num.replace(",", "")) * {"萬": 1e4, "億": 1e8}.get(unit, 1)
            except ValueError:
                continue
            if v > top and v >= 100:
                top = v
                cur = cur or (tail if tail not in ("元", "塊", "円") else "")
                out = (cur or "") + (num if unit else f"{int(v):,}") + (unit or "") + ("" if cur else "元")
    return out


def burst_bg(W, H, cx, cy, c1, c2, n=18):
    import cv2
    import numpy as np
    from PIL import Image
    im = np.full((H, W, 3), c1, np.uint8)
    R = math.hypot(W, H)
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + .5) / n
        cv2.fillPoly(im, [np.array([[cx, cy], [cx + R * math.cos(a0), cy + R * math.sin(a0)], [cx + R * math.cos(a1), cy + R * math.sin(a1)]], np.int32)], c2, lineType=cv2.LINE_AA)
    g = max(16, W // 70)                                     # 角落的網點
    for y in range(0, H, g):
        for x in range((y // g % 2) * g // 2, W, g):
            d = (x / W * .6 + y / H) - .95
            if d > 0:
                cv2.circle(im, (x, y), int(min(g * .46, d * g * .9)), tuple(int(v * .82) for v in c2), -1, lineType=cv2.LINE_AA)
    return Image.fromarray(im).convert("RGBA")


def shade(W, H, box, a0, a1, horizontal=False, color=(0, 0, 0)):
    """box 範圍內由 a0 到 a1 的漸層陰影"""
    import numpy as np
    from PIL import Image
    x0, y0, x1, y1 = box
    g = np.linspace(a0, a1, (x1 - x0) if horizontal else (y1 - y0))
    m = np.tile(g, (y1 - y0, 1)) if horizontal else np.tile(g[:, None], (1, x1 - x0))
    lay = Image.new("RGBA", (W, H), color + (0,))
    al = Image.new("L", (W, H), 0)
    al.paste(Image.fromarray(m.astype(np.uint8)), (x0, y0))
    lay.putalpha(al)
    return lay


def bar_text(text, px, bg, fg, max_w, tilt=0):
    """色塊標題：斜角色塊加粗字"""
    from PIL import Image, ImageDraw
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    while True:
        f = font(px)
        l, t, r, b = d0.textbbox((0, 0), text, font=f)
        if r - l + px <= max_w or px < 30:
            break
        px = int(px * .94)
    px_, py = int(px * .32), int(px * .16)
    w, h = r - l + 2 * px_, b - t + 2 * py
    k = int(h * .12)
    im = Image.new("RGBA", (w + 2 * k + 16, h + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    q = [(2 * k, 0), (w + 2 * k, 0), (w, h), (0, h)]
    d.polygon([(x + 10, y + 14) for x, y in q], fill=(0, 0, 0, 170))
    d.polygon(q, fill=bg)
    d.text((k + px_ - l, py - t), text, font=f, fill=fg)
    return im.rotate(tilt, expand=True, resample=Image.BICUBIC) if tilt else im


def put(canvas, im, cx, cy, clamp=True):
    """以中心點貼上，超出畫面的部分自動裁掉"""
    W, H = canvas.size
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    if clamp:
        if im.width <= W:
            x = min(max(x, 0), W - im.width)
        if im.height <= H:
            y = min(max(y, 0), H - im.height)
    sx, sy = max(0, -x), max(0, -y)
    ex, ey = min(im.width, W - x), min(im.height, H - y)
    if ex > sx and ey > sy:
        canvas.alpha_composite(im.crop((sx, sy, ex, ey)), (x + sx, y + sy))


def fit(im, w, h):
    from PIL import Image
    k = min(w / im.width, h / im.height)
    return im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)


def arrow(L, color=(235, 25, 30, 255)):
    """往右的彎箭頭，白邊"""
    import cv2
    import numpy as np
    from PIL import Image
    h = int(L * .62)
    m = np.zeros((h, L), np.uint8)
    t = np.linspace(0, 1, 40)
    p0, p1, p2 = np.array([L * .10, h * .80]), np.array([L * .36, h * .14]), np.array([L * .72, h * .42])
    pts = [((1 - u) ** 2 * p0 + 2 * u * (1 - u) * p1 + u * u * p2) for u in t]
    for i in range(39):
        cv2.line(m, tuple(int(v) for v in pts[i]), tuple(int(v) for v in pts[i + 1]), 255, int(L * (.05 + .05 * i / 39)), cv2.LINE_AA)
    dx, dy = pts[-1] - pts[-6]
    a = math.atan2(dy, dx)
    tip = pts[-1] + L * .16 * np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)]) * L * .15
    cv2.fillPoly(m, [np.array([tip, pts[-1] + n, pts[-1] - n], np.int32)], 255, cv2.LINE_AA)
    im = Image.new("RGBA", (L, h), color)
    im.putalpha(Image.fromarray(m))
    return outline(im, max(5, L // 45))


PAIR = {"yg": ["white", "yg"], "yellow": ["white", "yellow"], "white": ["yellow", "white"], "red": ["white", "red"]}
SPLASH = {"yg": ((255, 214, 0), (255, 188, 0)), "yellow": ((230, 32, 38), (200, 18, 28)), "white": ((20, 110, 235), (10, 86, 205)), "red": ((255, 214, 0), (255, 188, 0))}


def render_tpl(tpl, W, H, frame, person, prods, spec):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    long = W > H
    main, top, tag, style, num = spec.get("main", ""), spec.get("top", ""), spec.get("tag", ""), spec.get("style", "yg"), spec.get("num", "")
    pair, ow = PAIR.get(style, PAIR["yg"]), max(8, min(W, H) // 95)
    U = H if long else W
    lines = split_title(main)

    def big(text, px, st, sr=.15, max_w=None, skew=0.0):      # 裁掉四周空白，位置才算得準
        m = text_layer(None, text, px, st, stroke_ratio=sr, max_w=int(max_w) if max_w else None, skew=skew)
        return m.crop(m.split()[3].point(lambda v: 255 if v > 8 else 0).getbbox() or (0, 0, m.width, m.height))

    def two(px, cols, max_w, max_h=None, sr=.15):              # 兩行大字
        ims = [big(x, int(px), cols[min(i, len(cols) - 1)], sr, max_w) for i, x in enumerate(lines)]
        ov = int(min(m.height for m in ims) * .15)
        out = Image.new("RGBA", (max(m.width for m in ims), sum(m.height for m in ims) - ov * (len(ims) - 1)), (0, 0, 0, 0))
        y = 0
        for m in ims:
            out.alpha_composite(m, (0 if long else (out.width - m.width) // 2, y))
            y += m.height - ov
        return fit(out, out.width, int(max_h)) if max_h and out.height > max_h else out

    def head_x(im):
        import numpy as np
        al = np.array(im.split()[3])
        ys = np.where((al > 128).any(1))[0]
        if not len(ys):
            return im.width / 2
        xs = np.where((al[ys[0]:ys[0] + max(2, im.height // 7)] > 128).any(0))[0]
        return float(xs.mean())

    def man(h, w, cx, bottom):                                # 用高度決定大小，頭對準 cx；手臂可以超出畫面
        if person is None:
            return
        m = fit(person, w * 1.75, h)
        m = m if m.height >= h * .98 else fit(person, w * 1.75, h)
        o = outline(m, ow + 2)
        put(canvas, o, cx + o.width / 2 - head_x(o), bottom - o.height / 2 + ow * 4, clamp=False)

    def goods(i, w, h, rot=0, col=(255, 255, 255, 255)):
        if i >= len(prods):
            return None
        g = outline(fit(prods[i], w, h), ow, col)
        return g.rotate(rot, expand=True, resample=Image.BICUBIC) if rot else g

    def chip(px, cx, cy):
        if tag:
            put(canvas, tag_layer(tag, px), cx, cy)

    if tpl == "burst":                                       # 亮色放射底、超大臉、左邊兩行大字
        c1, c2 = SPLASH.get(style, SPLASH["yg"])
        canvas = burst_bg(W, H, int(W * (.70 if long else .5)), int(H * (.45 if long else .5)), c1, c2)
        if long:
            man(H * 1.12, W * .62, W * .76, H * 1.10)
            g = goods(0, W * .20, H * .42, 6)
            if g:
                put(canvas, g, W * .925, H * .76)
            t = two(U * .30, pair, W * .57, H * .60)
            put(canvas, t, W * .025 + t.width / 2, H * .13 + t.height / 2)
            if top:
                b = bar_text(top, int(U * .085), (12, 12, 14, 255), (255, 255, 255, 255), int(W * .50))
                put(canvas, b, W * .025 + b.width / 2, H * .13 + t.height + b.height * .75)
            chip(int(U * .062), W * .12, H * .065)
        else:
            man(H * .60, W * 1.05, W * .5, H * .80)
            g = goods(0, W * .40, H * .22, 6)
            if g:
                put(canvas, g, W * .80, H * .29)
            put(canvas, two(U * .26, pair, W * .96), W * .5, H * .83)
            if top:
                put(canvas, bar_text(top, int(U * .085), (12, 12, 14, 255), (255, 255, 255, 255), int(W * .92)), W * .5, H * .145)
            chip(int(U * .075), W * .22, H * .075)
        return canvas

    if tpl == "drama":                                       # 暗色電影感：彩色邊光、字少、一行紅字
        canvas = ImageEnhance.Brightness(background(frame, W, H).convert("RGB")).enhance(.42).convert("RGBA")
        canvas.alpha_composite(Image.new("RGBA", (W, H), (30, 8, 14, 90)))
        m = fit(person, *((W * .62, H * 1.08) if long else (W * 1.05, H * .64))) if person is not None else None
        px, py = (W * .77, H * 1.04) if long else (W * .5, H * .86)
        if m is not None:
            glow = Image.new("RGBA", (m.width + 240, m.height + 240), (255, 45, 45, 0))
            al = Image.new("L", glow.size, 0)
            al.paste(m.split()[3], (120, 120))
            glow.putalpha(al.filter(ImageFilter.GaussianBlur(38)).point(lambda v: min(255, int(v * 1.25))))
            put(canvas, glow, px, py - m.height / 2, clamp=False)
            put(canvas, m, px, py - m.height / 2, clamp=False)
        if long:
            canvas.alpha_composite(shade(W, H, (0, 0, int(W * .62), H), 225, 0, True))
        canvas.alpha_composite(shade(W, H, (0, int(H * .60), W, H), 0, 225))
        cols = ["white", "red"] if style in ("yg", "red") else pair
        t = two(U * (.27 if long else .24), cols, W * (.58 if long else .95), H * .60, .09)
        put(canvas, t, (W * .035 + t.width / 2) if long else W * .5, H * (.60 if long else .84))
        if top:
            s = text_layer(None, top, int(U * .082), "white", stroke_ratio=.10, max_w=int(W * (.55 if long else .92)))
            put(canvas, s, (W * .04 + s.width / 2) if long else W * .5, (H * .60 if long else H * .84) - t.height / 2 - s.height * .30)
        chip(int(U * .06), W * (.10 if long else .2), H * (.09 if long else .06))
        return canvas

    if tpl == "price":                                       # 超大金色數字
        canvas = burst_bg(W, H, int(W * .5), int(H * .42), (120, 6, 14), (84, 2, 10), 22)
        canvas.alpha_composite(vignette(W, H, .8))
        n = num or next((x for x in re.findall(r"[\d][\d,.]*[萬億]?[元塊]?", " ".join([main, top, tag])) if len(x) > 1), "") or "天價"
        if long:
            man(H * .98, W * .46, W * .17, H * 1.03)
            g = goods(0, W * .27, H * .60, -4)
            if g:
                put(canvas, g, W * .855, H * .33)
            nt = text_layer(None, n, int(H * .36), "money", stroke_ratio=.13, max_w=int(W * (.62 if g else .66)))
            put(canvas, nt.rotate(3, expand=True, resample=Image.BICUBIC), W * (.63 if g else .66), H * (.47 if g else .42))
            if top:
                put(canvas, text_layer(None, top, int(H * .095), "white", max_w=int(W * (.42 if g else .60))), W * (.55 if g else .66), H * (.17 if g else .13))
            put(canvas, big("".join(lines), int(H * .20), pair[1] if pair[1] != "red" else "yellow", .15, W * .72), W * .625, H * .84)
            chip(int(U * .062), W * .11, H * .91)
        else:
            man(H * .56, W, W * .5, H * .86)
            g = goods(0, W * .5, H * .24, -4)
            if g:
                put(canvas, g, W * .74, H * .30)
            if top:
                put(canvas, text_layer(None, top, int(W * .10), "white", max_w=int(W * .92)), W * .5, H * .06)
            put(canvas, text_layer(None, n, int(W * .32), "money", stroke_ratio=.13, max_w=int(W * .96)).rotate(3, expand=True, resample=Image.BICUBIC), W * .5, H * .155)
            put(canvas, two(W * .23, pair, W * .94), W * .5, H * .84)
        return canvas

    if tpl == "rank":                                        # 頒獎台：第 1 名打問號
        canvas = burst_bg(W, H, int(W * (.62 if long else .5)), int(H * .35), (28, 34, 92), (20, 24, 70), 20)
        canvas.alpha_composite(vignette(W, H, .7))
        d = ImageDraw.Draw(canvas)
        x0, bw, base = (W * .375, W * .20, H * .665) if long else (W * .045, W * .303, H * .56)
        hh = H * (.45 if long else .25)
        for pos, rank, lift, col in ((0, 2, .14, (198, 206, 220)), (2, 3, .07, (214, 140, 84)), (1, 1, .23, (255, 200, 20))):
            x = x0 + pos * (bw + W * .004)
            ytop = base - hh * lift * 1.15
            d.rectangle((x, ytop, x + bw, H), fill=col + (255,))
            d.rectangle((x, ytop, x + bw, ytop + 10), fill=(255, 255, 255, 235))
            g = goods(rank - 1, bw * 1.10, hh * .92, 0)
            if g and rank == 1:                              # 第 1 名做成剪影，留懸念
                sil = Image.new("RGBA", prods[0].size, (12, 12, 20, 255))
                sil.putalpha(prods[0].split()[3])
                g = outline(fit(sil, bw * 1.10, hh * .92), ow, (255, 220, 40, 255))
            if g:
                put(canvas, g, x + bw / 2, ytop - g.height / 2 + ow * 3)
            if rank == 1:
                put(canvas, text_layer(None, "?", int(hh * .62), "yellow", max_w=int(bw)), x + bw / 2, ytop - hh * .44)
            put(canvas, text_layer(None, str(rank), int(hh * .24), "white", stroke_ratio=.12), x + bw / 2, ytop + hh * .15)
        if long:
            man(H * .96, W * .44, W * .17, H * 1.02)
        else:
            man(H * .42, W * .95, W * .5, H * .92)
        canvas.alpha_composite(shade(W, H, (0, int(H * .66), W, H), 0, 190))
        if long:
            put(canvas, big("".join(lines), int(H * .20), style, .15, W * .95), W * .5, H * .90)
            if top:
                b = bar_text(top, int(H * .075), (225, 30, 40, 255), (255, 255, 255, 255), int(W * .52))
                put(canvas, b, W * .02 + b.width / 2, H * .075)
        else:
            put(canvas, two(W * .23, pair, W * .94), W * .5, H * .86)
            if top:
                put(canvas, bar_text(top, int(W * .085), (225, 30, 40, 255), (255, 255, 255, 255), int(W * .92)), W * .5, H * .06)
        return canvas

    if tpl == "versus":                                      # 斜切兩色，兩件商品對決
        a, b = burst_bg(W, H, int(W * .25), int(H * .4), (224, 36, 42), (196, 20, 30)), burst_bg(W, H, int(W * .75), int(H * .4), (22, 104, 230), (10, 80, 200))
        cut = Image.new("L", (W, H), 0)
        s = int(W * .06)
        poly = [(W // 2 + s, 0), (W, 0), (W, H), (W // 2 - s, H)] if long else [(0, int(H * .47)), (W, int(H * .39)), (W, H), (0, H)]
        ImageDraw.Draw(cut).polygon(poly, fill=255)
        a.paste(b, (0, 0), cut)
        canvas = a
        ImageDraw.Draw(canvas).line([poly[0], poly[3]] if long else poly[:2], fill=(255, 255, 255, 255), width=ow + 4)
        duel = [prods[0], prods[1]] if len(prods) > 1 else [person, prods[0]] if prods and person is not None else [person, person]
        spots = ((W * .19, H * .37, W * .36, H * .70), (W * .81, H * .37, W * .36, H * .70)) if long else ((W * .30, H * .25, W * .56, H * .30), (W * .70, H * .57, W * .56, H * .28))
        for i, (im, (cx, cy, w, h)) in enumerate(zip(duel, spots)):
            if im is not None:
                put(canvas, outline(fit(im, w, h), ow).rotate(4 if i == 0 else -4, expand=True, resample=Image.BICUBIC), cx, cy)
        if len(prods) > 1 and long:
            man(H * .62, W * .30, W * .5, H * .91)
        put(canvas, text_layer(None, "VS", int(U * .20), "yellow", stroke_ratio=.16, skew=-.15), W * .5, H * (.12 if long else .43))
        canvas.alpha_composite(shade(W, H, (0, int(H * .62), W, H), 0, 200))
        if long:
            m = big("".join(lines), int(H * .21), style, .15, W * .94)
            put(canvas, m, W * .5, H * .97 - m.height / 2)
            if top:
                b = bar_text(top, int(H * .068), (12, 12, 14, 255), (255, 255, 255, 255), int(W * .60))
                put(canvas, b, W * .5, H * .97 - m.height - b.height * .28)
        else:
            put(canvas, two(W * .23, pair, W * .94), W * .5, H * .85)
            if top:
                put(canvas, bar_text(top, int(W * .085), (12, 12, 14, 255), (255, 255, 255, 255), int(W * .92)), W * .5, H * .05)
        return canvas

    if tpl == "circle":                                      # 原畫面調亮，紅圈框商品，箭頭指過去
        canvas = ImageEnhance.Brightness(background(frame, W, H).convert("RGB")).enhance(1.25).convert("RGBA")
        canvas.alpha_composite(vignette(W, H, .5))
        D = int(U * (.62 if long else .50))
        cx, cy = (W * .78, H * .335) if long else (W * .72, H * .255)
        SS = Image.new("RGBA", (D * 2, D * 2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(SS)
        sd.ellipse((4, 4, 2 * D - 4, 2 * D - 4), fill=(255, 255, 255, 255))
        sd.ellipse((22, 22, 2 * D - 22, 2 * D - 22), fill=(232, 22, 30, 255))
        sd.ellipse((66, 66, 2 * D - 66, 2 * D - 66), fill=(255, 250, 235, 255))
        disc = SS.resize((D, D), Image.LANCZOS)
        if long:
            man(H * 1.02, W * .56, W * .26, H * 1.04)
        else:
            man(H * .52, W, W * .40, H * .86)
        put(canvas, disc, cx, cy)
        if prods:
            put(canvas, outline(fit(prods[0], D * .84, D * .90), max(5, ow // 2), shadow=True), cx, cy)
        else:
            put(canvas, text_layer(None, "?", int(D * .72), "red"), cx, cy)
        ar = arrow(int(U * .34))
        put(canvas, ar if long else ar.rotate(38, expand=True, resample=Image.BICUBIC), *((W * .515, H * .27) if long else (W * .30, H * .27)))
        canvas.alpha_composite(shade(W, H, (0, int(H * .60), W, H), 0, 200))
        if long:
            m = big("".join(lines), int(H * .21), style, .15, W * .95)
            put(canvas, m, W * .5, H * .97 - m.height / 2)
            if top:
                b = bar_text(top, int(H * .068), (255, 255, 255, 255), (16, 16, 20, 255), int(W * .5))
                put(canvas, b, W * .97 - b.width / 2, H * .97 - m.height - b.height * .28)
        else:
            put(canvas, two(W * .23, pair, W * .94), W * .5, H * .85)
            if top:
                put(canvas, bar_text(top, int(W * .085), (255, 255, 255, 255), (16, 16, 20, 255), int(W * .92)), W * .5, H * .06)
        chip(int(U * .06), W * (.10 if long else .2), H * (.08 if long else .12))
        return canvas

    # variety：綜藝色塊標題，畫面不模糊
    sc = max(W / frame.width, H / frame.height)
    bg = frame.resize((int(frame.width * sc) + 1, int(frame.height * sc) + 1), Image.LANCZOS)
    x, y = (bg.width - W) // 2, (bg.height - H) // 2
    canvas = ImageEnhance.Color(bg.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(7))).enhance(1.3).convert("RGBA")
    canvas = ImageEnhance.Brightness(canvas.convert("RGB")).enhance(.82).convert("RGBA")
    c = {"yg": (255, 222, 0, 255), "yellow": (255, 222, 0, 255), "white": (255, 255, 255, 255), "red": (228, 28, 38, 255)}.get(style, (255, 222, 0, 255))
    fg = (255, 255, 255, 255) if style == "red" else (16, 16, 20, 255)
    c2 = (255, 255, 255, 255) if style == "red" else (228, 28, 38, 255)
    f2 = (16, 16, 20, 255) if style == "red" else (255, 255, 255, 255)
    if long:
        man(H * 1.02, W * .56, W * .72, H * 1.02)
        g = goods(0, W * .26, H * .46, 5)
        if g:
            put(canvas, g, W * .17, H * .27)
        canvas.alpha_composite(shade(W, H, (0, int(H * .5), W, H), 0, 150))
        b2 = bar_text(lines[-1], int(H * .215), c, fg, int(W * .80), 2)
        put(canvas, b2, W * .025 + b2.width / 2, H * .845)
        yy = H * .845 - b2.height * .5
        if len(lines) > 1:
            b1 = bar_text(lines[0], int(H * .165), c2, f2, int(W * .62), 2)
            put(canvas, b1, W * .03 + b1.width / 2, yy - b1.height * .30)
            yy -= b1.height * .78
        if top:
            t = text_layer(None, top, int(H * .075), "white", max_w=int(W * .5))
            put(canvas, t, W * .025 + t.width / 2, yy - t.height * .22)
    else:
        man(H * .64, W, W * .5, H * .84)
        canvas.alpha_composite(shade(W, H, (0, int(H * .5), W, H), 0, 170))
        yy = H * .78
        for i, ln in enumerate(lines):
            b = bar_text(ln, int(W * .20), c2 if i == 0 and len(lines) > 1 else c, f2 if i == 0 and len(lines) > 1 else fg, int(W * .94), 2)
            put(canvas, b, W * .5, yy)
            yy += b.height * .86
        if top:
            put(canvas, text_layer(None, top, int(W * .10), "white", max_w=int(W * .94)), W * .5, H * .07)
    chip(int(U * .065), W * (.90 if long else .2), H * (.08 if long else .14))
    return canvas


def render(proj, spec, out_path):
    """spec.layout 是 bili 時一次出兩張：16:9 和 4:3"""
    if spec.get("ai") or spec.get("layout") != "bili":
        return _render(proj, spec, out_path)
    s = {**spec, "layout": "long", **{k: sc(spec.get(k)) for k in ("main", "top", "tag", "num")}}
    LOC.sc = not hasattr(sc, "bad")                          # 轉換工具壞掉時用繁體字型，不要缺字
    try:
        _render(proj, s, pair43(out_path), (1440, 1080))
        return _render(proj, s, out_path)
    finally:
        LOC.sc = 0


def _render(proj, spec, out_path, size=None):
    """spec: {layout, frame(file rel. to work), tag, top, main, style, product(path|None)}"""
    from PIL import Image
    if spec.get("ai"):                                       # Claude 設計的
        import cover_ai
        return cover_ai.render(proj, spec, out_path)
    work = os.path.join(proj, "work")
    layout = spec.get("layout", "long")
    W, H = size or SIZES[layout]
    spec = {**spec, "frame": spec["frame"].replace("\\", "/")}
    frame = Image.open(os.path.join(work, spec["frame"])).convert("RGB")
    key = os.path.splitext(os.path.basename(spec["frame"]))[0]
    if spec.get("tpl") in CP.NAMES:                          # 平面設計風的版型（cover_pro.py）
        person_crop(frame, work, key, layout)                # 先把去背存好
        cf = os.path.join(work, "covers", "cut", key + ".png")
        cuts = []
        for p in [spec.get("product")] + list(spec.get("more") or []):
            if p and len(cuts) < CP.MANY.get(spec["tpl"], 1) and os.path.exists(p):
                try:
                    cuts.append(product_cut(p, work))
                except Exception:  # noqa: BLE001
                    pass
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        cut = Image.open(cf).convert("RGBA") if os.path.exists(cf) else None
        CP.render(spec["tpl"], W, H, frame, cut, [c for c in cuts if c is not None], spec).convert("RGB").save(out_path, quality=93)
        return out_path
    person = person_crop(frame, work, key, layout)
    if person is not None:
        frame = without_person(frame, work, key)
    prod = None
    if spec.get("product") and os.path.exists(spec["product"]):
        try:
            prod = product_cut(spec["product"], work)
        except Exception:  # noqa: BLE001
            prod = None
    tpl = spec.get("tpl", "classic")
    if tpl in TPLS and tpl != "classic":
        cuts = [prod] if prod is not None else []
        for p in spec.get("more") or []:                     # 排行榜、對決要用的其他商品
            if len(cuts) < 3 and p != spec.get("product") and os.path.exists(p):
                try:
                    cuts.append(product_cut(p, work))
                except Exception:  # noqa: BLE001
                    pass
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        render_tpl(tpl, W, H, frame, person, cuts, spec).convert("RGB").save(out_path, quality=92)
        return out_path
    canvas = background(frame, W, H)
    if layout == "long":
        pcx, pcy = int(W * (0.27 if prod else 0.30)), int(H * 0.42)
    else:
        pcx, pcy = W // 2, int(H * 0.48)
    canvas.alpha_composite(rays(W, H, pcx, pcy))
    canvas.alpha_composite(vignette(W, H))
    ow = max(8, W // 130)
    if prod is not None:
        ph = int(H * (0.66 if layout == "long" else 0.30))
        pr = prod.resize((max(1, int(prod.width * ph / prod.height)), ph), Image.LANCZOS)
        maxw = int(W * (0.42 if layout == "long" else 0.55))
        if pr.width > maxw:
            pr = pr.resize((maxw, max(1, int(pr.height * maxw / pr.width))), Image.LANCZOS)
        pr = outline(pr, ow).rotate(-4, expand=True, resample=Image.BICUBIC)
        if layout == "long":
            canvas.alpha_composite(pr, (int(W * 0.73 - pr.width / 2), int(H * 0.40 - pr.height / 2)))
        else:
            canvas.alpha_composite(pr, (int(W * 0.70 - pr.width / 2), int(H * 0.17 - pr.height / 2)))
    if person is not None:
        th = int(H * (1.02 if layout == "long" else 0.66))
        p2 = person.resize((max(1, int(person.width * th / person.height)), th), Image.LANCZOS)
        maxw = int(W * (0.60 if layout == "long" else 1.0))
        if p2.width > maxw:
            p2 = p2.resize((maxw, max(1, int(p2.height * maxw / p2.width))), Image.LANCZOS)
        p2 = outline(p2, ow + 2)
        pad = (ow + 2) * 3
        if layout == "long":
            canvas.alpha_composite(p2, (int(pcx - p2.width / 2), int(H * 0.02) - pad))
        else:
            canvas.alpha_composite(p2, (int(pcx - p2.width / 2), int(H * 0.17) - pad))
    # ---- text block
    main, top, tag = re.sub(r"[\s|｜]+", "", spec.get("main", "")), spec.get("top", ""), spec.get("tag", "")
    style = spec.get("style", "yg")
    if layout == "long":
        ml = text_layer(None, main, int(H * 0.26), style, max_w=int(W * 0.96))
        y = H - ml.height + int(ml.height * 0.06)
        canvas.alpha_composite(ml, ((W - ml.width) // 2, y))
        if top:
            tl = text_layer(None, top, int(H * 0.10), "white", stroke_ratio=0.16, skew=-0.15, max_w=int(W * 0.70))
            tx = (W - tl.width) // 2
            if tag:
                tg = tag_layer(tag, int(H * 0.062))
                total = tg.width + 12 + tl.width
                tx = (W - total) // 2 + tg.width + 12
                canvas.alpha_composite(tg, (tx - tg.width - 12, y - tg.height + int(tl.height * 0.15)))
            canvas.alpha_composite(tl, (tx, y - tl.height + int(tl.height * 0.22)))
        elif tag:
            tg = tag_layer(tag, int(H * 0.055))
            canvas.alpha_composite(tg, (int(W * 0.62), y - tg.height))
    else:
        lines = split_title(spec.get("main", "")) if len(main) > 5 else [main]
        mls = [text_layer(None, ln, int(W * 0.23), style, max_w=int(W * 0.96)) for ln in lines]
        y = int(H * 0.975) - sum(int(m.height * 0.82) for m in mls) - int(mls[-1].height * 0.18)
        for ml in mls:
            canvas.alpha_composite(ml, ((W - ml.width) // 2, y))
            y += int(ml.height * 0.82)
        ty = int(H * 0.045)
        if tag:
            tg = tag_layer(tag, int(W * 0.07))
            canvas.alpha_composite(tg, ((W - tg.width) // 2, ty))
            ty += tg.height
        if top:
            tl = text_layer(None, top, int(W * 0.11), "white", stroke_ratio=0.16, skew=-0.15, max_w=int(W * 0.94))
            canvas.alpha_composite(tl, ((W - tl.width) // 2, ty))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.convert("RGB").save(out_path, quality=92)
    return out_path


def export(proj, spec, src_img, job):
    """final file in output/: 1280x720 JPG for YouTube (under 2 MB), or 1080x1920 for shorts."""
    from PIL import Image
    import studio
    out = studio.outdir(proj)
    os.makedirs(out, exist_ok=True)
    layout = spec.get("layout", "long")
    title = re.sub(r'[\\/:*?"<>|]+', "_", job.get("title") or "封面")
    if layout == "bili":                                     # 投稿頁有兩個封面位置
        _jpg(Image.open(pair43(src_img)).convert("RGB"), os.path.join(out, f"封面_B站_4比3_{title}.jpg"))
        return _jpg(Image.open(src_img).convert("RGB"), os.path.join(out, f"封面_B站_16比9_{title}.jpg"))
    return _jpg(Image.open(src_img).convert("RGB").resize(EXPORT[layout], Image.LANCZOS), os.path.join(out, f"封面_{'長影音' if layout == 'long' else '短影音'}_{title}.jpg"))


def _jpg(im, p):
    """存成 2 MB 以內（YouTube 和 B 站都是這個上限）"""
    q = 92
    while True:
        im.save(p, quality=q, optimize=False)
        if os.path.getsize(p) < 1.9e6 or q <= 60:
            break
        q -= 8
    return p


# ---------------------------------------------------------------- main flow
def state_path(proj):
    return os.path.join(proj, "work", "covers", "covers.json")


def load_state(proj):
    p = state_path(proj)
    st = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"frames": [], "titles": [], "variants": []}
    st["tpls"], st["pro"], st["pals"], st["pal_def"] = TPLS, list(CP.NAMES), {k: [v[0], "#%02x%02x%02x" % v[1]] for k, v in CP.PAL.items()}, CP.DEF
    st["need_num"], st["need_prod"] = ["price", *CP.NEED_NUM], ["rank", "versus", "circle", *CP.NEED_PROD]
    return st


def save_state(proj, st):
    os.makedirs(os.path.dirname(state_path(proj)), exist_ok=True)
    json.dump(st, open(state_path(proj), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def products(proj):
    """product / art images from the 素材 analysis, best first (placed ones first)."""
    work = os.path.join(proj, "work")
    ca = os.path.join(work, "assets.json")
    if not os.path.exists(ca):
        return []
    cache = json.load(open(ca, encoding="utf-8"))
    pl = os.path.join(work, "placements.json")
    placed = {p["key"] for p in (json.load(open(pl, encoding="utf-8")) if os.path.exists(pl) else []) if p.get("source") != "removed"}
    out = [a for a in cache.values() if a.get("type") == "image" and not a.get("dup_of") and a.get("kind") in ("product", "art") and os.path.exists(a["path"])]
    out.sort(key=lambda a: (a["key"] not in placed, a["file"]))
    return [{"key": a["key"], "path": a["path"], "title": a.get("title") or a["file"], "thumb": a.get("thumb")} for a in out]


def run(job_path, progress=None):
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    job = json.load(open(job_path, encoding="utf-8"))
    logf = os.path.join(work, "cover_log.txt")

    def log(m):
        with open(logf, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + m + "\n")

    prog = progress or (lambda f, m: None)
    need_libs(prog)
    sents = AS.sentences(proj)
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    layout = __import__("frame").kind(job, clips)
    st = load_state(proj)
    frames = pick_frames(proj, sents, log, prog)
    prog(0.5, "AI 想封面標題…")
    titles = make_titles(job, sents, log)
    prods = products(proj)
    num = find_number(sents)                                 # 影片裡提到的最高金額，封面上可以改
    st.update(frames=frames, titles=titles, layout=layout, products=prods, num=num, time=time.strftime("%Y-%m-%d %H:%M"))
    order = (["depth", "split"] + (["poster"] if prods else []) + (["bignum"] if num else []) + (["tagp"] if num and prods else []) + (["shelf"] if len(prods) >= 3 else [])
             + ["headline", "doc"] + (["prints"] if prods else []) + ["search", "cinema", "note"] + (["inspect"] if prods else [])
             + (["price"] if num else []) + ["burst", "variety"])
    styles = {"burst": "yg", "drama": "red", "price": "yellow", "rank": "yg", "versus": "yellow", "circle": "yg", "variety": "yg", "classic": "yg"}
    variants = []
    combos = [(k % max(len(frames), 1), k % len(titles)) for k in range(len(order))] if frames else []
    for k, (fi, ti) in enumerate(combos):
        prog(0.55 + 0.42 * k / max(len(combos), 1), f"排版封面 {k + 1}/{len(combos)}（第一次去背會比較久）")
        spec = {"layout": layout, "frame": frames[fi]["file"], **titles[ti], "tpl": order[k], "style": styles.get(order[k], "yg"), "num": num,
                "product": prods[k % len(prods)]["path"] if prods else None,
                "more": [prods[(k + j) % len(prods)]["path"] for j in range(1, min(6, len(prods)))]}
        f = os.path.join(work, "covers", f"v{k + 1}.jpg")
        try:
            render(proj, spec, f)
            variants.append({"id": f"v{k + 1}", "spec": spec, "file": os.path.relpath(f, work), "time": time.time()})
        except Exception as e:  # noqa: BLE001
            log(f"排版失敗 v{k + 1}：{e!r}")
    st["variants"] = [v for v in load_state(proj).get("variants", []) if v["spec"].get("ai") or v["spec"].get("layout") == "bili"] + variants      # Claude 設計的和 B 站版留著
    save_state(proj, st)
    prog(1.0, f"完成：{len(variants)} 個封面")
    log(f"完成：畫面 {len(frames)}、標題 {len(titles)}、封面 {len(variants)}")
    return st


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run(sys.argv[1], lambda f, m: print(f"{int(f * 100):3d}% {m}", flush=True))
    print(json.dumps([v["file"] for v in r["variants"]], ensure_ascii=False))
