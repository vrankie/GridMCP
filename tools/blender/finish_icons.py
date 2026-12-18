"""Crop, scale and frame raw icon renders like the vanilla Space Engineers icons (128 x 128, transparent).

    python tools/blender/finish_icons.py <raw_dir> <out_dir>

For each <SubtypeId>_raw.png it writes <SubtypeId>.png: the block's alpha bounds are scaled to fit 101 px
and centred, as measured on current vanilla icons such as IntakeBlockCube.dds (bounds 13..114).
"""
import os
import sys

from PIL import Image

SIZE, FIT = 128, 101


def finish(src, dst):
    im = Image.open(src).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox())
    scale = FIT / max(im.size)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    out.alpha_composite(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2))
    out.save(dst)


if __name__ == "__main__":
    raw, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for name in sorted(os.listdir(raw)):
        if name.endswith("_raw.png"):
            finish(os.path.join(raw, name), os.path.join(out, name.replace("_raw.png", ".png")))
            print("finished", name.replace("_raw.png", ".png"))
