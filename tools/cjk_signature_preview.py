#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""左下角用汉字的效果预览

现状：面板只有 5×7 英文字库，画不了汉字。
要支持中文就得把汉字点阵嵌进固件（16×16，常用 3755 字约 120 KB）。
这里按「ASCII 放大 2 倍 + 汉字 16×16」的混排行版渲染，看是否协调。

用法：
  F:\\Python313\\python.exe scripts\\cjk_signature_preview.py
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clock_preview as cp
from clock_corners_preview import heart

CJK = r"C:\Windows\Fonts\msyh.ttc"
SAMPLES = ["小猪 ♥ 2026", "SHY ♥ MSF", "爱你 ♥ 永远", "猪猪 ♥ 0806"]


def draw_line(p, text, ascii_size=2, cjk_size=16, heart_w=14, x0=18, y=190):
    """按字符类型混排：汉字 16×16，ASCII 放大 2 倍，♥ 用图形画。"""
    x = x0
    for ch in text:
        if ch == "♥":
            heart(p, x + heart_w // 2, y + (cjk_size // 2), heart_w, cp.C("#ff6b8a"))
            x += heart_w + 4
        elif ord(ch) < 128:
            if ch == " ":
                x += 6 * ascii_size
            else:
                p.text(x, y, ch, cp.C("#2a7fa8"), ascii_size)
                x += 6 * ascii_size
        else:
            p.cjk_char(x, y, ch, cp.C("#77d4ff"), cjk_size)
            x += cjk_size
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\时钟样式")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    glyphs = cp.load_glcd(cp.GLCD)
    chars = "".join(set("".join(SAMPLES))) 
    cjk = cp.build_cjk(chars, (16, 24))

    shots = []
    for s in SAMPLES:
        p = cp.Panel(glyphs, cjk)
        p.img.paste((9, 12, 16), (0, 0, cp.CANVAS, cp.CANVAS))
        draw_line(p, s)
        S = p.img.width / float(cp.CANVAS)
        crop = p.img.crop((int(10 * S), int(184 * S), int(cp.CANVAS * S), int(cp.CANVAS * S)))
        shots.append(crop.resize((crop.width * 2, crop.height * 2), Image.NEAREST))

    pad, bar = 12, 40
    h = shots[0].height
    w = max(s.width for s in shots)
    sheet = Image.new("RGB", (pad + w + pad, pad + len(shots) * (h + bar + pad)), (12, 16, 20))
    d = ImageDraw.Draw(sheet)
    f = ImageFont.truetype(CJK, 17)
    y = pad
    for i, (s, shot) in enumerate(zip(SAMPLES, shots)):
        sheet.paste(shot, (pad, y))
        d.text((pad, y + h + 4), s, fill=(150, 166, 178), font=f)
        y += h + bar + pad

    path = os.path.join(args.out, "S8-汉字签名预览.png")
    sheet.save(path)
    print("预览 → %s" % os.path.basename(path))


if __name__ == "__main__":
    main()
