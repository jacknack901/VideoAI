"""調色：每種風格都算成一份 33 格的色彩表（LUT）。預覽（editor/fx.js 的 WebGL）和輸出（finish.py 的 lut3d）用同一份，看到什麼就輸出什麼。
新增風格：在 LOOKS 加一行。PACK 是別人調好的色彩表。使用者自己的 .cube 放在素材庫的 LUT 資料夾，代號是 u:檔名。
每種風格的參數（都可省略）：
  ev 曝光  con 對比  sat 飽和  vib 只加強淡的顏色  temp 色溫（正的偏暖）  tint 正的偏洋紅
  hi 亮部  sh 暗部  fade 黑色變淺  roll 白色變柔  st、ht 暗部和亮部染色 (r,g,b)  bw 黑白  skin 保護膚色的程度
  hue [(中心角度, 範圍, 轉幾度, 飽和倍率, 亮度倍率)]  指定顏色單獨調（0 紅 60 黃 120 綠 180 青 240 藍 300 洋紅）
"""
import os
import re
import subprocess

import numpy as np

N = 33
CATS = [("daily", "日常"), ("shop", "商品開箱"), ("face", "人像"), ("cine", "電影"), ("retro", "復古"), ("film", "底片"), ("movie", "電影大片"), ("insta", "拍立得"), ("bw", "黑白")]
# 代號: (名稱, 分類, 說明, 參數)
LOOKS = {
    "none": ("原本顏色", "", "", {}),
    "clean": ("明亮乾淨", "daily", "室內、講話", dict(ev=.16, con=.06, sat=1.06, vib=.12, sh=.12)),
    "fresh": ("清新透亮", "daily", "白天、戶外", dict(ev=.14, con=.03, temp=-.12, vib=.22, sh=.18, hue=[(120, 50, 8, 1.05, 1.04), (220, 50, -6, 1.12, 1.03)])),
    "warm": ("溫暖質感", "daily", "居家、美食", dict(ev=.05, con=.06, temp=.26, vib=.12, ht=(.02, .008, -.02))),
    "cool": ("冷調俐落", "daily", "科技、室內", dict(con=.12, temp=-.26, sat=.96, st=(-.012, 0, .02), skin=.5)),
    "sun": ("午後陽光", "daily", "外景、旅遊", dict(ev=.08, con=.08, temp=.2, vib=.2, hi=-.12, ht=(.035, .015, -.03), hue=[(110, 50, -10, .95, 1)])),
    "dark": ("暗場提亮", "daily", "畫面太暗時", dict(ev=.34, sh=.34, hi=-.16, con=.04, vib=.1)),
    "toy": ("公仔鮮豔", "shop", "公仔、玩具", dict(con=.1, vib=.42, sat=1.05, sh=.06, skin=.6)),
    "crisp": ("商品白淨", "shop", "白底、桌拍", dict(ev=.2, con=.12, temp=-.06, sat=1.02, vib=.12, hi=.14, skin=.4)),
    "candy": ("糖果繽紛", "shop", "可愛、娃娃", dict(ev=.14, con=.02, vib=.45, sh=.2, fade=.02, hue=[(330, 50, 4, 1.12, 1.03), (190, 50, 0, 1.1, 1.03)], skin=.6)),
    "gold": ("精品質感", "shop", "高價、收藏品", dict(ev=-.04, con=.2, sat=.92, temp=.1, sh=-.1, ht=(.03, .015, -.02), st=(.004, 0, -.004), hue=[(45, 35, 0, 1.18, 1.03)])),
    "metal": ("金屬冷光", "shop", "模型、3C", dict(con=.22, sat=.82, temp=-.14, hi=.1, st=(-.012, 0, .018), skin=.4)),
    "cream": ("奶油肌", "face", "近距離講話", dict(ev=.14, con=-.04, sat=.95, sh=.18, hi=-.08, fade=.015, ht=(.02, .008, -.004), hue=[(28, 28, 3, .88, 1.05)])),
    "rosy": ("粉嫩好氣色", "face", "臉色偏黃時", dict(ev=.1, con=0, tint=.12, sh=.12, vib=.08, hue=[(38, 26, -9, .92, 1.04), (120, 60, 0, .88, 1)])),
    "pure": ("日系淡雅", "face", "自然光、生活", dict(ev=.2, con=-.12, sat=.86, temp=-.06, sh=.24, fade=.035, st=(0, .006, .012), hue=[(120, 60, 12, .85, 1.05)])),
    "tan": ("健康膚色", "face", "外景、活力", dict(con=.12, temp=.14, vib=.14, hue=[(28, 28, -2, 1.1, .97)])),
    "film": ("電影感", "cine", "開場、故事", dict(con=.2, sat=.9, fade=.018, roll=.03, st=(-.02, .002, .025), ht=(.03, .01, -.025), skin=.5)),
    "teal": ("青橙大片", "cine", "外景、動作", dict(con=.2, sat=.98, st=(-.045, .008, .045), ht=(.045, .012, -.04), hue=[(200, 70, -10, 1.05, .97)], skin=.6)),
    "noir": ("深夜霓虹", "cine", "夜景、遊戲", dict(ev=-.06, con=.24, vib=.22, st=(.012, -.018, .05), ht=(.02, -.008, .02), hue=[(300, 60, 0, 1.18, 1.03), (190, 50, 0, 1.15, 1.02)], skin=.6)),
    "moody": ("低調沉穩", "cine", "嚴肅話題", dict(ev=-.14, con=.14, sat=.74, hi=-.14, fade=.015, st=(-.006, .004, .012))),
    "gray": ("高級灰", "cine", "訪談、質感", dict(con=.06, sat=.68, sh=.08, hi=-.06, fade=.02, temp=-.05, skin=.5)),
    "kodak": ("暖色底片", "retro", "回憶、旅行", dict(ev=.04, con=.12, temp=.16, sat=.96, fade=.03, roll=.04, st=(.01, .006, -.004), ht=(.03, .014, -.035), hue=[(110, 50, -16, .82, .97)])),
    "fuji": ("綠調底片", "retro", "街拍、日常", dict(ev=.05, con=.08, sat=.9, tint=-.08, fade=.03, st=(-.008, .012, .012), hue=[(110, 60, 12, .92, 1.02)], skin=.5)),
    "polar": ("拍立得", "retro", "可愛、回顧", dict(ev=.12, con=-.06, sat=.86, fade=.07, roll=.05, st=(.012, .006, .028), ht=(.02, .014, -.02))),
    "hk": ("港風", "retro", "復古、懷舊", dict(con=.16, temp=.1, vib=.2, fade=.03, st=(-.02, .018, .008), ht=(.04, .012, -.035), hue=[(0, 35, 0, 1.18, 1)], skin=.3)),
    "vhs": ("九〇年代", "retro", "老遊戲、童年", dict(ev=.04, con=-.04, sat=.82, tint=.08, fade=.06, roll=.07, st=(.02, -.004, .03), ht=(.01, .012, -.012))),
    "mono": ("經典黑白", "bw", "回憶、對比", dict(bw=1, con=.16)),
    "mono2": ("柔和黑白", "bw", "人像、安靜", dict(bw=1, ev=.08, con=-.04, fade=.05, roll=.03)),
}
# 別人調好的色彩表，照順序放在 fx\\looks.bin（33 格、uint8、[b][g][r]，zlib 壓縮）。來源和授權寫在 fx\\LICENSES.txt（CC BY-SA 4.0）
PACK = {
    "f_p400": ("暖膚人像", "film", "講話、人像都好看", "Portra 400"),
    "f_p160": ("自然人像", "film", "膚色最自然", "Portra 160 NC"),
    "f_p160v": ("紅潤人像", "film", "氣色好", "Portra 160 VC"),
    "f_p400u": ("鮮明人像", "film", "人和商品都要漂亮", "Portra 400 UC"),
    "f_p800": ("濃暖人像", "film", "室內燈光", "Portra 800"),
    "f_160c": ("淡雅日系", "film", "柔和、乾淨", "Fuji 160C"),
    "f_400h": ("清新日系", "film", "白天、生活", "Fuji 400H"),
    "f_800z": ("柔光膚色", "film", "近距離講話", "Fuji 800Z"),
    "f_s400": ("街拍", "film", "對比俐落", "Superia 400"),
    "f_s800": ("街拍青影", "film", "暗部帶青色", "Superia 800"),
    "f_s1600": ("夜拍底片", "film", "暗的場景", "Superia 1600"),
    "f_reala": ("透亮粉嫩", "film", "臉色偏黃時", "Reala 100"),
    "f_sensia": ("白淨通透", "film", "商品、桌拍", "Sensia 100"),
    "f_velvia": ("濃豔風景", "film", "外景、公仔", "Velvia 50"),
    "f_provia": ("沉穩寫實", "film", "訪談", "Provia 400F"),
    "f_ektar": ("細緻柔彩", "film", "旅行、日常", "Ektar 100"),
    "f_k64": ("經典濃郁", "film", "老雜誌的顏色", "Kodachrome 64"),
    "f_k25": ("雜誌冷白", "film", "時尚、乾淨", "Kodachrome 25"),
    "f_k200": ("柔粉復古", "film", "回憶", "Kodachrome 200"),
    "f_ec200": ("金屬暗調", "film", "車、模型、3C", "Elite Color 200"),
    "f_vista": ("高反差鮮明", "film", "開箱、活動", "Agfa Vista 200"),
    "f_precisa": ("清冷歐風", "film", "豪宅、建築", "Agfa Precisa 100"),
    "f_e100": ("冷調淨白", "film", "科技、室內", "Ektachrome 100"),
    "m_to": ("好萊塢青橙", "movie", "預告片的顏色", "TealOrange"),
    "m_to1": ("青橙濃郁", "movie", "外景、動作", "TealOrange1"),
    "m_to3": ("青橙淡色", "movie", "不想太重時", "TealOrange3"),
    "m_warm": ("濃烈暖調", "movie", "熱鬧、開箱", "CrispWarm"),
    "m_winter": ("冬日冷白", "movie", "冷、俐落", "CrispWinter"),
    "m_drop": ("柔霧暖灰", "movie", "安靜的故事", "DropBlues"),
    "m_smoke": ("煙燻棕", "movie", "復古、男性", "Smokey"),
    "m_candle": ("燭光", "movie", "晚餐、室內", "CandleLight"),
    "m_bleach": ("銀灰戰爭片", "movie", "嚴肅、硬派", "BleachBypass2"),
    "m_bleach4": ("褪色高反差", "movie", "紀錄片", "BleachBypass4"),
    "m_bleak": ("末日灰綠", "movie", "懸疑", "FuturisticBleak1"),
    "m_horror": ("驚悚藍綠", "movie", "恐怖、緊張", "HorrorBlue"),
    "m_sunset": ("魔幻夕陽", "movie", "轉場、氣氛", "LateSunset"),
    "m_fog": ("夜霧", "movie", "夜景、低落", "FoggyNight"),
    "m_moon": ("月光", "movie", "白天變晚上", "Moonlight"),
    "m_soft": ("柔紫夢境", "movie", "回想", "SoftWarming"),
    "m_fall": ("秋色", "movie", "戶外、溫暖", "FallColors"),
    "m_spring": ("明亮春日", "movie", "清爽、有精神", "Bright Spring Breeze"),
    "m_sun1": ("日落前一刻", "movie", "質感、精品", "Perfect Sunset 01"),
    "m_sun5": ("日落金紅", "movie", "濃一點的夕陽", "Perfect Sunset 05"),
    "i_fp": ("拍立得原色", "insta", "乾淨、可愛", "FP-100c"),
    "i_fpc": ("拍立得冷白", "insta", "日系、文青", "FP-100c Cool"),
    "i_669": ("拍立得墨綠", "insta", "老照片", "Polaroid 669"),
    "i_690": ("拍立得粉紅", "insta", "可愛、娃娃", "Polaroid 690"),
    "i_690w": ("拍立得暖棕", "insta", "懷舊", "Polaroid 690 Warm"),
    "i_680": ("拍立得奶油", "insta", "溫柔", "PX-680 Cold"),
    "i_70": ("拍立得焦糖", "insta", "復古、童年", "PX-70 Warm"),
    "i_tz": ("過期底片", "insta", "故障、回憶", "Time Zero"),
    "b_hp5": ("街頭黑白", "bw", "故事、紀實", "Ilford HP5"),
    "b_trix": ("新聞黑白", "bw", "對比強", "Tri-X 400"),
    "b_delta": ("細膩黑白", "bw", "人像", "Delta 100"),
    "b_acros": ("深邃黑白", "bw", "精品、質感", "Neopan Acros 100"),
}
LOOKS.update({k: (n, c, d + "・" + src, {"pack": i}) for i, (k, (n, c, d, src)) in enumerate(PACK.items())})
_PK = []


def pack(i):
    if not _PK:
        import zlib
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fx", "looks.bin"), "rb") as f:
            _PK.append(np.frombuffer(zlib.decompress(f.read()), np.uint8).reshape(-1, 33, 33, 33, 3))
    return _PK[0][i].astype(np.float32) / 255


ADJ = {"amt": 100, "ev": 0, "con": 0, "sat": 0, "temp": 0, "tint": 0, "hi": 0, "sh": 0}          # 微調，都是 -100~100（amt 是風格強度 0~100）
ADJ_ZH = {"amt": "風格強度", "ev": "亮度", "con": "對比", "sat": "鮮豔", "temp": "色溫", "tint": "色調", "hi": "亮部", "sh": "暗部"}
W = np.array([.2126, .7152, .0722], np.float32)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def grade(c, ev=0, con=0, sat=1, vib=0, temp=0, tint=0, hi=0, sh=0, fade=0, roll=0, st=(0, 0, 0), ht=(0, 0, 0), bw=0, skin=0, hue=()):
    """c：(…,3) 的 0~1 顏色"""
    src = c = np.asarray(c, np.float32)
    lin = c ** 2.2
    g = np.array([1 + .32 * temp + .1 * tint, 1 - .02 * abs(temp) - .16 * tint, 1 - .36 * temp + .1 * tint], np.float32)
    lin = lin * (g / (g * W).sum()) * 2 ** ev
    lin = np.where(lin > .75, .75 + .25 * np.tanh((lin - .75) / .25) * 1.0, lin)              # 太亮的慢慢收，不要死白
    c = np.clip(lin, 0, 1) ** (1 / 2.2)
    Y = (c * W).sum(-1, keepdims=True)
    n = Y + .5 * sh * Y * (1 - Y) ** 3 * 1.6 + .5 * hi * Y ** 3 * (1 - Y) * 1.6               # 暗部、亮部
    if con:
        k = 1 + 2.2 * con
        s = lambda x: np.where(x < .5, .5 * np.clip(2 * x, 0, 1) ** k, 1 - .5 * np.clip(2 - 2 * x, 0, 1) ** k)  # noqa: E731
        m = .46
        n = s(np.clip(n + .5 - m, 0, 1)) - (.5 - m) * (1 - np.abs(2 * n - 1)) if con > 0 else m + (n - m) * (1 + .8 * con)
    c = np.clip(c * (np.clip(n, 0, 1) / np.maximum(Y, 1e-4)), 0, 1.6)
    Y = (c * W).sum(-1, keepdims=True)
    if hue is not None and len(hue):
        mx, mn = c.max(-1), c.min(-1)
        d = np.maximum(mx - mn, 1e-5)
        r, g_, b = c[..., 0], c[..., 1], c[..., 2]
        h = np.where(mx == r, ((g_ - b) / d) % 6, np.where(mx == g_, (b - r) / d + 2, (r - g_) / d + 4)) * 60
        for h0, wd, turn, s_, l_ in hue:
            q = np.abs((h - h0 + 180) % 360 - 180)
            w = ((1 - smooth(wd * .4, wd, q)) * np.clip(d * 5, 0, 1))[..., None]
            a = np.deg2rad(turn) * w[..., 0]
            cs, sn, k = np.cos(a)[..., None], np.sin(a)[..., None], 1 / 3
            v = c - Y
            ax = np.stack([v[..., 2] - v[..., 1], v[..., 0] - v[..., 2], v[..., 1] - v[..., 0]], -1) / np.sqrt(3)
            v = v * cs + ax * sn + v.sum(-1, keepdims=True) * k * (1 - cs)
            c = Y * (1 + (l_ - 1) * w) + v * (1 + (s_ - 1) * w)
            Y = (c * W).sum(-1, keepdims=True)
    ch = np.abs(c - Y).max(-1, keepdims=True)
    c = Y + (c - Y) * sat * (1 + vib * np.clip(1 - ch * 2.2, 0, 1))
    if bw:
        c = np.repeat(np.clip((c * np.array([.36, .52, .12], np.float32)).sum(-1, keepdims=True), 0, 1), 3, -1)
    Y = np.clip((c * W).sum(-1, keepdims=True), 0, 1)
    c = c + np.array(st, np.float32) * (1 - Y) ** 2 * np.clip(Y * 6, .25, 1) + np.array(ht, np.float32) * Y ** 1.5 * np.clip((1 - Y) * 6, .3, 1)
    c = np.clip(c, 0, 1) * (1 - fade - roll) + fade
    if skin:                                                    # 膚色不要被染得太誇張
        r, g_, b = src[..., 0], src[..., 1], src[..., 2]
        y = (src * W).sum(-1)
        cr, cb = r - y, b - y
        w = np.exp(-(((cr - .11) / .08) ** 2 + ((cb + .11) / .09) ** 2)) * smooth(.12, .3, y) * skin
        Yn, Yo = (c * W).sum(-1, keepdims=True), y[..., None]
        c = c + ((src - Yo) * 1.03 + Yn - c) * w[..., None]
    return np.clip(c, 0, 1)


def user_dir():
    import studio as ST
    return os.path.join(ST.library_root(), "LUT")


def user_luts():
    d = user_dir()
    try:
        return {"u:" + f[:-5]: f[:-5] for f in sorted(os.listdir(d)) if f.lower().endswith(".cube")}
    except OSError:
        return {}


_CU = {}


def cube(path):
    """讀 .cube → (n, 表)。表的順序是 [b][g][r]"""
    k = (path, os.path.getmtime(path))
    if k not in _CU:
        n, lo, hi, v = 0, [0, 0, 0], [1, 1, 1], []
        for ln in open(path, encoding="utf-8", errors="replace"):
            q = ln.split()
            if not q or q[0][0] == "#":
                continue
            if q[0] == "LUT_3D_SIZE":
                n = int(q[1])
            elif q[0] == "LUT_1D_SIZE":
                raise ValueError("這是一維的 LUT，請換成 3D LUT（.cube）")
            elif q[0] == "DOMAIN_MIN":
                lo = [float(x) for x in q[1:4]]
            elif q[0] == "DOMAIN_MAX":
                hi = [float(x) for x in q[1:4]]
            elif re.match(r"[-+.\d]", q[0]) and len(q) >= 3:
                v.append([float(x) for x in q[:3]])
        if not 2 <= n <= 129 or len(v) != n ** 3:
            raise ValueError("這個 .cube 檔讀不懂，請換一個 3D LUT")
        _CU.clear()
        _CU[k] = (n, np.array(v, np.float32).reshape(n, n, n, 3), lo, hi)
    return _CU[k]


def sample(tab, c):
    """三線性內插。tab [b][g][r]"""
    n = tab.shape[0]
    p = np.clip(c, 0, 1) * (n - 1)
    i = np.minimum(p.astype(int), n - 2)
    f = p - i
    out = 0
    for b in (0, 1):
        for g in (0, 1):
            for r in (0, 1):
                w = (f[..., 0] if r else 1 - f[..., 0]) * (f[..., 1] if g else 1 - f[..., 1]) * (f[..., 2] if b else 1 - f[..., 2])
                out = out + tab[i[..., 2] + b, i[..., 1] + g, i[..., 0] + r] * w[..., None]
    return out


def adj_of(a):
    a = a if isinstance(a, dict) else {}
    out = {}
    for k, d in ADJ.items():
        try:
            out[k] = max(0 if k == "amt" else -100, min(100, int(round(float(a.get(k, d))))))
        except (TypeError, ValueError):
            out[k] = d
    return out


def apply(c, look, adj):
    """先微調（把畫面調正），再套風格"""
    a = adj_of(adj)
    if any(a[k] for k in a if k != "amt"):
        x = {k: a[k] / 100 for k in a}
        c = grade(c, ev=x["ev"] * .9, con=x["con"] * .4, sat=1 + x["sat"] * (.7 if x["sat"] > 0 else 1), temp=x["temp"] * .7, tint=x["tint"] * .6, hi=x["hi"] * .8, sh=x["sh"] * .8)
    if look.startswith("u:"):
        p = os.path.join(user_dir(), os.path.basename(look[2:]) + ".cube")
        if not os.path.isfile(p):
            return c
        _, t, lo, hi = cube(p)
        d = np.clip(sample(t, (c - np.array(lo, np.float32)) / (np.array(hi, np.float32) - np.array(lo, np.float32))), 0, 1)
    elif look in LOOKS and look != "none":
        q = LOOKS[look][3]
        d = sample(pack(q["pack"]), c) if "pack" in q else grade(c, **strong(q))
    else:
        return c
    return c + (d - c) * (a["amt"] / 100)


def strong(p):
    """LOOKS 裡寫的是溫和的數字，這裡統一加強，風格之間才看得出差別（不夠或太多，使用者用「風格強度」調）"""
    q = dict(p)
    for k, m in (("temp", 1.7), ("tint", 1.6), ("con", 1.3), ("fade", 1.7), ("roll", 1.4), ("vib", 1.3)):
        if k in q:
            q[k] = q[k] * m
    if "sat" in q:
        q["sat"] = 1 + (q["sat"] - 1) * (1.7 if q["sat"] < 1 else 1.4)
    for k in ("st", "ht"):
        if k in q:
            q[k] = tuple(x * 2.1 for x in q[k])
    if "hue" in q:
        q["hue"] = [(h, w, t * 1.7, 1 + (s - 1) * 1.6, 1 + (v - 1) * 1.4) for h, w, t, s, v in q["hue"]]
    return q


def table(look, adj, n=N):
    g = np.linspace(0, 1, n, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    return np.clip(apply(np.stack([r, gg, b], -1), look, adj), 0, 1)


def active(look, adj):
    a = adj_of(adj)
    return look not in ("", "none") and a["amt"] > 0 or any(a[k] for k in a if k != "amt")


def write_cube(path, look, adj):
    t = table(look, adj).reshape(-1, 3)
    with open(path, "w", encoding="ascii") as f:
        f.write(f"LUT_3D_SIZE {N}\n" + "\n".join("%.5f %.5f %.5f" % tuple(x) for x in t) + "\n")


def lut_filter(path):
    """ffmpeg 濾鏡：固定用 bt709 換算，跟瀏覽器一樣"""
    p = path.replace("\\", "/").replace(":", "\\:").replace("'", "'\\\\\\''")
    # 16 位元這條路 FFmpeg 有 AVX2，CPU 只要三分之一；但記憶體要多搬一倍。核心多的電腦卡在記憶體，用 8 位元反而快（i7-13700K、DDR4-2400 實測 61 比 46 格）
    fmt = "gbrp" if (os.cpu_count() or 4) >= 16 else "gbrp16le"
    return f"scale=in_color_matrix=bt709:out_range=pc,format={fmt},lut3d=file='{p}':interp=tetrahedral,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"


# ------------------------------------------------------------------ 推薦：看畫面的亮度、色偏、鮮豔度
def look_at(video, times):
    """抽幾張畫面 → 統計"""
    import studio as ST
    px = []
    for t in times:
        r = subprocess.run([ST.FF, "-v", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=96:96,scale=in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-"],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        if len(r) == 96 * 96 * 3:
            px.append(np.frombuffer(r, np.uint8).reshape(-1, 3))
    if not px:
        raise ValueError("讀不到畫面")
    c = np.concatenate(px).astype(np.float32) / 255
    Y = (c * W).sum(-1)
    s = c.max(-1) - c.min(-1)
    mid = (Y > .2) & (Y < .92)
    q = mid & (s < np.percentile(s[mid], 35) if mid.any() else mid)          # 最接近灰的部分，用來看色偏
    gr = c[q].mean(0) if q.sum() > 200 else c.mean(0)
    return {"y": float(np.median(Y)), "lo": float(np.percentile(Y, 3)), "hi": float(np.percentile(Y, 97)), "sat": float(s[mid].mean()) if mid.any() else 0.0,
            "warm": float((gr[0] - gr[2]) / gr.mean()), "green": float((gr[1] - (gr[0] + gr[2]) / 2) / gr.mean())}


def fix(m):
    """自動校正：把曝光、對比、色偏拉回正常。色偏只修一半，留住現場的感覺"""
    c = lambda v, a: int(round(max(-a, min(a, v))))  # noqa: E731
    ev = np.log2((.46 / max(.08, m["y"])) ** 2.2) if m["y"] < .4 or m["y"] > .62 else 0
    if ev > 0:
        ev = min(ev, max(0.0, np.log2((.97 / max(.3, m["hi"])) ** 2.2) + .35))
    rng = m["hi"] - m["lo"]
    return adj_of({"ev": c(ev * .6 / .9 * 100, 45), "con": c((.8 - rng) * 90, 30) if rng < .72 else 0, "sat": c((.2 - m["sat"]) * 180, 25) if m["sat"] < .16 else c((.36 - m["sat"]) * 80, 20) if m["sat"] > .42 else 0,
                   "temp": c(-m["warm"] * 100, 35) if abs(m["warm"]) > .06 else 0, "tint": c(m["green"] * 160, 30) if abs(m["green"]) > .035 else 0,
                   "sh": c((.05 - m["lo"]) * 300 + 10, 25) if m["lo"] < .03 and m["y"] < .42 else 0, "hi": 0})


def suggest(m, text="", face=True):
    """→ [{look, why}]，最適合的排前面。不用 AI，也不花用量"""
    al = {}

    def add(k, v, why):
        if k not in al or al[k][0] < v:
            al[k] = (v, why)
    if m["y"] < .34:
        add("dark", 10, "畫面偏暗")
    if m["warm"] > .16:
        add("fresh", 8, "燈光偏黃，換成清爽的白")
        add("rosy", 7.5 if face else 2, "燈光偏黃，臉色會比較好")
    if m["warm"] < -.08:
        add("warm", 8, "畫面偏冷")
    if m["hi"] - m["lo"] < .66:
        add("crisp", 6.5, "畫面有點灰，加強對比")
    if m["sat"] < .14:
        add("toy", 6, "顏色偏淡")
    if re.search(r"公仔|一番賞|玩具|模型|景品|扭蛋|盲盒|娃娃|開箱|手辦|鋼彈", text):
        add("toy", 7.8, "公仔和商品的顏色會更跳")
        add("gold", 6.2, "講高價收藏品，比較有質感")
    if re.search(r"豪宅|旅|景點|海|山|外景|散步", text):
        add("sun", 7, "外景看起來更有陽光")
        add("f_precisa", 6.5, "建築和外景，乾淨的歐風")
        add("m_to", 6, "外景的大片感")
    if re.search(r"吃|餐|美食|料理|咖啡", text):
        add("warm", 7, "食物看起來更好吃")
    if face:
        add("f_p400", 7.2, "人像底片，膚色好看")
        add("cream", 6.8, "近距離講話，皮膚比較柔和")
    add("clean", 6, "講話影片最不會出錯")
    add("m_sun1", 4, "想要一點故事感")
    return [{"look": k, "why": v[1]} for k, v in sorted(al.items(), key=lambda x: -x[1][0])[:6]]
