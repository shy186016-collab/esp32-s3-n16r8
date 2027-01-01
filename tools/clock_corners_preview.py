#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8 数据核心 · 四角信息改版预览

新的四角内容：
  左上  同步状态    SYNC OK（已校准）/ NO SYNC（没校准）
  右上  运行秒数    UP 182s        （保持原样）
  左下  shy ♥ msf   爱心用图形画，不是字符
  右下  剩余内存    RAM 262K

爱心有三种画法/大小，出一张对比图让用户挑。

用法：
  F:\\Python313\\python.exe scripts\\clock_corners_preview.py
"""
import argparse
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clock_preview as cp

CJK = r"C:\Windows\Fonts\msyh.ttc"
TIME = (13, 44, 20)
DAY = "2027-01-01"
UPTIME = "UP 182s"
MEM = "RAM 262K"
LEFT_WORD = "shy"
RIGHT_WORD = "msf"


def heart(p, cx, cy, w, color):
    """画一颗心：两个圆 + 一个倒三角，和固件用同一套图元。"""
    r = max(2, w // 4)
    top = cy - w // 2 + r
    p.circle(cx - w // 4, top, r, color, fill=True)
    p.circle(cx + w // 4, top, r, color, fill=True)
    p.poly([(cx - w // 2, top + (r // 2)), (cx + w // 2, top + (r // 2)),
            (cx, cy + w // 2)], color)


def draw_corners(p, synced=True, heart_w=9, heart_color=None):
    acc, mid, dim = cp.C("#77d4ff"), cp.C("#2a7fa8"), cp.C("#12384a")
    warn, good = cp.C("#ff9d4d"), cp.C("#7dffb0")
    hc = heart_color if heart_color else cp.C("#ff6b8a")

    # 左上：同步状态
    if synced:
        p.text(18, 5, "SYNC OK", good, 1)
    else:
        p.text(18, 5, "NO SYNC", warn, 1)

    # 右上：运行秒数（不动）
    p.text_right(cp.CANVAS - 18, 5, UPTIME, dim, 1)

    # 左下：shy ♥ msf
    x = 18
    p.text(x, 194, LEFT_WORD, mid, 1)
    x += len(LEFT_WORD) * 6 + 3
    heart(p, x + heart_w // 2, 198, heart_w, hc)
    x += heart_w + 3
    p.text(x, 194, RIGHT_WORD, mid, 1)

    # 右下：剩余内存
    p.text_right(cp.CANVAS - 18, 194, MEM, dim, 1)


def style_with_corners(heart_w, synced=True):
    """完整的 S8 画面，只把四角换成新版。"""
    def render(p):
        acc, mid, dim = cp.C("#77d4ff"), cp.C("#2a7fa8"), cp.C("#12384a")
        dark = cp.C("#0d2733")
        cx, cy = cp.CANVAS // 2, 102
        h, m, s = TIME
        hr, mn = 13, 44

        p.circle(cx, cy, 84, dim, width=1)
        p.circle(cx, cy, 74, dim, width=1)
        p.circle(cx, cy, 56, dark, width=1)
        for i in range(60):
            a = math.radians(i * 6 - 90)
            r0, r1 = (77, 83) if i % 5 == 0 else (80, 83)
            col = acc if i == s else (mid if i < s else dim)
            p.line(int(cx + r0 * math.cos(a)), int(cy + r0 * math.sin(a)),
                   int(cx + r1 * math.cos(a)), int(cy + r1 * math.sin(a)), col,
                   2 if i == s else 1)
        for i in range(12):
            a0 = math.radians(i * 30 + s * 6 - 90)
            a1 = math.radians(i * 30 + s * 6 - 90 + 16)
            p.line(int(cx + 64 * math.cos(a0)), int(cy + 64 * math.sin(a0)),
                   int(cx + 64 * math.cos(a1)), int(cy + 64 * math.sin(a1)),
                   acc if i == s % 12 else mid, 2)

        p.text_center(84, "%02d:%02d" % (hr, mn), acc, 3)
        p.text_center(110, "%02d" % s, acc, 2)
        p.text_center(132, DAY, mid, 1)
        p.circle(cx, cy - 40, 2, acc, fill=(s % 2 == 0))
        draw_corners(p, synced=synced, heart_w=heart_w)
    return render


def to_screen(panel, zoom=2):
    im = panel.img.resize((cp.SCREEN, cp.SCREEN), Image.BILINEAR)
    return im.resize((cp.SCREEN * zoom, cp.SCREEN * zoom), Image.NEAREST) if zoom != 1 else im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\时钟样式")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    glyphs = cp.load_glcd(cp.GLCD)
    cjk = cp.build_cjk(cp.CJK_CHARS, cp.CJK_SIZES)

    variants = [
        ("A · 小爱心 7", 7, True, "爱心 7 px，夹在 shy 和 msf 中间，最克制"),
        ("B · 中爱心 9", 9, True, "爱心 9 px，大小和 5×7 字高齐平"),
        ("C · 大爱心 11", 11, True, "爱心 11 px，上下略超出字高，更醒目"),
        ("D · 未校准态", 9, False, "没校准时左上变橙色的 NO SYNC"),
    ]

    shots = []
    for _name, hw, synced, _desc in variants:
        p = cp.Panel(glyphs, cjk)
        style_with_corners(hw, synced)(p)
        shots.append(to_screen(p))

    cell, pad, bar = shots[0].width, 14, 78
    cols = 2
    rows = (len(shots) + cols - 1) // cols
    W = pad + cols * (cell + pad)
    H = pad + rows * (cell + bar + pad)
    sheet = Image.new("RGB", (W, H), (12, 16, 20))
    d = ImageDraw.Draw(sheet)
    f_big = ImageFont.truetype(CJK, 20)
    f_sm = ImageFont.truetype(CJK, 14)
    for i, (name, _hw, _sy, desc) in enumerate(variants):
        r, c = divmod(i, cols)
        x = pad + c * (cell + pad)
        y = pad + r * (cell + bar + pad)
        sheet.paste(shots[i], (x, y))
        d.rectangle([x, y, x + cell - 1, y + cell - 1], outline=(40, 52, 62))
        d.text((x + 4, y + cell + 6), name, fill=(168, 229, 214), font=f_big)
        d.text((x + 4, y + cell + 34), desc, fill=(140, 156, 168), font=f_sm)

    path = os.path.join(args.out, "S8-四角改版.png")
    sheet.save(path)
    print("对比图 → %s" % os.path.basename(path))

    for name, hw, synced, _d in variants:
        p = cp.Panel(glyphs, cjk)
        style_with_corners(hw, synced)(p)
        out = os.path.join(args.out, "S8-四角-%s.png" % name.split(" ")[0])
        p.save(out)
        print("  单张 → %s" % os.path.basename(out))


if __name__ == "__main__":
    main()
