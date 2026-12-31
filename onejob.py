"""同一支影片一次只輸出一個。程式結束（包括被中斷）鎖會自己放開，不會卡住。"""
import os
import time


EDITS = ("edl_final.json", "marks.json", "placements.json", "studio.json", "subs.json", "corrections.json", "voice.json", "fixed.json")


def edited(work):
    """最後一次改這支影片的時間：剪輯、字卡、素材、配樂、字幕都算"""
    return max([os.path.getmtime(p) for p in (os.path.join(work, f) for f in EDITS) if os.path.exists(p)], default=0)


def _try(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def take(work, say):
    """拿到鎖才往下做。回傳的檔案要留著，關掉就放開"""
    f, told = open(os.path.join(work, "_export.lock"), "a+b"), False
    while not _try(f):
        if not told:
            say("這支影片已經在輸出，等它完成再接著做…")
            told = True
        time.sleep(1)
    return f


def busy(work):
    p = os.path.join(work, "_export.lock")
    if not os.path.exists(p):
        return False
    try:
        with open(p, "a+b") as f:
            return not _try(f)
    except OSError:
        return True


# ------------------------------------------------------------------ 輸出不要卡住
def awake():
    """輸出時不讓電腦睡著，也不讓 Windows 把它當成背景小事放慢"""
    if os.name != "nt":
        return
    import ctypes
    k = ctypes.windll.kernel32
    try:
        k.SetThreadExecutionState(0x80000000 | 0x00000001)       # 持續、不睡眠（螢幕還是可以關）

        class T(ctypes.Structure):
            _fields_ = [("v", ctypes.c_ulong), ("mask", ctypes.c_ulong), ("state", ctypes.c_ulong)]
        t = T(1, 1, 0)
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetProcessInformation(ctypes.c_void_p(k.GetCurrentProcess()), 4, ctypes.byref(t), ctypes.sizeof(t))       # 關掉省電限速
    except (OSError, AttributeError):
        pass


def end(p):
    """停掉一個程式，連同它開的"""
    import subprocess
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)
    else:
        p.kill()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


CMD_MAX = 24000                                               # Windows 一行指令最多 32767 個字，超過會說「檔名或副檔名太長」（WinError 206）
_FCS = []


def fit(cmd, cwd):
    """指令太長時：濾鏡改寫在檔案裡，cwd 底下的檔案改用短的寫法 → (指令, 用完要刪的檔案)"""
    import subprocess
    import uuid
    if len(subprocess.list2cmdline(cmd)) < CMD_MAX or "-filter_complex" not in cmd:
        return cmd, None
    if not _FCS:                                              # 新版 FFmpeg 拿掉了 -filter_complex_script，改成 -/filter_complex
        h = subprocess.run([cmd[0], "-hide_banner", "-h", "full"], stdin=subprocess.DEVNULL, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        _FCS.append("-filter_complex_script" if b"-filter_complex_script" in h else "-/filter_complex")
    cmd, k = list(cmd), cmd.index("-filter_complex")
    f = os.path.join(cwd, f"_fc_{uuid.uuid4().hex[:8]}.txt")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(cmd[k + 1])
    cmd[k:k + 2] = [_FCS[0], os.path.basename(f)]
    top = os.path.abspath(cwd) + os.sep
    for i in range(1, len(cmd)):
        if cmd[i - 1] == "-i" and os.path.abspath(cmd[i]).startswith(top):
            cmd[i] = os.path.relpath(cmd[i], cwd)
    return cmd, f


def run(cmd, limit, on=None, idle=180):
    """跑一個 ffmpeg，超過時間就停掉（顯示卡偶爾會讓它停在那裡不動）→ (代碼, 錯誤訊息)
    on：回報做到第幾格，超過 idle 秒一格都沒動也停掉"""
    import subprocess
    if on:
        return _run(cmd, limit, on, idle)
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        _, e = p.communicate(timeout=limit)
        return p.returncode, e.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        end(p)
        return -9, f"{limit:.0f} 秒沒有完成"


def _run(cmd, limit, on, idle):
    import subprocess
    import threading
    p = subprocess.Popen([cmd[0], "-nostats", "-progress", "pipe:1", *cmd[1:]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out, seen, t0 = p.stdout, [0, time.time()], time.time()
    p.stdout = None                                              # 這裡自己讀，communicate 只管錯誤訊息

    def read():
        for x in out:
            if x.startswith(b"frame=") and x[6:].strip().isdigit() and int(x[6:]) > seen[0]:
                seen[:] = [int(x[6:]), time.time()]
                on(seen[0])
        out.close()
    threading.Thread(target=read, daemon=True).start()
    while True:
        try:
            _, e = p.communicate(timeout=2)
            return p.returncode, e.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            if time.time() - t0 > limit or time.time() - seen[1] > idle:
                end(p)
                return -9, f"停在第 {seen[0]} 格沒有動"


# ------------------------------------------------------------------ 輸出到一半電腦當掉
def _events(since):
    """Windows 自己的紀錄：since 之後有沒有突然斷電、藍色當機、硬體錯誤、ffmpeg 閃退 → [(時間, 種類, 說明)]"""
    if os.name != "nt":
        return []
    import re
    import subprocess
    ms, out = int(max(1, time.time() - since) * 1000), []
    q = (("System", "(EventID=41 or EventID=6008 or EventID=1001 or EventID=1074 or EventID=17 or EventID=18 or EventID=19 or EventID=20 or EventID=47)"), ("Application", "(EventID=1000)"))
    for log, ids in q:
        try:
            x = subprocess.run(["wevtutil", "qe", log, f"/q:*[System[{ids} and TimeCreated[timediff(@SystemTime) <= {ms}]]]", "/c:40", "/rd:true", "/f:xml"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, creationflags=0x08000000).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for e in re.findall(r"<Event .*?</Event>", x.decode("utf-8", "replace"), re.S):
            src, i = re.search(r"Provider Name='([^']+)'", e), re.search(r"<EventID[^>]*>(\d+)<", e)
            t = re.search(r"SystemTime='([^'.Z]+)", e)
            if not (src and i and t):
                continue
            import calendar
            src, i, at = src.group(1), int(i.group(1)), calendar.timegm(time.strptime(t.group(1), "%Y-%m-%dT%H:%M:%S"))
            d = [v.strip() for v in re.findall(r"<Data[^>]*>([^<]*)</Data>", e)]
            if "Kernel-Power" in src and i == 41:
                code = next((v for v in d if v), "0")
                out.append((at, "off", "電腦突然斷電或重開，沒有正常關機" + (f"（當機代碼 0x{int(code):X}）" if code.isdigit() and int(code) else "")))
            elif "WHEA" in src:
                out.append((at, "hw", "Windows 記到硬體錯誤（WHEA）"))
            elif "WER-SystemErrorReporting" in src:
                out.append((at, "blue", "藍色當機畫面 " + " ".join(d)[:60]))
            elif src == "User32":
                out.append((at, "normal", "正常關機或重開：" + " ".join(d)[:90]))
            elif src == "Application Error" and d and d[0].lower() in ("ffmpeg.exe", "python.exe"):
                out.append((at, "app", f"{d[0]} 閃退（{(d[3:4] or [''])[0]} {(d[6:7] or [''])[0]}）"))
    return sorted(set(out))


def start(work):
    """輸出開始：留一個記號，正常結束會拿掉。上次的還在，就查是不是電腦當掉 → 說明文字的清單（沒有就空的）"""
    import json
    p, said = os.path.join(work, "_running.json"), []
    try:
        with open(p, encoding="utf-8") as f:
            t = float(json.load(f)["t"])
        ev = _events(t)
        said = [f"{time.strftime('%m/%d %H:%M', time.localtime(a))} {m}" for a, k, m in ev]
        if not any(k in ("off", "blue", "hw", "app") for _, k, _ in ev):
            said = []
    except (OSError, ValueError, KeyError, TypeError):
        pass
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"t": time.time()}, f)
    return said


def done(work):
    try:
        os.remove(os.path.join(work, "_running.json"))
    except OSError:
        pass


def calm():
    """放慢：只用六成的處理器、優先順序放低，之後開的 ffmpeg 也一樣。電腦滿載會當機時用"""
    n = os.cpu_count() or 4
    k = max(2, round(n * .6))
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32
        h.GetCurrentProcess.restype = ctypes.c_void_p
        me = ctypes.c_void_p(h.GetCurrentProcess())
        h.SetProcessAffinityMask(me, ctypes.c_size_t(((1 << k) - 1) << (n - k)))      # 後面的核心（Intel 是省電核心）比較不耗電
        h.SetPriorityClass(me, 0x4000)
    elif hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[-k:])
    os.environ["VIDEOAI_CALM"] = "1"
    return k


def pid_save(work):
    with open(os.path.join(work, "_export.pid"), "w") as f:
        f.write(str(os.getpid()))


class Other:
    """別的程式開的輸出（工作台、或剪輯器重開之前的）。用起來像 Popen，可以看狀態、可以取消"""

    def __init__(self, work):
        self.work, self.pid = work, int(open(os.path.join(work, "_export.pid")).read())

    def poll(self):
        return None if busy(self.work) else 0

    def wait(self, t=0):
        t0 = time.time()
        while busy(self.work) and time.time() - t0 < t:
            time.sleep(.3)

    def terminate(self):
        import signal
        try:
            os.kill(self.pid, signal.SIGTERM)
        except OSError:
            pass

    kill = terminate


def found(work):
    """有輸出正在跑就回傳它，沒有就 None"""
    if not busy(work):
        return None
    try:
        return Other(work)
    except (OSError, ValueError):
        return None


class Progress:
    part, tag = (0, 1), ""                                        # 一次輸出兩個版本時，各占多少

    """每一步的進度都換算成整體的百分比，還有大概要多久。介面讀「進度 N% 說明」這行"""

    def __init__(self, parts):
        """parts：[(代號, 占多少)]"""
        s = sum(w for _, w in parts)
        self.at, a = {}, 0
        for k, w in parts:
            self.at[k] = (a / s, w / s)
            a += w
        self.last, self.t = (-1, 0), {}

    def __call__(self, k, f, msg):
        a, w = self.at[k]
        f = max(0.0, min(1.0, f))
        n = int((self.part[0] + (a + w * f) * (self.part[1] - self.part[0])) * 100)
        now = time.time()
        t0, f0 = self.t.setdefault(k, (now, f))
        if n == self.last[0] and now - self.last[1] < 15:
            return
        self.last = (n, now)
        left = ""
        if f - f0 > .03 and now - t0 > 8 and f < 1:
            s = (now - t0) / (f - f0) * (1 - f)
            left = f"，這一步還要約 {round(s / 60)} 分鐘" if s > 90 else f"，這一步還要約 {max(10, round(s / 10) * 10)} 秒"
        print(f"進度 {min(99, n)}% {self.tag}{msg}{left}", flush=True)
