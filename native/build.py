"""編譯 beauty_fast.c。改過 .c 之後執行一次：pip install ziglang，再 python native/build.py。一般使用者不需要，編好的檔案在 fx。"""
import os
import subprocess
import sys

D = os.path.dirname(os.path.abspath(__file__))
O = os.path.join(os.path.dirname(D), "fx")
S = os.path.join(D, "beauty_fast.c")
F = ["-O3", "-ffast-math", "-fno-math-errno", "-shared", "-s"]
subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-mcpu=x86_64_v3", *F, S, "-o", os.path.join(O, "beauty_fast.dll")], check=True)
if os.name != "nt":
    subprocess.run([sys.executable, "-m", "ziglang", "cc", "-mcpu=x86_64_v3", "-fPIC", *F, S, "-o", os.path.join(O, "beauty_fast.so")], check=True)
for f in os.listdir(O):
    if f.endswith((".pdb", ".lib")):
        os.remove(os.path.join(O, f))
