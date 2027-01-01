#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""左下角 shy ♥ msf 的可读性对比

你说的「字母错误」，大概率是 5×7 点阵里**小写字母太小太挤**导致的误读 ——
s/h/y 和 t/i/z、m/s/f 和 n/t/g 在 5 像素宽里本来就容易糊。
这里出四种写法，按真实像素渲染，放大 8 倍给你看。

用法：
  F:\\Python313\\python.exe scripts\\corner_legibility.py
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clock_preview as cp
from clock_corners_preview import heart

CJK = r"C:\Windows\Fonts\msyh.ttc"
Z = 8            # 放大倍数，仅用于观看


def draw_variant(p, left, right, size, heart_w, heart_color):
    x = 18
    p.text(x, 194 if size == 1 else 186, left, cp.C("#2a7fa8"), size)
    x += len(left) * 6 * size + 3
    cy = 198 if size == 1 else 193
    heart(p, x + heart_w // 2, cy, heart_w, heart_color)
    x += heart_w + 3
    p.text(x, 194 if size == 1 else 186, right, cp.C("#2a7fa8"), size)


def crop_corner(panel, scale=None):
    S = panel.img.width / float(cp.CANVAS)
    box = (int(10 * S), int(178 * S), int(cp.CANVAS * S), int(cp.CANVAS * S))
    im = panel.img.crop(box).resize(
        (int(S * (cp.CANVAS - 10)) * Z, int(S * (cp.CANVAS - 178)) * Z), Image.NEAREST)
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\时钟样式")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    glyphs = cp.load_glcd(cp.GLCD)
    cjk = cp.build_cjk(cp.CJK_CHARS, cp.CJK_SIZES)
    pink = cp.C("#ff6b8a")
    cyan = cp.C("#77d4ff")

    variants = [
        ("A", "shy", "msf", 1, 9, pink, "现在这样：小写，字号 1（5×7 像素）——最糊"),
        ("B", "SHY", "MSF", 1, 9, pink, "改大写，字号不变——5×7 里大写更占满，清楚很多"),
        ("C", "shy", "msf", 2, 14, pink, "保持小写，放大 2 倍（10×14 像素）"),
        ("D", "SHY", "MSF", 2, 14, cyan, "大写 + 放大 2 倍，爱心换青色——最清楚"),
    ]

    shots = []
    for _tag, left, right, size, hw, hc, _desc in variants:
        p = cp.Panel(glyphs, cjk)
        p.img.paste((9, 12, 16), (0, 0, cp.CANVAS, cp.CANVAS))
        draw_variant(p, left, right, size, hw, hc)
        shots.append(crop_corner(p))

    cols, pad, bar = 2, 12, 76
    w = max(s.width for s in shots)
    h = max(s.height for s in shots)
    rows = (len(shots) + cols - 1) // cols
    sheet = Image.new("RGB", (pad + cols * (w + pad), pad + rows * (h + bar + pad)), (12, 16, 20))
    d = ImageDraw.Draw(sheet)
    f = ImageFont.truetype(CJK, 20)
    fs = ImageFont.truetype(CJK, 15)
    for i, (tag, left, right, size, _hw, _hc, desc) in enumerate(variants):
        r, c = divmod(i, cols)
        x = pad + c * (w + pad)
        y = pad + r * (h + bar + pad)
        sheet.paste(shots[i], (x, y))
        d.text((x + 2, y + h + 6), "%s · %s ♥ %s  字号%d" % (tag, left, right, size),
               fill=(168, 229, 214), font=f)
        d.text((x + 2, y + h + 34), desc, fill=(140, 156, 168), font=fs)

    path = os.path.join(args.out, "S8-左下角可读性.png")
    sheet.save(path)
    print("对比图 → %s" % os.path.basename(path))


if __name__ == "__main__":
    main()
