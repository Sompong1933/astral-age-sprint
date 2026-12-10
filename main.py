"""Astral Age Sprint entrypoint.

make.fun runs this program (Python 3.13, standard library only) in its
sandbox. The video itself was made before entry, by render.py on the
entrant's own machine; this program hands in the sheet of its stills.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
os.makedirs(OUT_DIR, exist_ok=True)
OUT = os.path.join(OUT_DIR, "entry.png")

shutil.copyfile(os.path.join(HERE, "keyframes.jpg"), OUT)
print(OUT)
