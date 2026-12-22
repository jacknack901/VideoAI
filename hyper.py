"""動畫範本（HyperFrames）：填幾個字就有一段透明背景的動畫，疊在影片上。預覽在瀏覽器即時播放，正式輸出由 HyperFrames 在本機算圖。
不用 Claude、不用上網。make(kind, 參數, 秒數, 輸出檔)
"""
import html
import json
import os
import shutil
import subprocess
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(BASE, "hf_templates")
COLORS = {"yellow": "黃", "red": "紅", "blue": "藍", "green": "綠", "pink": "粉", "white": "白"}
# 名稱, 設計尺寸, 預設秒數, 欄位(代號, 說明, 範例), 橫式位置, 直式位置（左上角 x、y 和寬度，佔畫面比例）
T = {
    "title": ("大標題", (1600, 520), 3.0, [("text", "主標題", "最貴一番賞"), ("sub", "副標題", "一抽要多少錢？")], (.1, .28, .8), (.03, .3, .94)),
    "lower": ("名稱條", (1100, 270), 4.0, [("text", "名稱", "你的名字"), ("sub", "說明", "頻道名稱")], (.04, .66, .42), (.04, .6, .8)),
    "price": ("價格跳動", (1100, 520), 3.5, [("label", "上方小字", "二手價"), ("value", "數字", "日幣36,500元"), ("note", "下方小字", "約台幣7,500元")], (.55, .1, .42), (.08, .13, .84)),
    "rank": ("排名", (1200, 600), 3.0, [("rank", "名次", "第3名"), ("text", "名稱", "鎧之巨人"), ("note", "補充", "A賞")], (.2, .16, .6), (.05, .15, .9)),
    "bars": ("長條比較", (1500, 860), 5.0, [("text", "標題", "一抽價格比較"), ("rows", "項目:數值（分號隔開）", "一般:750;高價:1,300;最貴:2,200")], (.12, .08, .76), (.03, .14, .94)),
    "list": ("重點條列", (1200, 820), 5.0, [("text", "標題", "三個重點"), ("rows", "內容（分號隔開）", "先看店家;再看剩幾抽;最後看賞別")], (.5, .08, .47), (.05, .14, .9)),
    "vs": ("左右對決", (1700, 560), 4.0, [("left", "左邊", "正版"), ("lnote", "左邊補充", "750元"), ("right", "右邊", "盜版"), ("rnote", "右邊補充", "200元")], (.08, .2, .84), (.02, .2, .96)),
    "badge": ("爆炸標籤", (620, 620), 3.0, [("text", "大字", "A賞"), ("sub", "小字", "中獎！")], (.7, .08, .26), (.52, .14, .44)),
    "cta": ("訂閱按鈕", (1100, 260), 3.5, [("text", "文字", "喜歡就訂閱"), ("btn", "按鈕", "訂閱")], (.3, .66, .4), (.08, .58, .84)),
    "bubble": ("留言框", (1210, 340), 4.0, [("name", "誰說的", "網友"), ("text", "內容", "這個到底值不值得抽？")], (.04, .1, .5), (.04, .14, .92)),
    "count": ("倒數", (500, 500), 3.0, [("from", "從幾開始", "3")], (.38, .24, .24), (.28, .3, .44)),
    "confetti": ("彩帶慶祝", (1920, 1080), 3.5, [("text", "中間大字", "中獎啦！")], (0, 0, 1), (0, .3, 1)),
    "circle": ("手繪圈圈", (700, 560), 3.0, [("text", "下方文字", "看這裡")], (.36, .24, .28), (.25, .3, .5)),
    "shake": ("震撼大字", (1600, 600), 2.5, [("text", "文字", "太扯了吧")], (.12, .24, .76), (.01, .28, .98)),
    "type": ("打字機", (1400, 300), 3.5, [("text", "文字", "結果沒想到")], (.18, .62, .64), (.04, .3, .92)),
    "wave": ("彈跳字", (1500, 380), 3.0, [("text", "文字", "恭喜中獎")], (.16, .3, .68), (.03, .3, .94)),
    "marker": ("螢光筆畫線", (1400, 300), 3.0, [("text", "文字", "這點很重要")], (.2, .6, .6), (.04, .3, .92)),
    "neon": ("霓虹燈", (1400, 440), 3.0, [("text", "文字", "限定販售")], (.2, .28, .6), (.05, .28, .9)),
    "glitch": ("故障閃爍", (1400, 400), 2.5, [("text", "文字", "出事了")], (.16, .3, .68), (.03, .3, .94)),
    "flip": ("翻牌揭曉", (720, 740), 3.5, [("text", "答案", "A賞"), ("sub", "小字", "鎧之巨人")], (.36, .14, .28), (.24, .22, .52)),
    "ticket": ("撕票券揭曉", (1000, 470), 3.5, [("text", "答案", "最後賞"), ("sub", "小字", "恭喜抽中")], (.27, .24, .46), (.06, .26, .88)),
    "stamp": ("蓋章", (1100, 510), 2.5, [("text", "文字", "絕版")], (.55, .1, .36), (.16, .2, .68)),
    "what": ("滿頭問號", (900, 590), 2.8, [("text", "文字", "蛤？怎麼可能")], (.32, .14, .36), (.14, .2, .72)),
    "chat": ("聊天對話", (1100, 440), 4.0, [("left", "對方說", "你抽到什麼？"), ("right", "你說", "又是H賞")], (.04, .1, .44), (.05, .16, .9)),
    "news": ("快訊跑馬燈", (1800, 270), 5.0, [("sub", "左邊標籤", "快訊"), ("text", "標題", "一番賞再漲價"), ("note", "跑馬燈", "一抽突破千元大關")], (.03, .74, .94), (.02, .6, .96)),
    "progress": ("進度條", (1300, 280), 3.5, [("text", "名稱", "剩餘籤數"), ("value", "百分比", "35%")], (.2, .64, .6), (.05, .3, .9)),
    "arrow": ("箭頭指著", (800, 530), 3.0, [("text", "文字", "就是這個")], (.36, .12, .28), (.24, .2, .52)),
}


def catalog():
    return {"colors": COLORS, "items": [{"kind": k, "name": n, "size": s, "dur": d, "fields": [{"k": a, "label": b, "eg": c} for a, b, c in f],
                                         "box": h, "vbox": v} for k, (n, s, d, f, h, v) in T.items()]}


def clean(kind, p):
    if kind not in T:
        raise ValueError(f"沒有這個動畫：{kind}")
    out = {a: str(p.get(a, "") or "")[:200] for a, _, _ in T[kind][3]}
    out["color"] = p.get("color") if p.get("color") in COLORS else "yellow"
    if not any(v.strip() for k, v in out.items() if k != "color"):
        raise ValueError("還沒有填文字")
    return out


def page(kind, p, sec, k=1.0, live=False, base="", still=False):
    """live=True：瀏覽器預覽（自己循環播放）；False：給 HyperFrames 算圖"""
    w, h = T[kind][1]
    W, H = round(w * k / 2) * 2, round(h * k / 2) * 2
    data = json.dumps({"kind": kind, "p": p, "D": sec, "size": [w, h], "k": k}, ensure_ascii=False).replace("</", "<\\/")
    tail = ("const fitWin=()=>{const s=Math.min(innerWidth/A.size[0],innerHeight/A.size[1]);document.getElementById('fit').style.transform=`scale(${s})`;"
            "const r=document.getElementById('root').style;r.width=A.size[0]*s+'px';r.height=A.size[1]*s+'px';};fitWin();addEventListener('resize',fitWin);"
            + ("const rest=()=>{tl.pause();tl.time(Math.max(.6,Math.min(A.D-.35,A.D*.72)));};document.fonts.ready.then(rest);addEventListener('message',e=>{if(e.data==='play')tl.repeat(-1).repeatDelay(.4).play(0);else rest();});" if still else "tl.repeat(-1).repeatDelay(.5).play(0);")
            if live else "window.__timelines=window.__timelines||{};window.__timelines['vai']=tl;")
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>{html.escape(T[kind][0])}</title>
<link rel="stylesheet" href="{base}anim.css"><script src="{base}gsap.min.js"></script><script src="{base}anim.js"></script></head>
<body style="width:{W}px;height:{H}px"><div id="root" data-composition-id="vai" data-start="0" data-duration="{sec}" data-width="{W}" data-height="{H}" style="width:{W}px;height:{H}px">
<div id="fit" class="clip" data-start="0" data-duration="{sec}" data-track-index="1"></div></div>
<script>const A={data};const tl=vaiBuild(A.kind,A.p,A.D,A.size,A.k);{tail}</script></body></html>"""


def render(cmd, kind, p, sec, out, k=1.0, fps=30, log=None):
    """cmd：hyperframes 的執行方式（ai_tools 給的）。輸出透明 WebM。"""
    p = clean(kind, p)
    sec = max(1.0, min(20.0, float(sec)))
    d = tempfile.mkdtemp(prefix="vai_hf_")
    try:
        for f in ("anim.css", "anim.js", "gsap.min.js"):
            shutil.copy(os.path.join(TDIR, f), d)
        shutil.copy(os.path.join(BASE, "fonts", "MantouSans-Regular.ttf"), d)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(page(kind, p, sec, k))
        tmp = os.path.join(d, "out.webm")
        env = {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_SKIP_SKILLS": "1", **(cmd.get("env") or {})}
        r = subprocess.run([*cmd["argv"], "render", d, "--format", "webm", "-o", tmp, "--fps", str(fps), "--quality", "standard", "--quiet"],
                           cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if log:
            log(r.stdout[-2000:] + r.stderr[-2000:])
        if r.returncode or not os.path.exists(tmp) or os.path.getsize(tmp) < 500:
            raise RuntimeError("動畫輸出失敗：" + ((r.stderr or r.stdout).strip()[-300:] or "沒有產生檔案"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.move(tmp, out)
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)
