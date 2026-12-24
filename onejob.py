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


def run(cmd, limit):
    """跑一個 ffmpeg，超過時間就停掉（顯示卡偶爾會讓它停在那裡不動）→ (代碼, 錯誤訊息)"""
    import subprocess
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        _, e = p.communicate(timeout=limit)
        return p.returncode, e.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        end(p)
        return -9, f"{limit:.0f} 秒沒有完成"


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
