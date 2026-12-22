"""Sound-alike matching for Chinese (free, local): 晉級的巨人 ≈ 進擊的巨人, 假修 ≈ 賈修, 超流 ≈ 潮流.
Used to fix speech-recognition typos of names from a glossary, and to find which sentence talks about an asset.
Needs the small free package `pypinyin` (installed automatically the first time)."""
import re
import subprocess
import sys

_PY = {}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HAN = re.compile(r"[\u3400-\u9fff]")


def ready():
    try:
        import pypinyin  # noqa: F401
        return True
    except ImportError:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pypinyin"], capture_output=True, creationflags=NOWIN)
        if r.returncode != 0:
            return False
        import importlib
        importlib.invalidate_caches()
        try:
            import pypinyin  # noqa: F401
            return True
        except ImportError:
            return False


def _norm_syl(s):
    """Taiwan-accent friendly: zh=z ch=c sh=s, n=l, eng=en, ing=in, ang=an, no tones."""
    s = s.lower()
    for a, b in (("zh", "z"), ("ch", "c"), ("sh", "s")):
        if s.startswith(a):
            s = b + s[2:]
    if s.startswith("n"):
        s = "l" + s[1:]
    for a, b in (("eng", "en"), ("ing", "in"), ("ang", "an")):
        if s.endswith(a):
            s = s[: -len(a)] + b
    return s


def syl(ch):
    """normalised syllable of one character (non-Chinese characters stand for themselves, lower-cased)."""
    if ch in _PY:
        return _PY[ch]
    if HAN.match(ch):
        from pypinyin import Style, lazy_pinyin
        v = _norm_syl(lazy_pinyin(ch, style=Style.NORMAL)[0])
    else:
        v = ch.lower()
    _PY[ch] = v
    return v


def sound(text):
    return [syl(c) for c in text]


def find(text, term):
    """positions where `term` appears in `text` written exactly OR as a sound-alike. -> [(start, exact)]"""
    out = []
    n = len(term)
    if n < 2 or len(text) < n:
        return out
    ts, ss = sound(text), sound(term)
    for i in range(len(text) - n + 1):
        seg = text[i:i + n]
        if seg == term:
            out.append((i, True))
        elif ts[i:i + n] == ss and sum(HAN.match(c) is not None for c in term) >= 2:
            # all non-Chinese characters must match exactly; Chinese ones may be sound-alikes
            if all(a.lower() == b.lower() for a, b in zip(seg, term) if not HAN.match(b)):
                out.append((i, False))
    return out


def fix_text(text, terms):
    """replace sound-alikes of glossary terms (longest first). -> (new_text, [(wrong, right)])"""
    changes = []
    for term in sorted({t for t in terms if len(t) >= 2}, key=len, reverse=True):
        hits = [i for i, exact in find(text, term) if not exact]
        for i in reversed(hits):
            wrong = text[i:i + len(term)]
            text = text[:i] + term + text[i + len(term):]
            changes.append((wrong, term))
    return text, changes


def overlap(text, term):
    """how many characters of `term` are said in `text` (longest sound-alike run, then the rest in order)."""
    if not term or not text:
        return 0
    ts, ss = sound(text), sound(term)
    best = 0
    for i in range(len(ss)):
        for j in range(len(ts)):
            k = 0
            while i + k < len(ss) and j + k < len(ts) and ss[i + k] == ts[j + k]:
                k += 1
            best = max(best, k)
    return best
