"""VideoAI: download speech models and check every tool works. Writes install_report.txt."""
import glob
import os
import platform
import shutil
import site
import subprocess
import sys
import time
import traceback
from importlib import metadata

BASE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(BASE, "models")
REPORT = os.path.join(BASE, "install_report.txt")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

MODEL_REPOS = {
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",  # main: accurate + fast
    "small": "Systran/faster-whisper-small",  # quick drafts
}

lines = []


def log(s=""):
    print(s, flush=True)
    lines.append(str(s))


def add_cuda_dlls():
    for sp in site.getsitepackages():
        for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
            os.add_dll_directory(d)
            os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return f"ERROR {e}"


def main():
    log(f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    log(f"computer: {platform.node()} / {platform.platform()}")
    log(f"python: {sys.version.split()[0]} ({sys.executable})")

    ff = shutil.which("ffmpeg")
    log(f"ffmpeg: {run([ff, '-version']).splitlines()[0] if ff else 'NOT FOUND'}")

    for pkg in ["faster-whisper", "ctranslate2", "opencc-python-reimplemented",
                "moviepy", "pillow", "numpy", "pysubs2", "auto-editor",
                "nvidia-cublas-cu12", "nvidia-cudnn-cu12"]:
        try:
            log(f"pkg {pkg}: {metadata.version(pkg)}")
        except metadata.PackageNotFoundError:
            log(f"pkg {pkg}: not installed")

    gpu = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"]) \
        if shutil.which("nvidia-smi") else ""
    log(f"gpu: {gpu or 'none (CPU mode)'}")
    if gpu and not gpu.startswith("ERROR"):
        add_cuda_dlls()

    from faster_whisper import WhisperModel, download_model

    for name, repo in MODEL_REPOS.items():
        out = os.path.join(MODELS, name)
        if os.path.exists(os.path.join(out, "model.bin")):
            log(f"model {name}: already downloaded")
            continue
        log(f"model {name}: downloading ...")
        download_model(repo, output_dir=out)
        log(f"model {name}: ok")

    # self test on a 3-second tone
    wav = os.path.join(BASE, "_test.wav")
    if ff:
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3", "-ar", "16000", wav], check=True)
    import opencc
    log(f"opencc s2twp: {opencc.OpenCC('s2twp').convert('视频软件')}")

    tries = [("cuda", "float16"), ("cpu", "int8")] if gpu and not gpu.startswith("ERROR") else [("cpu", "int8")]
    for device, ctype in tries:
        try:
            t = time.time()
            m = WhisperModel(os.path.join(MODELS, "large-v3-turbo"), device=device, compute_type=ctype)
            if os.path.exists(wav):
                segs, info = m.transcribe(wav, language="zh", word_timestamps=True, vad_filter=True)
                list(segs)
            log(f"whisper test {device}/{ctype}: OK ({time.time() - t:.1f}s)")
            log(f"recommended device: {device}/{ctype}")
            break
        except Exception as e:  # noqa: BLE001
            log(f"whisper test {device}/{ctype}: FAILED {type(e).__name__}: {e}")
    if os.path.exists(wav):
        os.remove(wav)
    log("RESULT: finished")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        log("RESULT: ERROR")
        log(traceback.format_exc())
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
