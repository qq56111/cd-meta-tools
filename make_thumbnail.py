#!/usr/bin/env python3
"""CD Meta thumbnail generator (fixed house spec).

Spec (2026-12-05 confirmed): full-bleed key visual; text in Noto Sans CJK
Bold italic, #33FF33, NO outline; hook phrase top-left; suffix
「を超えて読み解く」 bottom-right. Output 1280x720 JPEG.
Usage: make_thumbnail.py --image KEYVISUAL --hook "フック文" --out out.jpg
       [--hook-size 72] [--sub-size 62] [--suffix を超えて読み解く]
"""
import argparse
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
GREEN = (51, 255, 51)
W, H = 1280, 720
PAD = 36

def italicize(layer, shear=0.24):
    """Shear a text layer so the top leans right (italic look)."""
    w, h = layer.size
    shift = abs(shear) * h
    canvas = Image.new("RGBA", (int(w + shift) + 4, h), (0, 0, 0, 0))
    # x' = x + shear*(y - h): bottom moves left, top stays -> top leans right
    layer = layer.transform(layer.size, Image.AFFINE, (1, shear, -shear * h, 0, 1, 0), resample=Image.BICUBIC)
    canvas.paste(layer, (2, 0))
    return canvas

def text_layer(text, size):
    font = ImageFont.truetype(FONT, size)
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    box = d.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    img = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((4 - box[0], 4 - box[1]), text, font=font, fill=GREEN + (255,))
    return italicize(img)

def wrap_hook(hook, size, max_width):
    font = ImageFont.truetype(FONT, size)
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    lines, cur = [], ""
    for ch in hook:
        if d.textlength(cur + ch, font=font) > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--hook", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--hook-size", type=int, default=72)
    ap.add_argument("--sub-size", type=int, default=62)
    ap.add_argument("--suffix", default="を超えて読み解く")
    a = ap.parse_args()

    base = Image.open(a.image).convert("RGB")
    scale = max(W / base.width, H / base.height)
    base = base.resize((int(base.width * scale + 0.5), int(base.height * scale + 0.5)), Image.LANCZOS)
    x = (base.width - W) // 2
    y = (base.height - H) // 2
    base = base.crop((x, y, x + W, y + H)).convert("RGBA")

    lines = wrap_hook(a.hook, a.hook_size, W - PAD * 2)
    ly = PAD
    for line in lines:
        layer = text_layer(line, a.hook_size)
        base.alpha_composite(layer, (PAD, ly))
        ly += int(a.hook_size * 1.22)

    sub = text_layer(a.suffix, a.sub_size)
    base.alpha_composite(sub, (W - PAD - sub.width, H - PAD - sub.height))

    base.convert("RGB").save(a.out, quality=92)
    print("saved:", a.out)

if __name__ == "__main__":
    main()
