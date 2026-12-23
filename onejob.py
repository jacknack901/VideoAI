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
