"""Entrypoint for the Astral Age Sprint entry.

Copies the pre-rendered 8-still sheet (keyframes.jpg) next to this file
to /output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png) and prints the
path. Standard library only.

The video itself is made ahead of time by make_video.py (run on the
author's own machine with PIL/numpy/ffmpeg); the sandbox that runs this
file has no video tools and no network, so all this entrypoint does is
hand in the sheet. The sheet is a JPEG of 1004x886 pixels and well under
1 MiB, inside the gate's caps of 1024x1024 pixels and 1,048,576 bytes.
"""

import os
import shutil

SHEET_NAME = "keyframes.jpg"
OUTPUT_NAME = "entry.png"


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, SHEET_NAME)
    if not os.path.isfile(src):
        raise SystemExit(f"missing sheet next to entrypoint: {src}")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, OUTPUT_NAME)
    shutil.copyfile(src, out)
    print(out)


if __name__ == "__main__":
    main()
