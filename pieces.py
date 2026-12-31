"""最後合成分成幾段同時做，再無損接起來（finish.py 用）。4K 60 格時濾鏡是一條線在跑，CPU 和顯示卡都閒著，分段才用得滿。
只在片段的接點切，每段剛好幾格先算好，所以跟一次做完的結果一樣。任何一段失敗，finish.py 會改回一次做完。"""
import os
import re
import subprocess
import threading
import time

import onejob
import studio as ST

LAB = r"(?:\[[^\[\]]+\])+"


def free_gb():
    """現在還有多少記憶體可以用"""
    try:
        if os.name == "nt":
            import ctypes as C

            class M(C.Structure):
                _fields_ = [("n", C.c_ulong), ("load", C.c_ulong)] + [(k, C.c_ulonglong) for k in ("total", "avail", "a", "b", "c", "d", "e")]
            m = M()
            m.n = C.sizeof(M)
            C.windll.kernel32.GlobalMemoryStatusEx(C.byref(m))
            return m.avail / 1e9
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e9
    except (OSError, AttributeError, ValueError):
        return 4.0


_CPU = [None]


def load():
    """電腦現在多忙，查哪裡慢用：CPU（其中系統核心占多少）、剩多少記憶體、顯示卡"""
    s = ""
    try:
        if os.name == "nt":
            import ctypes as C
            t = [C.c_ulonglong() for _ in "123"]
            C.windll.kernel32.GetSystemTimes(*[C.byref(x) for x in t])
            t = [x.value for x in t]
            if _CPU[0]:
                i, k, u = [a - b for a, b in zip(t, _CPU[0])]
                s = f"CPU {100 * (k + u - i) / max(1, k + u):.0f}%（系統 {100 * (k - i) / max(1, k + u):.0f}%）"
            _CPU[0] = t
        g = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,utilization.encoder,utilization.decoder,memory.free", "--format=csv,noheader"], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10).stdout.strip()
        return f"{s} 記憶體剩 {free_gb():.1f}GB 顯示卡 運算、編碼、解碼、剩：{g}"
    except (OSError, AttributeError, subprocess.SubprocessError):
        return s


def count(frames, fps, W, H, hw):
    """要分幾段。每段至少 8 秒；記憶體或處理器不夠就少分"""
    if os.environ.get("VIDEOAI_PIECES"):
        return int(os.environ["VIDEOAI_PIECES"])
    n = os.cpu_count() or 4
    k = {"nvenc": 4 if n >= 16 else 3 if n >= 12 else 2 if n >= 6 else 1}.get(hw, 2 if n >= 16 else 1)
    if os.environ.get("VIDEOAI_CALM"):
        k = min(k, 2)
    return max(1, min(k, int(frames / fps / 8), int(free_gb() / (.6 + W * H * 2.9e-7))))


def chains(fc):
    """每個濾鏡 → [(輸入的標籤, 中間, 輸出的標籤)]。引號裡的分號不算"""
    out = []
    for s in re.findall(r"(?:'[^']*'|[^;'])+", ";".join(fc)):
        a, z = re.match(LAB, s), re.search(LAB + r"$", s)
        i, o = a.group(0) if a else "", z.group(0) if z else ""
        out.append((re.findall(r"\[([^\]]+)\]", i), s[len(i):len(s) - len(o)], re.findall(r"\[([^\]]+)\]", o)))
    return out


def prune(ch, inputs, target):
    """只留 target 用得到的濾鏡和輸入檔 → (輸入參數, 濾鏡字串)"""
    want, keep = {target}, []
    for i, m, o in reversed(ch):                              # 後面的只會用到前面的
        if want & set(o):
            keep.append((i, m, o))
            want |= set(i)
    keep.reverse()
    files, cur = [], []
    for a in inputs:
        cur.append(a)
        if len(cur) > 1 and cur[-2] == "-i":
            files.append(cur)
            cur = []
    used = sorted({int(x.split(":")[0]) for i, _, _ in keep for x in i if re.fullmatch(r"\d+:[va]", x)})
    new = {k: n for n, k in enumerate(used)}
    lab = lambda x: f"[{new[int(x.split(':')[0])]}:{x[-1]}]" if re.fullmatch(r"\d+:[va]", x) else f"[{x}]"  # noqa: E731
    return [y for k in used for y in files[k]], ";".join("".join(map(lab, i)) + m + "".join(map(lab, o)) for i, m, o in keep)


def split(order, edge, k):
    """order：成品的順序 [("b", 主體第幾格, 到第幾格) 或 ("c", 標籤, 幾格)]；edge：主體可以切的地方（成品的格數）。→ [(主體從, 到, [照順序的內容])]"""
    total = sum(x[2] - x[1] if x[0] == "b" else x[2] for x in order)
    def pos(g):                                               # 主體第 g 格在成品的第幾格
        n = 0
        for x in order:
            if x[0] == "c":
                n += x[2]
            elif g <= x[2]:
                return n + g - x[1]
            else:
                n += x[2] - x[1]
        return n
    end, cut = edge[-1], [0]
    for i in range(1, k):
        g = min((e for e in edge), key=lambda e: abs(pos(e) - total * i / k))
        if cut[-1] < g < end:
            cut.append(g)
    cut.append(end)
    out = []
    for n, (a, b) in enumerate(zip(cut, cut[1:])):
        at, it, last = 0, [], n == len(cut) - 2
        for x in order:
            if x[0] == "b":
                p, q = max(a, x[1]), min(b, x[2])
                if p < q:
                    it.append(("b", p, q))
                at = x[2]
            elif a <= at < b or (last and at >= b):
                it.append(x)
        out.append((a, b, it))
    return out


def jobs(fc, inputs, b, bfps, fps, order, edge, segs, layers, k, work):
    """→ [(輸入, 濾鏡, 幾格)]。edge：[(主體第幾格, 成品第幾格)]，跟 segs 一段一段對應；layers：[(第幾層, 從第幾秒, 到第幾秒)]"""
    ch, out = chains(fc), []
    src = {g: (n, i) for i, (n, g) in enumerate(edge)}        # 成品的格 → (主體的格, 從第幾個片段)
    vi = [n for n, a in enumerate(inputs) if a == "-i"][b] + 1
    for j, (ga, gb, it) in enumerate(split(order, [g for _, g in edge], k)):
        n0, i0 = src[ga]
        i1 = src[gb][1]
        lst = os.path.join(work, f"concat_p{j}.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.write("".join(f"file '{p}'\nduration {d:.6f}\n" for p, d in segs[i0:i1]))
        ip = list(inputs)
        ip[vi] = lst
        off = {f"ao{n}" for n, s, e in layers if e < ga / fps - .1 or s > gb / fps + .1}        # 這一段看不到的素材不用算
        c = []
        for i, m, o in ch:
            if o and o[0] in off:
                i, m = i[:1], "null"
            c.append((i, m.replace(f"setpts=N/{bfps}/TB", f"setpts=(N+{n0})/{bfps}/TB"), o))
        bs, labs = [x for x in it if x[0] == "b"], []
        c.append(([f"v{b}"], f"tpad=stop_mode=clone:stop=3,split={len(bs)}", [f"q{x}" for x in range(len(bs))]))
        q = 0
        for x in it:
            if x[0] == "b":
                c.append(([f"q{q}"], f"trim=start_frame={x[1] - ga}:end_frame={x[2] - ga},setpts=PTS-STARTPTS", [f"r{q}"]))
                labs.append(f"r{q}")
                q += 1
            else:                                             # 有些片頭的畫面比聲音晚一點開始：從 0 秒算起，前面用第一格補
                c.append(([f"v{x[1]}"], f"fps={fps}:start_time=0,tpad=stop_mode=clone:stop={fps},trim=end_frame={x[2]},setpts=PTS-STARTPTS", [f"rc{x[1]}"]))
                labs.append(f"rc{x[1]}")
        c.append((labs, f"concat=n={len(labs)}:v=1:a=0", ["vout"]))
        out.append((*prune(c, ip, "vout"), sum(x[2] - x[1] if x[0] == "b" else x[2] for x in it)))
    return out


def make(todo, fc, inputs, venc, encode, work, part, fps, lufs, tick, say):
    """同時做 → 接起來寫成 part。→ (代碼, 錯誤訊息, 分段的檔案 [(檔案, 秒數)], 聲音檔)"""
    total = sum(n for *_, n in todo)
    done, res, stop, lock = [0.0] * len(todo), {}, threading.Event(), threading.Lock()
    snd = os.path.join(work, "_audio.m4a")
    files = [os.path.join(work, f"_p{j}.mp4") for j in range(len(todo))]
    base = [ST.FF, "-y", "-loglevel", "error"]
    prog = ["-progress", "pipe:1", "-nostats"]

    def one(j):
        ip, f, n = todo[j]

        def t(x):
            with lock:
                done[j] = x * n
                tick(sum(done) / total)
        res[j] = encode([*base, *ip, "-filter_complex", f, "-map", "[vout]", *venc, "-pix_fmt", "yuv420p", "-frames:v", str(n), "-an", *prog, files[j]], work, n / fps, t, stop)
        if res[j][0]:
            stop.set()

    def audio():
        ch = [(i[1::2], m.replace("v=1:a=1", "v=0:a=1"), ["ac"]) if o == ["vc", "ac"] else (i, m, o) for i, m, o in chains(fc)]        # 只接聲音
        ip, f = prune(ch, inputs, "ao")
        res["a"] = encode([*base, *ip, "-filter_complex", f, "-map", "[ao]", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", *prog, snd], work, total / fps, lambda x: None, stop)
        if res["a"][0]:
            stop.set()
    ths = [threading.Thread(target=one, args=(j,)) for j in range(len(todo))] + [threading.Thread(target=audio)]
    for t in ths:
        t.start()
    import beauty
    if beauty.prof(work):                                     # 查哪裡慢用
        t0 = time.time()
        beauty.note(work, "graph.txt", "\n".join(f"#### 第 {j} 段 {n} 格\n{ip}\n" + f.replace(";", ";\n") for j, (ip, f, n) in enumerate(todo)) + "\n")
        while any(t.is_alive() for t in ths):
            time.sleep(8)
            beauty.note(work, "beauty_time.txt", f"合成 {time.time() - t0:.0f} 秒 {[round(x) for x in done]} / {[n for *_, n in todo]}　{load()}\n")
    for t in ths:
        t.join()
    for k, (c, why) in sorted(res.items(), key=lambda x: "停止" in x[1][1]):
        if c:
            return c, why, [], ""
    if len(res) < len(ths):
        return 1, "有一段沒有做完", [], ""
    for p, (*_, n) in zip(files, todo):                       # 每段剛好幾格先算好了，少一格都不行
        got = subprocess.run([ST.FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", p], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().strip(",")      # 有些 FFmpeg 會在後面多一個逗號
        if got != str(n):
            return 1, f"{os.path.basename(p)} 應該有 {n} 格，只有 {got} 格", [], ""
    g = ST.fix_loudness(snd, lufs)
    if g:
        say(f"  整體音量自動調整 {g:+.1f} dB")
    lst = os.path.join(work, "concat_p.txt")
    with open(lst, "w", encoding="utf-8") as f:
        f.write("".join(f"file '{p}'\nduration {n / fps:.6f}\n" for p, (*_, n) in zip(files, todo)))
    code, why = onejob.run([*base, "-f", "concat", "-safe", "0", "-i", lst, "-i", snd, "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", part], 1800)
    return code, why, [(p, n / fps) for p, (*_, n) in zip(files, todo)], snd


def clean(work):
    for f in os.listdir(work):
        if re.fullmatch(r"_p\d+\.mp4|_audio\.m4a|concat_p\d*\.txt|_fc_\w+\.txt", f):
            try:
                os.remove(os.path.join(work, f))
            except OSError:
                pass
