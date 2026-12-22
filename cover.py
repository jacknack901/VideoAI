"""VideoAI 自動封面：挑表情最好的畫面 → 人物去背加白邊 → 商品圖 → 大標題（黃綠漸層黑邊）。
全部在本機跑：OpenCV 找臉、rembg 去背、本機 AI（Ollama）想標題和挑畫面；沒有 AI 也能用。

python cover.py <job.json>            自動產生幾個版本到 work/covers/
"""
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import assets as AS  # noqa: E402

FF = shutil.which("ffmpeg") or "ffmpeg"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FONT_CANDIDATES = [os.path.join(BASE, "fonts", "NotoSansTC-Black.otf"),
                   r"C:\Windows\Fonts\msjhbd.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"]
STYLES = {"yg": "黃綠漸層", "yellow": "亮黃", "white": "白字", "red": "紅白"}
SIZES = {"long": (1920, 1080), "short": (1080, 1920)}
EXPORT = {"long": (1280, 720), "short": (1080, 1920)}

TITLE_PROMPT = """你是台灣 YouTube 頻道的封面標題專家。依照影片逐字稿，寫 4 組「封面標題」。
風格參考（學語氣跟長度，不要照抄內容）：
- 標籤「模人開箱」／上標「Logitech G RS50賽車模擬方向盤!!」／主標「偷買賽車老闆娘氣炸！」
- 標籤「老喬跟你拼了」／上標「LEGO 21375 傳奇哥吉拉!!」／主標「到底還會不會組樂高?!」
- 上標「騙Joeman要拍片」／主標「結果全公司翹班！」
- 上標「四年花了多少錢」／主標「電動車心得結果是」／標籤「電池衰退了?」
- 上標「讓員工體驗」／主標「20萬的商務艙」
規則：主標 5～9 個字，要有衝突、好奇或情緒（驚訝、誇張、反差），句尾可用！或?!；
上標寫主題或商品名（最多 16 字）；標籤 2～6 字，可留空。用台灣繁體中文，不要 emoji。
影片標題：{title}
逐字稿（節錄）：
{text}
只輸出 JSON：[{{"tag": "", "top": "", "main": ""}}, ...]"""

PICK_PROMPT = """這 {n} 張是同一支 YouTube 影片的截圖（依序編號 1～{n}）。
請選出最適合當影片封面的 3 張：人物表情最誇張生動（驚訝、大笑、張嘴）、眼睛睜開、臉清楚不模糊、沒有被手或東西擋住。
只輸出 JSON：{{"best": [編號, 編號, 編號]}}"""


# ---------------------------------------------------------------- helpers
def font(size):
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


def grab(src, t, out, width=1920):
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{max(0, t):.2f}", "-i", src, "-frames:v", "1",
                    "-vf", f"scale='min({width},iw)':-2", "-q:v", "2", out], capture_output=True, creationflags=NOWIN)
    return os.path.exists(out)


def pick_frames(proj, sents, log, progress, n_cand=48):
    from PIL import Image
    work = os.path.join(proj, "work")
    d = os.path.join(work, "covers", "frames")
    os.makedirs(d, exist_ok=True)
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    # candidate moments: middle of kept sentences, spread over the whole video
    step = max(1, len(sents) // n_cand)
    moments = [(s["c"], (s["s"] + s["e"]) / 2) for s in sents[::step]][:n_cand]
    cands = []
    for i, (c, t) in enumerate(moments):
        progress(0.05 + 0.35 * i / max(len(moments), 1), f"找表情最好的畫面 {i + 1}/{len(moments)}")
        px = os.path.join(work, f"proxy_c{c}.mp4")
        src = px if os.path.exists(px) else source_for(clips, c, work)[0]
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
    if len(picked) > 3 and AS.vlm_ok():
        progress(0.42, "看圖 AI 挑選最生動的表情…")
        try:
            j = AS.first_json(AS.ask_vision(PICK_PROMPT.format(n=len(picked)), [p["small"] for p in picked]))
            best = [int(re.sub(r"\D", "", str(v))) - 1 for v in (j or {}).get("best", []) if re.sub(r"\D", "", str(v))]
            best = [b for b in dict.fromkeys(best) if 0 <= b < len(picked)]
            if best:
                picked = [picked[b] for b in best] + [p for k, p in enumerate(picked) if k not in best]
                log(f"看圖 AI 選了：{[b + 1 for b in best]}")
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


# ---------------------------------------------------------------- 2) titles
def clean(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip("「」\"'")
    return s[:n]


def make_titles(job, sents, log):
    title = job.get("title") or ""
    out = []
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
                    "gold": ((255, 252, 240), (210, 170, 100)), "cyan": ((235, 255, 255), (40, 200, 255))}.get(style, ((255, 246, 0), (110, 235, 40)))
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


def render(proj, spec, out_path):
    """spec: {layout, frame(file rel. to work), tag, top, main, style, product(path|None)}"""
    from PIL import Image
    work = os.path.join(proj, "work")
    layout = spec.get("layout", "long")
    W, H = SIZES[layout]
    frame = Image.open(os.path.join(work, spec["frame"])).convert("RGB")
    key = os.path.splitext(os.path.basename(spec["frame"]))[0]
    canvas = background(frame, W, H)
    person = person_crop(frame, work, key, layout)
    prod = None
    if spec.get("product") and os.path.exists(spec["product"]):
        try:
            prod = product_cut(spec["product"], work)
        except Exception:  # noqa: BLE001
            prod = None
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
    main, top, tag = spec.get("main", ""), spec.get("top", ""), spec.get("tag", "")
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
        lines = [main] if len(main) <= 5 else [main[:math.ceil(len(main) / 2)], main[math.ceil(len(main) / 2):]]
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
    out = os.path.join(proj, "output")
    os.makedirs(out, exist_ok=True)
    layout = spec.get("layout", "long")
    title = re.sub(r'[\\/:*?"<>|]+', "_", job.get("title") or "封面")
    name = f"封面_{'長影音' if layout == 'long' else '短影音'}_{title}.jpg"
    im = Image.open(src_img).convert("RGB").resize(EXPORT[layout], Image.LANCZOS)
    p = os.path.join(out, name)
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
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"frames": [], "titles": [], "variants": []}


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
    out = [a for a in cache.values() if a.get("type") == "image" and a.get("kind") in ("product", "art") and os.path.exists(a["path"])]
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
    layout = job.get("type") or ("short" if (clips[0].get("h") or 0) > (clips[0].get("w") or 0) else "long")
    st = load_state(proj)
    frames = pick_frames(proj, sents, log, prog)
    prog(0.5, "本機 AI 想封面標題…")
    titles = make_titles(job, sents, log)
    prods = products(proj)
    st.update(frames=frames, titles=titles, layout=layout, products=prods, time=time.strftime("%Y-%m-%d %H:%M"))
    styles = ["yg", "yellow", "yg", "white"]
    variants = []
    combos = [(k % max(len(frames), 1), k % len(titles)) for k in range(4)] if frames else []
    for k, (fi, ti) in enumerate(combos):
        prog(0.55 + 0.42 * k / max(len(combos), 1), f"排版封面 {k + 1}/{len(combos)}（第一次去背會比較久）")
        spec = {"layout": layout, "frame": frames[fi]["file"], **titles[ti], "style": styles[k],
                "product": prods[k % len(prods)]["path"] if prods and k != 3 else None}
        f = os.path.join(work, "covers", f"v{k + 1}.jpg")
        try:
            render(proj, spec, f)
            variants.append({"id": f"v{k + 1}", "spec": spec, "file": os.path.relpath(f, work), "time": time.time()})
        except Exception as e:  # noqa: BLE001
            log(f"排版失敗 v{k + 1}：{e!r}")
    st["variants"] = variants
    save_state(proj, st)
    prog(1.0, f"完成：{len(variants)} 個封面")
    log(f"完成：畫面 {len(frames)}、標題 {len(titles)}、封面 {len(variants)}")
    return st


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run(sys.argv[1], lambda f, m: print(f"{int(f * 100):3d}% {m}", flush=True))
    print(json.dumps([v["file"] for v in r["variants"]], ensure_ascii=False))
