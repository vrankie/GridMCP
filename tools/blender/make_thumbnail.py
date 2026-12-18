"""Compose the Workshop thumbnail (workshop/thumb.jpg) from high-resolution block renders.

    blender --background assets/ShipCompanionInterface/ShipCompanionInterface_SEUT.blend \
        --python tools/blender/render_icons.py -- <raw_dir> --size=1400
    python tools/blender/make_thumbnail.py <raw_dir> workshop/thumb.jpg

1280 x 720 JPEG: above mod.io's 512 x 288 minimum and well under Steam's 1 MB limit.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
GREEN = (92, 255, 140)
FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


def font(size, weight="Bold"):
    f = ImageFont.truetype(os.path.join(FONT_DIR, "bahnschrift.ttf"), size)
    try:
        f.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass
    return f


def block(path, height):
    im = Image.open(path).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox())
    scale = height / im.height
    return im.resize((round(im.width * scale), height), Image.LANCZOS)


def shadow(im, offset, blur, opacity):
    alpha = im.getchannel("A").point(lambda a: a * opacity)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(alpha)
    pad = blur * 3
    canvas = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (0, 0, 0, 0))
    canvas.alpha_composite(sh, (pad, pad))
    return canvas.filter(ImageFilter.GaussianBlur(blur)), (offset[0] - pad, offset[1] - pad)


def main(raw_dir, out):
    # Background: dark blue-grey vertical gradient with a faint grid and a soft green glow behind the blocks
    bg = Image.new("RGB", (W, H))
    top, bottom = (24, 28, 36), (10, 12, 16)
    px = bg.load()
    for y in range(H):
        t = y / (H - 1)
        c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    img = bg.convert("RGBA")
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, W, 40):
        gd.line([(x, 0), (x, H)], fill=(120, 140, 170, 18), width=1)
    for y in range(0, H, 40):
        gd.line([(0, y), (W, y)], fill=(120, 140, 170, 18), width=1)
    img.alpha_composite(grid)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((60, 150, 640, 690), fill=(*GREEN, 46))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))

    large = block(os.path.join(raw_dir, "SEShipMcpLarge_raw.png"), 520)
    small = block(os.path.join(raw_dir, "SEShipMcpSmall_raw.png"), 210)
    lx, ly = 70, 120
    sx, sy = lx + large.width - 150, ly + large.height - 205
    for im, pos in ((large, (lx, ly)), (small, (sx, sy))):
        sh, spos = shadow(im, (pos[0] + 14, pos[1] + 22), 18, 0.55)
        img.alpha_composite(sh, spos)
        img.alpha_composite(im, pos)

    d = ImageDraw.Draw(img)
    tx = 720
    d.text((tx, 200), "GridMCP", font=font(118, "Bold"), fill=(236, 240, 244))
    d.rectangle((tx + 4, 338, tx + 124, 344), fill=GREEN)
    d.text((tx, 368), "AI companion interface", font=font(40, "SemiBold"), fill=(205, 212, 220))
    d.text((tx, 414), "for your ships and stations", font=font(40, "SemiBold"), fill=(205, 212, 220))
    d.text((tx, 492), "Local MCP adapter  \u00b7  Offline singleplayer", font=font(27, "Regular"),
           fill=(*GREEN, 255))
    d.text((tx, 532), "Large and small grid  \u00b7  Airtight full block", font=font(27, "Regular"),
           fill=(150, 160, 172))

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    img.convert("RGB").save(out, "JPEG", quality=90, optimize=True, progressive=True)
    print(f"wrote {out} ({os.path.getsize(out):,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
