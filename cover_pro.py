"""封面版型（專業平面設計風）：實拍畫面不模糊、色塊平塗、字不加粗框、人物不加白邊。
每個版型一個函式 t_代號(X)，X 是 Ctx：畫布大小、實拍畫面、去背人物、商品、文字、配色。
新增版型：寫 t_代號，再到 NAMES 加名字。cover.TPLS 會自動帶入。
"""
import os
import re

NAMES = {"depth": "字在人後面", "split": "左字右圖", "poster": "單色海報", "bignum": "大數字海報", "tagp": "價格吊牌", "shelf": "商品陣列",
         "headline": "新聞標題", "search": "搜尋框", "prints": "相片散落", "cinema": "電影劇照", "doc": "紀錄片", "note": "便條紙", "inspect": "商品方框"}
# 底色, 字色, 強調色
PAL = {"cream": ("米白", (243, 237, 224), (22, 22, 22), (218, 42, 28)), "yellow": ("黃", (255, 211, 0), (20, 20, 20), (218, 34, 28)),
       "red": ("紅", (214, 36, 26), (255, 255, 255), (255, 221, 51)), "blue": ("藍", (20, 66, 200), (255, 255, 255), (255, 214, 0)),
       "green": ("綠", (10, 92, 66), (246, 240, 226), (255, 209, 51)), "orange": ("橘", (255, 104, 20), (20, 20, 20), (255, 255, 255)),
       "pink": ("粉", (255, 184, 200), (28, 20, 24), (214, 30, 60)), "black": ("黑", (18, 18, 20), (255, 255, 255), (255, 214, 0))}
DEF = {"depth": "yellow", "split": "yellow", "poster": "red", "bignum": "black", "tagp": "cream", "shelf": "blue", "headline": "red", "search": "cream",
       "prints": "green", "cinema": "black", "doc": "yellow", "note": "yellow", "inspect": "yellow"}
FONTS = {"sans": "NotoSansTC-Black.otf", "serif": "NotoSerifTC-Black.ttf", "hand": "Iansui-Regular.ttf", "num": "Anton-Regular.ttf"}
FONTS_SC = {"sans": "NotoSansSC-Black.ttf", "serif": "NotoSerifSC-Black.ttf", "hand": "MaShanZheng-Regular.ttf"}      # B 站封面：上面三種缺簡體字
NEED_NUM = ("bignum", "tagp")
NEED_PROD = ("poster", "tagp", "shelf", "inspect")
MANY = {"shelf": 6, "prints": 3}                              # 需要比較多商品的版型


def fnt(kind, px):
    import cover
    from PIL import ImageFont
    p = os.path.join(cover.BASE, "fonts", (getattr(cover.LOC, "sc", 0) and FONTS_SC.get(kind)) or FONTS[kind])
    return ImageFont.truetype(p, int(px)) if os.path.exists(p) else cover.font(int(px))


def T(text, px, col, kind="sans", max_w=None, track=0.0, max_h=None):
    """平塗的字，裁掉四周空白。track 是字距（字高的比例）"""
    from PIL import Image, ImageDraw
    import cover
    text = cover.loc(text) or " "
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    while True:
        f = fnt(kind, px)
        xs, x = [], 0.0
        for i, c in enumerate(text):                            # 數字和英文之間照字型原本的字距
            if i:
                x += f.getlength(text[i - 1] + c) - f.getlength(c) + px * track
            xs.append(x)
        w = xs[-1] + f.getlength(text[-1])
        if (not max_w or w <= max_w) and (not max_h or px * 1.0 <= max_h) or px < 24:
            break
        px *= .96
    m = Image.new("L", (int(w + px), int(px * 1.7)), 0)
    d, sw = ImageDraw.Draw(m), int(px * .024) if kind == "hand" else 0      # 手寫字加粗一點，縮圖才看得清楚
    for x, c in zip(xs, text):
        d.text((px * .4 + x, px * .1), c, font=f, fill=255, stroke_width=sw, stroke_fill=255)
    m = m.crop(m.getbbox() or (0, 0, 2, 2))
    im = Image.new("RGBA", m.size, tuple(col[:3]) + (0,))
    im.putalpha(m)
    del d0
    return im


def stack(ims, gap, align="l"):
    from PIL import Image
    ims = [i for i in ims if i is not None]
    W = max(i.width for i in ims)
    out = Image.new("RGBA", (W, sum(i.height for i in ims) + int(gap) * (len(ims) - 1)), (0, 0, 0, 0))
    y = 0
    for i in ims:
        out.alpha_composite(i, ({"l": 0, "c": (W - i.width) // 2, "r": W - i.width}[align], y))
        y += i.height + int(gap)
    return out


def drop(im, blur, dx=0, dy=0, a=110):
    """自然的影子（跟著形狀），不是發光也不是外框"""
    from PIL import Image, ImageFilter
    p = int(blur * 3 + max(abs(dx), abs(dy)))
    out = Image.new("RGBA", (im.width + 2 * p, im.height + 2 * p), (0, 0, 0, 0))
    al = Image.new("L", out.size, 0)
    al.paste(im.split()[3], (int(p + dx), int(p + dy)))
    k = 4
    s = al.resize((max(1, al.width // k), max(1, al.height // k))).filter(ImageFilter.GaussianBlur(blur / k)).resize(al.size)
    out.putalpha(s.point(lambda v: v * a // 255))
    out.alpha_composite(im, (p, p))
    return out


class Ctx:
    def __init__(s, tpl, W, H, raw, cut, face, prods, spec):
        import cover
        from PIL import Image
        s.W, s.H, s.long, s.raw, s.cut, s.face, s.prods, s.spec, s.C = W, H, W > H, raw, cut, face, prods, spec, cover
        s.U = min(W, H)
        s.main, s.top, s.tag, s.num = (re.sub(r"\s+", " ", spec.get(k) or "").strip() for k in ("main", "top", "tag", "num"))
        s.lines = cover.split_title(s.main) or [""]
        s.one = "".join(s.lines)
        _, s.bg, s.ink, s.acc = PAL.get(spec.get("pal") or DEF[tpl], PAL["cream"])
        s.im = Image.new("RGBA", (W, H), s.bg + (255,))

    # ---- 貼圖：at 是定位點在畫布的位置，anchor 是圖上的哪一點（0~1）
    def put(s, im, x, y, ax=.5, ay=.5):
        s.C.put(s.im, im, x + im.width * (.5 - ax), y + im.height * (.5 - ay), clamp=False)

    def rect(s, x0, y0, x1, y1, col, a=255):
        from PIL import Image
        x0, y0, x1, y1 = (int(round(v)) for v in (x0, y0, x1, y1))
        if x1 > x0 and y1 > y0:
            s.put(Image.new("RGBA", (x1 - x0, y1 - y0), tuple(col[:3]) + (a,)), x0, y0, 0, 0)

    def shot(s, w, h, at=(.5, .42), face_h=.3, dim=1.0):
        """實拍畫面裁成 w×h，臉放在 at、臉高約 face_h。回傳（畫面, 同位置的去背人物）"""
        from PIL import Image, ImageEnhance
        w, h = int(w), int(h)
        k = max(w / s.raw.width, h / s.raw.height)
        fx, fy, fh = s.face or (s.raw.width / 2, s.raw.height * .4, 0)
        if fh and face_h:
            k = min(max(k, face_h * h / fh), max(k, 1.9))
        x0 = min(max(fx * k - at[0] * w, 0), s.raw.width * k - w) / k
        y0 = min(max(fy * k - at[1] * h, 0), s.raw.height * k - h) / k
        box = (x0, y0, x0 + w / k, y0 + h / k)
        im = s.raw.resize((w, h), Image.LANCZOS, box=box)
        im = ImageEnhance.Color(ImageEnhance.Contrast(ImageEnhance.Brightness(im).enhance(1.1 * dim)).enhance(1.07)).enhance(1.06).convert("RGBA")
        c = None
        if s.cut is not None:
            c = s.cut.resize((w, h), Image.LANCZOS, box=box)
            rgb = im.copy()
            rgb.putalpha(c.split()[3])
            c = rgb
        return im, c

    def man(s, w, h, side=2.1):
        """去背人物，頭在上、裁到上半身，縮到放得進 w×h"""
        import cover
        if s.cut is None or not s.face:
            return None
        fx, fy, fh = s.face
        bb = s.cut.split()[3].point(lambda v: 255 if v > 60 else 0).getbbox()
        if not bb:
            return None
        b = (max(bb[0], int(fx - fh * side)), bb[1], min(bb[2], int(fx + fh * side)), min(bb[3], int(bb[1] + fh * 4.2)))
        from PIL import ImageEnhance
        im = s.cut.crop(b)
        a = im.split()[3]
        im = ImageEnhance.Contrast(ImageEnhance.Brightness(im.convert("RGB")).enhance(1.12)).enhance(1.05).convert("RGBA")
        im.putalpha(a)
        return cover.fit(im, w, h)

    def good(s, i, w, h, rot=0, shadow=True):
        from PIL import Image
        if i >= len(s.prods):
            return None
        im = s.C.fit(s.prods[i], w, h)
        if rot:
            im = im.rotate(rot, expand=True, resample=Image.BICUBIC)
        return drop(im, s.U * .018, s.U * .012, s.U * .02, 120) if shadow else im

    def title(s, px, col, kind="sans", max_w=None, gap=.12, align="l", track=-.02, cols=None, max_h=None):
        ims = [T(x, px, (cols or [col])[min(i, len(cols or [col]) - 1)], kind, max_w, track) for i, x in enumerate(s.lines)]
        out = stack(ims, px * gap, align)
        return s.C.fit(out, out.width, int(max_h)) if max_h and out.height > max_h else out

    def chip(s, px, x, y, bg=None, fg=None, ax=0, ay=0, text=None, kind="sans"):
        """方正的小標籤"""
        from PIL import Image
        t = s.tag if text is None else text
        if not t:
            return 0, 0
        g = T(t, px, fg or s.bg, kind)
        w, h = int(g.width + px * .9), int(px * 1.62)
        b = Image.new("RGBA", (w, h), tuple((bg or s.ink)[:3]) + (255,))
        b.alpha_composite(g, ((w - g.width) // 2, (h - g.height) // 2))
        s.put(b, x, y, ax, ay)
        return w, h


# ================================================================ 版型
def t_depth(X):                                              # 雜誌封面：大字在頭的兩邊，頭髮蓋住一點字
    W, H = X.W, X.H
    if not X.long:                                            # 直式：單色底，頭頂蓋住字的下緣
        t = X.title(W * .30, X.ink, "sans", W * .92, .10, "c", -.03, max_h=H * .27)
        X.put(t, W * .5, H * .075, .5, 0)
        m = X.man(W * 1.02, H * .64)
        if m:
            X.put(m, W * .5, max(H * .90, H * .075 + t.height * .93 + m.height), .5, 1)
        X.rect(0, H * .885, W, H, (14, 14, 14))
        if X.top:
            X.put(T(X.top, W * .068, (255, 255, 255), "sans", W * .92, .02), W * .5, H * .945, .5, .5)
        X.chip(W * .055, W * .5, H * .885, X.acc, (20, 20, 20) if sum(X.acc) > 420 else (255, 255, 255), .5, .5)
        return
    im, c = X.shot(W, H, (.5, .40), .36)
    X.im = im
    X.rect(0, 0, W, H, (0, 0, 0), 96)
    acc = X.bg if X.spec.get("pal") != "black" else (255, 255, 255)
    a, b = (X.lines + [""])[:2] if len(X.lines) > 1 else (X.one[:(len(X.one) + 1) // 2], X.one[(len(X.one) + 1) // 2:])
    ex = max(len(a), len(b))                              # 兩邊的字一樣大；字多的那邊排成兩行
    if ex > 4:
        half = lambda t: [t] if len(t) <= 3 else X.C.split_title(t) if len(t) > 4 else [t[:2], t[2:]]  # noqa: E731
        a, b = half(a), half(b)
    else:
        a, b = [a], [b]
    px = min([H * .34] + [H * .34 * W * .37 / T(q, H * .34, acc, "sans", None, -.03).width for q in a + b if q])
    for t, x, ax in ((a, W * .025, 0), (b, W * .975, 1)):
        if t[0]:
            X.put(stack([T(q, px, acc, "sans", None, -.03) for q in t], px * .12, "l" if ax == 0 else "r"), x, H * .44, ax, .5)
    if c is not None:
        X.im.alpha_composite(c)
    X.rect(0, H * .875, W, H, (14, 14, 14))
    if X.top:
        X.put(T(X.top, H * .068, (255, 255, 255), "sans", W * .70, .02), W * .025, H * .9375, 0, .5)
    X.chip(H * .05, W * .975, H * .9375, acc, (14, 14, 14), 1, .5)


def t_split(X):                                              # 左邊色塊大字，右邊清楚的實拍
    W, H = X.W, X.H
    if X.long:
        px = int(W * .50)
        im, _ = X.shot(W - px, H, (.5, .42), .38)
        X.put(im, px, 0, 0, 0)
        m, g = W * .035, X.good(0, W * .24, H * .50)
        X.chip(H * .052, m, H * .075)
        t = X.title(H * .29, X.ink, "sans", px - m * 1.7, .13, "l", -.03, max_h=H * .60)
        X.put(t, m, H * .52, 0, .5)
        X.rect(m, H * .855, m + W * .06, H * .868, X.acc)
        if X.top:
            X.put(T(X.top, H * .058, X.ink, "sans", px - m * 1.7), m, H * .925, 0, .5)
        if g:
            X.put(g, W * .99, H * 1.0, 1, 1)
    else:
        ph = int(H * .56)
        im, _ = X.shot(W, ph, (.5, .42), .38)
        X.put(im, 0, 0, 0, 0)
        m = W * .06
        g = X.good(0, W * .42, H * .26)
        if g:
            X.put(g, W * .99, ph + H * .02, 1, 1)
        X.chip(W * .058, m, ph, X.acc, X.bg if sum(X.acc) > 600 else (255, 255, 255), 0, .5)
        t = X.title(W * .25, X.ink, "sans", W - 2 * m, .13, "l", -.03, max_h=H * .27)
        X.put(t, m, H * .75, 0, .5)
        if X.top:
            X.put(T(X.top, W * .062, X.ink, "sans", W - 2 * m), m, H * .93, 0, .5)


def t_poster(X):                                             # 單一底色，一件商品，一句話
    W, H = X.W, X.H
    hero = X.good(0, W * .46, H * .93) if X.long else X.good(0, W * .86, H * .52)
    if hero is None:
        hero = X.man(W * .5, H * .95) if X.long else X.man(W * .95, H * .56)
    if X.long:
        m = W * .04
        room = max(W * .34, W * .775 - hero.width / 2 - m) if hero and X.prods else W * .62      # 商品很寬時標題縮一點，不要疊在一起
        t = X.title(H * .34, X.ink, "sans", min(W * .62, room), .12, "l", -.03, max_h=H * .66)
        X.put(t, m, H * .54, 0, .5)
        if X.top:
            X.put(T(X.top, H * .06, X.ink, "sans", W * .52), m, H * .10, 0, .5)
        X.rect(m, H * .15, W * .52, H * .156, X.ink)
        X.chip(H * .05, m, H * .925, X.acc, X.bg if sum(X.acc) > 600 and sum(X.bg) < 500 else (255, 255, 255) if sum(X.acc) < 420 else (20, 20, 20), 0, .5)
        if hero:
            X.put(hero, W * .795, H * (.52 if X.prods else 1.0), .5, .5 if X.prods else 1)
    else:
        if X.top:
            X.put(T(X.top, W * .066, X.ink, "sans", W * .88), W * .06, H * .05, 0, .5)
        X.rect(W * .06, H * .075, W * .94, H * .0785, X.ink)
        t = X.title(W * .30, X.ink, "sans", W * .88, .12, "l", -.03, max_h=H * .32)
        X.put(t, W * .06, H * .10, 0, 0)
        if hero:
            X.put(hero, W * .5, H * (.70 if X.prods else 1.0), .5, .5 if X.prods else 1)
        X.chip(W * .055, W * .06, H * .945, X.acc, (20, 20, 20) if sum(X.acc) > 420 else (255, 255, 255), 0, .5)


def _num(X):
    n = X.num or next((x for x in re.findall(r"[\d][\d,.]*[萬億]?[元塊]?", " ".join([X.main, X.top, X.tag])) if len(x) > 1), "")
    m = re.match(r"^(\D*)([\d][\d,.]*)(.*)$", n)
    if not m:
        return "", n or "?", ""
    a, d, b = m.groups()
    return (a, d, "" if a and b in ("元", "塊", "円") else b)


def t_bignum(X):                                             # 數字撐滿畫面，人站在前面
    W, H = X.W, X.H
    a, n, b = _num(X)
    if X.long:
        g = T(n, H * .80, X.acc, "num", W * .95, 0)
        u = T(a + b, H * .085, X.ink, "sans") if a + b else None
        X.put(g, W * .5, H * .40, .5, .5)
        m = X.man(W * .5, H * .88, 1.45)
        if m:
            X.put(m, W * .80, H * 1.0, .5, 1)
        p = X.good(0, W * .20, H * .42)
        X.rect(0, H * .80, W * .62, H, X.bg)
        if u:
            X.put(u, W * .03, H * .055, 0, .5)
        X.put(T(X.one, H * .155, X.ink, "sans", W * .575, -.02), W * .03, H * .885, 0, .5)
        if X.top:
            X.put(T(X.top, H * .046, X.acc, "sans", W * .5), W * .97, H * .055, 1, .5)
        if p and not m:
            X.put(p, W * .85, H * .62)
    else:
        X.put(T(n, W * .62, X.acc, "num", W * .94, 0), W * .5, H * .24, .5, .5)
        if a + b:
            X.put(T(a + b, W * .085, X.ink, "sans"), W * .05, H * .085, 0, .5)
        m = X.man(W * 1.0, H * .52)
        if m:
            X.put(m, W * .5, H * .80, .5, 1)
        X.rect(0, H * .77, W, H, X.bg)
        X.put(X.title(W * .21, X.ink, "sans", W * .92, .12, "l", -.02, max_h=H * .17), W * .04, H * .875, 0, .5)


def _tag(X, w, a, n, b):
    """紙吊牌：打洞、繩子、價格"""
    from PIL import Image, ImageDraw
    k = 2
    h = w * .56
    im = Image.new("RGBA", (int(w * k), int(h * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    W, H, c = im.width, im.height, h * k * .26
    d.polygon([(c, 0), (W, 0), (W, H), (c, H), (0, H - c), (0, c)], fill=(255, 253, 246, 255))
    d.line([(c * 1.55, H * .10), (W - H * .06, H * .10), (W - H * .06, H * .90), (c * 1.55, H * .90)], fill=X.acc + (255,), width=int(H * .012))
    r = H * .055
    d.ellipse((c * .72 - r, H / 2 - r, c * .72 + r, H / 2 + r), fill=(0, 0, 0, 0))
    d.ellipse((c * .72 - r, H / 2 - r, c * .72 + r, H / 2 + r), outline=(170, 160, 140, 255), width=int(H * .018))
    im = im.resize((int(w), int(h)), Image.LANCZOS)
    x0, cw = h * .42, w - h * .52
    g = T(n, h * .56, X.acc if sum(X.acc) < 480 else (214, 36, 26), "num", cw * .94)
    im.alpha_composite(g, (int(x0 + (cw - g.width) / 2), int(h * .60 - g.height / 2)))
    u = T((a + b) or "售價", h * .13, (40, 40, 40), "sans")
    im.alpha_composite(u, (int(x0 + (cw - u.width) / 2), int(h * .155)))
    return im


def t_tagp(X):                                               # 商品＋一張真的像吊牌的價格
    from PIL import Image, ImageDraw
    W, H = X.W, X.H
    g = X.good(0, W * .46, H * .92) if X.long else X.good(0, W * .8, H * .46)
    if g is None:
        g = X.man(W * .48, H * .96) if X.long else X.man(W * .9, H * .5)
    gx, gy = (W * .245, H * .5) if X.long else (W * .5, H * .53)
    if g:
        X.put(g, gx, gy)
    tg = _tag(X, W * .37 if X.long else W * .62, *_num(X)).rotate(-6, expand=True, resample=Image.BICUBIC)
    tx, ty = (W * .655, H * .30) if X.long else (W * .62, H * .72)
    d = ImageDraw.Draw(X.im)
    x0, y0 = tx - tg.width * .41, ty - tg.height * .13
    q = [(x0 + (gx - x0) * t * .72, y0 + (gy * .72 - y0) * t - X.U * .10 * 4 * t * (1 - t)) for t in [i / 24 for i in range(25)]]
    d.line(q, fill=(120, 96, 66, 255), width=int(X.U * .006), joint="curve")
    X.put(drop(tg, X.U * .014, X.U * .008, X.U * .014, 100), tx, ty)
    if X.long:
        t = X.title(H * .21, X.ink, "sans", W * .52, .12, "l", -.03, max_h=H * .34)
        X.put(t, W * .455, H * .74, 0, .5)
        if X.top:
            X.put(T(X.top, H * .05, X.ink, "sans", W * .50), W * .455, H * .955, 0, .5)
    else:
        t = X.title(W * .22, X.ink, "sans", W * .9, .12, "l", -.03, max_h=H * .22)
        X.put(t, W * .05, H * .05, 0, 0)
        if X.top:
            X.put(T(X.top, W * .06, X.ink, "sans", W * .9), W * .05, H * .95, 0, .5)


def t_shelf(X):                                              # 商品一格一格排好
    W, H = X.W, X.H
    n = len(X.prods)
    tone = [tuple(int(v + (255 - v) * k) for v in X.bg) if sum(X.bg) < 640 else tuple(int(v * (1 - k * .6)) for v in X.bg) for k in (.14, .30)]
    if X.long:
        cols, rows, x0, y0, x1, y1 = (3, 2, W * .40, 0, W, H) if n > 4 else (2, 2, W * .46, 0, W, H) if n == 4 else (max(n, 1), 1, W * .40, 0, W, H)
    else:
        cols, rows, x0, y0, x1, y1 = (2, 3, 0, H * .33, W, H) if n > 4 else (2, 2, 0, H * .36, W, H) if n == 4 else (1, max(n, 1), 0, H * .33, W, H)
    cw, ch = (x1 - x0) / cols, (y1 - y0) / rows
    for r in range(rows):
        for c in range(cols):
            i = r * cols + c
            X.rect(x0 + c * cw, y0 + r * ch, x0 + (c + 1) * cw, y0 + (r + 1) * ch, tone[(r + c) % 2])
            g = X.good(i, cw * .88, ch * .88)
            if g:
                X.put(g, x0 + (c + .5) * cw, y0 + (r + .52) * ch)
                X.put(T(str(i + 1), X.U * .07, X.acc, "num"), x0 + c * cw + X.U * .022, y0 + r * ch + X.U * .022, 0, 0)
    if X.long:
        m = W * .028
        w = x0 - 2 * m
        X.chip(H * .046, m, H * .07, X.acc, X.bg if sum(X.acc) > 420 else (255, 255, 255))
        t = X.title(H * .24, X.ink, "sans", w, .14, "l", -.03, max_h=H * .56)
        X.put(t, m, H * .5, 0, .5)
        if X.top:
            half = X.C.split_title(X.top) if len(X.top) > 10 else [X.top]
            X.put(stack([T(q, H * .052, X.ink, "sans", w) for q in half], H * .022), m, H * .94, 0, 1)
    else:
        t = X.title(W * .21, X.ink, "sans", W * .9, .12, "l", -.03, max_h=H * .20)
        X.put(t, W * .05, H * .055, 0, 0)
        if X.top:
            X.put(T(X.top, W * .058, X.ink, "sans", W * .9), W * .05, y0 - H * .03, 0, .5)


def t_headline(X):                                           # 新聞畫面：清楚的實拍＋下方標題列
    W, H = X.W, X.H
    im, _ = X.shot(W, H, (.5, .36) if X.long else (.5, .36), .40 if X.long else .27)
    X.im = im
    c = X.bg if X.spec.get("pal") not in ("cream", None) else (200, 22, 24)
    fg = X.ink if X.spec.get("pal") not in ("cream", None) else (255, 255, 255)
    if X.long:
        y0, bh = H * .705, H * .205
        X.rect(W * .03, y0, W * .97, y0 + bh, (252, 252, 250))
        X.rect(W * .03, y0, W * .044, y0 + bh, c)
        X.put(T(X.one, H * .165, (16, 16, 16), "serif", W * .88, -.01), W * .066, y0 + bh / 2, 0, .5)
        X.rect(W * .03, y0 + bh, W * .97, y0 + bh + H * .078, c)
        if X.top:
            X.put(T(X.top, H * .046, fg, "sans", W * .88, .01), W * .066, y0 + bh + H * .039, 0, .5)
        X.chip(H * .05, W * .03, y0, (16, 16, 16), (255, 255, 255), 0, 1)
        g = X.good(0, W * .24, H * .58)
        if g:
            X.put(g, W * .975, y0 + H * .03, 1, 1)
    else:
        t = X.title(W * .20, (16, 16, 16), "serif", W * .84, .14, "l", -.01)
        bh = t.height + H * .05
        y0 = H * .90 - bh
        X.rect(W * .04, y0, W * .96, y0 + bh, (252, 252, 250))
        X.rect(W * .04, y0, W * .065, y0 + bh, c)
        X.put(t, W * .10, y0 + bh / 2, 0, .5)
        X.rect(W * .04, y0 + bh, W * .96, y0 + bh + H * .045, c)
        if X.top:
            X.put(T(X.top, W * .052, fg, "sans", W * .84), W * .10, y0 + bh + H * .0225, 0, .5)
        X.chip(W * .055, W * .04, y0, (16, 16, 16), (255, 255, 255), 0, 1)


def t_search(X):                                             # 一條搜尋框，把標題當成搜尋的字
    from PIL import Image, ImageDraw
    W, H = X.W, X.H
    im, c = X.shot(W, H, (.5, .30) if X.long else (.5, .40), .36 if X.long else .24)
    X.im = im
    bw, bh = (W * .84, H * .155) if X.long else (W * .92, H * .095)
    k, sug = 2, [q for q in (X.top, X.tag) if q]
    rh = bh * .62
    tot = bh + (rh * len(sug) + bh * .16 if sug else 0)
    x0, y0 = (W - bw) / 2, H * (.95 if X.long else .84) - tot
    L = Image.new("RGBA", (int(bw * k), int(tot * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    d.rounded_rectangle((0, 0, L.width - 1, L.height - 1), radius=int(bh * k * .30), fill=(255, 255, 255, 255))
    r, cx, cy = bh * k * .17, bh * k * .52, bh * k * .47
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(110, 114, 122, 255), width=int(bh * k * .05))
    d.line((cx + r * .75, cy + r * .75, cx + r * 1.75, cy + r * 1.75), fill=(110, 114, 122, 255), width=int(bh * k * .06))
    if sug:
        d.line((bh * k * .3, bh * k, L.width - bh * k * .3, bh * k), fill=(222, 224, 228, 255), width=int(k * 3))
    L = L.resize((int(bw), int(tot)), Image.LANCZOS)
    t = T(X.one, bh * .66, (18, 18, 20), "sans", bw - bh * 1.5, -.01)
    L.alpha_composite(t, (int(bh * .92), int(bh * .5 - t.height / 2)))
    cu = Image.new("RGBA", (max(4, int(bh * .03)), int(bh * .62)), (40, 110, 240, 255))
    L.alpha_composite(cu, (int(min(bh * .92 + t.width + bh * .07, bw - bh * .3)), int(bh * .19)))
    for i, q in enumerate(sug):
        g = T(q, rh * .50, (84, 88, 96), "sans", bw - bh * 1.5)
        L.alpha_composite(g, (int(bh * .92), int(bh * 1.08 + rh * (i + .5) - g.height / 2)))
    X.put(drop(L, X.U * .02, 0, X.U * .01, 130), W / 2, y0 + tot / 2)
    g = X.good(0, W * .22, H * .46)
    if g and X.long:
        X.put(g, W * .97, y0 + H * .02, 1, 1)


def _print(X, im, w, h, rot):
    """一張沖洗出來的相片：白邊、薄薄的影子"""
    from PIL import Image
    b = int(min(w, h) * .055)
    p = Image.new("RGBA", (int(w), int(h)), (252, 250, 245, 255))
    q = im.resize((int(w - 2 * b), int(h - b - b * 2.6)), Image.LANCZOS).convert("RGBA")
    p.paste(q, (b, b))
    p = p.rotate(rot, expand=True, resample=Image.BICUBIC)
    return drop(p, X.U * .012, X.U * .006, X.U * .012, 120)


def _tile(X, i, w, h, col):
    from PIL import Image
    t = Image.new("RGBA", (int(w), int(h)), tuple(col) + (255,))
    g = X.good(i, w * .86, h * .9)
    if g:
        X.C.put(t, g, w / 2, h * .52, clamp=False)
    return t


def t_prints(X):                                             # 桌上散著幾張相片，手寫標題
    W, H = X.W, X.H
    tone = [(236, 226, 206), (214, 226, 232), (240, 214, 206)]
    if X.long:
        w, h = W * .43, H * .74
        im, _ = X.shot(w * .89, h * .80, (.5, .42), .42)
        for i, (x, y, r, ww, hh) in enumerate(((.875, .30, 9, .22, .50), (.90, .74, -7, .20, .46), (.47, .24, 8, .17, .38))):
            if i < len(X.prods):
                X.put(_print(X, _tile(X, i, W * ww * .89, H * hh * .8, tone[i]), W * ww, H * hh, r), W * x, H * y)
        X.put(_print(X, im, w, h, -3), W * .665, H * .53)
        t = X.title(H * .25, X.ink, "hand", W * .42, .16, "l", 0, max_h=H * .56)
        X.put(t, W * .03, H * .54, 0, .5)
        X.rect(W * .03, H * .54 + t.height / 2 + H * .035, W * .03 + min(t.width, W * .36), H * .54 + t.height / 2 + H * .047, X.acc)
        if X.top:
            X.put(T(X.top, H * .055, X.ink, "hand", W * .33), W * .03, H * .12, 0, .5)
    else:
        w, h = W * .80, H * .47
        im, _ = X.shot(w * .89, h * .82, (.5, .42), .40)
        for i, (x, y, r) in enumerate(((.24, .80, -8), (.76, .82, 7))):
            if i < len(X.prods):
                X.put(_print(X, _tile(X, i, W * .4, H * .2, tone[i]), W * .45, H * .26, r), W * x, H * y)
        X.put(_print(X, im, w, h, 2.5), W * .5, H * .50)
        t = X.title(W * .22, X.ink, "hand", W * .9, .14, "c", 0, max_h=H * .19)
        X.put(t, W * .5, H * .05, .5, 0)


def t_cinema(X):                                             # 電影劇照：黑邊、明體、字距拉開
    from PIL import ImageEnhance
    W, H = X.W, X.H
    bar = H * .115 if X.long else H * .10
    im, _ = X.shot(W, H - 2 * bar if X.long else H * .70, (.5, .40), .42 if X.long else .28)
    im = ImageEnhance.Contrast(ImageEnhance.Color(im.convert("RGB")).enhance(.72)).enhance(1.12).convert("RGBA")
    X.rect(0, 0, W, H, (8, 8, 9))
    X.put(im, 0, bar, 0, 0)
    if X.long:
        X.im.alpha_composite(X.C.shade(W, H, (0, int(H * .45), W, int(H - bar)), 0, 190))
        X.put(T(X.one, H * .185, (255, 255, 255), "serif", W * .90, .08), W * .5, H * .755)
        if X.top:
            X.put(T(X.top, H * .044, (226, 222, 212), "serif", W * .8, .22), W * .5, H - bar * .5)
        if X.tag:
            X.put(T(X.tag, H * .040, (226, 222, 212), "serif", W * .5, .30), W * .5, bar * .5)
    else:
        X.im.alpha_composite(X.C.shade(W, H, (0, int(H * .55), W, int(H * .80)), 0, 255, color=(8, 8, 9)))
        X.put(X.title(W * .21, (255, 255, 255), "serif", W * .9, .18, "c", .06, max_h=H * .20), W * .5, H * .80)
        if X.top:
            X.put(T(X.top, W * .046, (226, 222, 212), "serif", W * .84, .12), W * .5, H * .935)
        if X.tag:
            X.put(T(X.tag, W * .046, (226, 222, 212), "serif", W * .8, .3), W * .5, bar * .5)


def t_doc(X):                                                # 紀錄片：明體標題靠左，細線，安靜
    W, H = X.W, X.H
    im, c = X.shot(W, H, (.72, .42) if X.long else (.5, .34), .46 if X.long else .26, .92)
    X.im = im
    ac = X.bg if sum(X.bg) > 330 and X.spec.get("pal") != "cream" else X.acc if sum(X.acc) > 330 else (255, 214, 0)
    if X.long:
        X.im.alpha_composite(X.C.shade(W, H, (0, 0, int(W * .72), H), 235, 0, True, (10, 10, 12)))
        m = W * .045
        t = X.title(H * .235, (255, 255, 255), "serif", W * .55, .20, "l", 0, [(255, 255, 255), ac], max_h=H * .58)
        X.put(t, m, H * .53, 0, .5)
        y = H * .53 - t.height / 2
        X.rect(m, y - H * .062, m + W * .045, y - H * .054, ac)
        if X.top:
            X.put(T(X.top, H * .054, (255, 255, 255), "serif", W * .5, .04), m, y - H * .115, 0, .5)
        if X.tag:
            X.put(T(X.tag, H * .048, ac, "serif", W * .4, .10), m, H * .53 + t.height / 2 + H * .095, 0, .5)
    else:
        X.im.alpha_composite(X.C.shade(W, H, (0, int(H * .46), W, H), 0, 245, color=(10, 10, 12)))
        t = X.title(W * .215, (255, 255, 255), "serif", W * .88, .18, "l", 0, [(255, 255, 255), ac], max_h=H * .22)
        X.put(t, W * .06, H * .90, 0, 1)
        if X.top:
            X.put(T(X.top, W * .06, (255, 255, 255), "serif", W * .88, .02), W * .06, H * .90 - t.height - H * .035, 0, .5)


def t_note(X):                                               # 便條紙貼在畫面上，手寫字
    from PIL import Image
    W, H = X.W, X.H
    im, _ = X.shot(W, H, (.74, .42) if X.long else (.5, .30), .46 if X.long else .25)
    X.im = im
    col = X.bg if X.spec.get("pal") not in ("black", "blue", "green", "red") else (255, 224, 92)
    ink = (28, 26, 24)
    nw, nh = (W * .47, H * .80) if X.long else (W * .84, H * .40)
    p = Image.new("RGBA", (int(nw), int(nh)), col + (255,))
    fold = Image.new("RGBA", (int(nw), int(nh * .10)), (0, 0, 0, 12))
    p.alpha_composite(fold, (0, 0))
    t = X.title(X.U * (.26 if X.long else .23), ink, "hand", nw * .86, .20, "l", 0, max_h=nh * .56)
    C = X.C
    C.put(p, t, nw * .07 + t.width / 2, nh * .54, clamp=False)
    if X.top:
        g = T(X.top, X.U * .055, ink, "hand", nw * .86)
        C.put(p, g, nw * .07 + g.width / 2, nh * .175, clamp=False)
    ul = Image.new("RGBA", (int(min(t.width, nw * .6)), int(X.U * .012)), (214, 36, 26, 255))
    C.put(p, ul, nw * .07 + ul.width / 2, nh * .54 + t.height / 2 + X.U * .04, clamp=False)
    if X.tag:
        g = T(X.tag, X.U * .05, (214, 36, 26), "hand", nw * .6)
        C.put(p, g, nw * .93 - g.width / 2, nh * .92, clamp=False)
    r = -3.2 if X.long else 2.4
    q = drop(p.rotate(r, expand=True, resample=Image.BICUBIC), X.U * .016, X.U * .008, X.U * .018, 130)
    cx, cy = (W * .285, H * .52) if X.long else (W * .5, H * .755)
    X.put(q, cx, cy)
    tape = Image.new("RGBA", (int(nw * .26), int(X.U * .062)), (244, 238, 220, 205)).rotate(r + 4, expand=True, resample=Image.BICUBIC)
    X.put(tape, cx, cy - nh * .5)


def t_inspect(X):                                            # 清楚實拍＋方框放大商品
    from PIL import Image
    W, H = X.W, X.H
    im, _ = X.shot(W, H, (.27, .38) if X.long else (.5, .30), .42 if X.long else .25)
    X.im = im
    bw, bh = (W * .36, H * .70) if X.long else (W * .56, H * .30)
    x0, y0 = (W * .61, H * .06) if X.long else (W * .40, H * .42)
    b = int(X.U * .011)
    box = Image.new("RGBA", (int(bw), int(bh)), (255, 255, 255, 255))
    box.paste(_tile(X, 0, bw - 2 * b, bh - 2 * b, X.bg), (b, b))
    X.put(drop(box, X.U * .014, 0, X.U * .01, 120), x0 + bw / 2, y0 + bh / 2)
    X.chip(X.U * .048, x0 + b * 2, y0 + b * 2, (255, 255, 255), (16, 16, 16))
    px, y = (H * .150, H * .965) if X.long else (W * .17, H * .955)
    rows = [q for q in X.lines if q]
    if X.long and len(X.one) <= 10:
        rows, px = [X.one], H * .175
    for i, q in enumerate(reversed(rows)):                   # 每行一條白底黑字
        g = T(q, px, (16, 16, 16), "sans", W * .90, -.02)
        w, h = g.width + px * .5, px * 1.26
        X.rect(W * .03, y - h, W * .03 + w, y, (255, 255, 255))
        X.put(g, W * .03 + px * .25, y - h / 2, 0, .5)
        y -= h + px * .06
    if X.top:
        g = T(X.top, X.U * .052, (255, 255, 255), "sans", W * .56)
        h = X.U * .088
        X.rect(W * .03, y - h, W * .03 + g.width + X.U * .05, y, (214, 36, 26))
        X.put(g, W * .03 + X.U * .025, y - h / 2, 0, .5)


def face_of(raw, cut):
    """臉的中心和高度（用原圖座標）；找不到臉就用去背人物的頭頂估"""
    import cover
    import numpy as np
    al = np.array(cut.split()[3]) if cut is not None else None
    fs = cover.faces(raw)
    if al is not None:
        fs = [f for f in fs if al[min(al.shape[0] - 1, f[1] + f[3] // 2), min(al.shape[1] - 1, f[0] + f[2] // 2)] > 128]
    if fs:
        x, y, w, h = fs[0]
        return x + w / 2, y + h / 2, h
    if al is None:
        return None
    ys = np.where((al > 128).any(1))[0]
    if not len(ys):
        return None
    y0, mh = ys[0], ys[-1] - ys[0]
    xs = np.where((al[y0:y0 + max(2, mh // 6)] > 128).any(0))[0]
    h = max(40, len(xs) * 1.1)
    return float(xs.mean()), y0 + h * .55, h


def render(tpl, W, H, raw, cut, prods, spec):
    X = Ctx(tpl, W, H, raw, cut, face_of(raw, cut), prods, spec)
    globals()["t_" + tpl](X)
    return X.im
