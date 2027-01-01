#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8 数据核心 · 开机「进入视角」动画预览

按设备真实管线渲染 GIF 与分帧图，参数和将来写进固件的一致。
时间轴（共 1,400 ms / 40 ms 一帧 = 35 帧）：

  0.00–0.22  点火：中心亮点呼吸，三道脉冲光环从中心扩散出去
  0.10–0.70  进入视角：同心环由小放大到最终尺寸，末尾轻微过冲再收回
  0.45–0.85  刻度扫出：60 格秒刻度按角度依次点亮，走过即留在暗色
  0.55–0.88  数字乱码：主时间先跳随机数，随后锁定真实时间
  0.88–1.00  锁定：整屏满亮一帧，中心点常亮
  之后       落定为静态 S8 画面

用法：
  F:\\Python313\\python.exe scripts\\boot_anim_preview.py
"""
import argparse
import math
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clock_preview as cp          # 复用字模、面板、颜色量化

# ---- 与固件共用的一组参数 ----
ANIM_MS = 1400
FRAME_MS = 40
TIME = (12, 31, 12)
DAY = "2027-01-01"
CX, CY = cp.CANVAS // 2, 102
R_OUT, R_TICK, R_IN, R_CORE = 84, 77, 74, 56

ACC = cp.C("#77d4ff")
MID = cp.C("#2a7fa8")
DIM = cp.C("#12384a")
DARK = cp.C("#0d2733")


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def ease_out(t):
    return 1 - (1 - clamp(t)) ** 3


def ease_back(t):
    """末尾轻微过冲再收回，做出「推镜头」的手感。"""
    t = clamp(t)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def lerp(a, b, t):
    t = clamp(t)
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def rnd(seed):
    x = (seed * 1103515245 + 12345) & 0x7FFFFFFF
    return (x >> 8) & 0x7FFF


def frame(t, glyphs, cjk):
    p = cp.Panel(glyphs, cjk)

    # ---------- 1. 点火脉冲 ----------
    if t < 0.26:
        u = t / 0.26
        for k in range(3):
            ph = (u + k / 3.0) % 1.0
            r = int(6 + 190 * ph)
            p.circle(CX, CY, r, lerp(ACC, (0, 0, 0), ph), width=2)
        p.circle(CX, CY, 3, lerp(ACC, (255, 255, 255), 0.4 * (1 - u)), fill=True)

    # ---------- 2. 同心环展开（进入视角）----------
    k = ease_back((t - 0.10) / 0.60)
    if k > 0.03:
        p.circle(CX, CY, max(2, int(R_OUT * k)), DIM, width=1)
        if k > 0.86:
            p.circle(CX, CY, max(2, int(R_IN * k)), DIM, width=1)
            p.circle(CX, CY, max(2, int(R_CORE * k)), DARK, width=1)

    # ---------- 3. 60 格秒刻度扫出 ----------
    sweep = clamp((t - 0.45) / 0.40)
    shown = int(sweep * 60)
    if shown > 0:
        for i in range(shown):
            a = math.radians(i * 6 - 90)
            r0, r1 = (R_TICK, R_OUT - 1) if i % 5 == 0 else (R_TICK + 3, R_OUT - 1)
            col = ACC if i >= shown - 1 and sweep < 0.99 else MID
            p.line(int(CX + r0 * math.cos(a)), int(CY + r0 * math.sin(a)),
                   int(CX + r1 * math.cos(a)), int(CY + r1 * math.sin(a)), col,
                   2 if i % 5 == 0 else 1)

    # ---------- 4. 旋转虚线环 ----------
    if k > 0.9:
        for i in range(12):
            a0 = math.radians(i * 30 + t * 90 - 90)
            a1 = math.radians(i * 30 + t * 90 - 90 + 16)
            p.line(int(CX + 64 * math.cos(a0)), int(CY + 64 * math.sin(a0)),
                   int(CX + 64 * math.cos(a1)), int(CY + 64 * math.sin(a1)),
                   ACC if i == 0 else MID, 2)

    # ---------- 5. 数字：先乱码后锁定 ----------
    lock = clamp((t - 0.55) / 0.33)
    if lock > 0.02:
        if lock < 0.92:
            seed = int(t * 1000)
            hh = rnd(seed) % 100
            mm = rnd(seed + 77) % 100
            text = "%02d:%02d" % (hh, mm)
        else:
            text = "%02d:%02d" % (TIME[0], TIME[1])
        col = lerp(DIM, ACC, lock)
        p.text_center(84, text, col, 3)
        if lock > 0.9:
            p.text_center(110, "%02d" % TIME[2], lerp(DIM, ACC, lock), 2)
            p.text_center(132, DAY, MID, 1)

    # ---------- 6. 锁定闪一帧 ----------
    if t >= 0.965:
        p.fill_rect(0, 0, cp.CANVAS, cp.CANVAS, (0, 0, 0))
        p.circle(CX, CY, R_OUT, ACC, width=1)
        p.text_center(84, "%02d:%02d" % (TIME[0], TIME[1]), (255, 255, 255), 3)
        p.text_center(110, "%02d" % TIME[2], (255, 255, 255), 2)
    else:
        p.circle(CX, CY, 2, ACC, fill=(int(t * 35) % 2 == 0))

    return p


def settled(glyphs, cjk):
    p = cp.Panel(glyphs, cjk)
    cp.style_core(p)
    return p


def to_screen(panel, zoom=1):
    im = panel.img.resize((cp.SCREEN, cp.SCREEN), Image.BILINEAR)
    if zoom != 1:
        im = im.resize((cp.SCREEN * zoom, cp.SCREEN * zoom), Image.NEAREST)
    return im


def filmstrip(frames, path, cols=3, pad=10):
    rows = (len(frames) + cols - 1) // cols
    w, h = frames[0].size
    sheet = Image.new("RGB", (pad + cols * (w + pad), pad + rows * (h + pad)), (12, 16, 20))
    for i, f in enumerate(frames):
        r, c = divmod(i, cols)
        sheet.paste(f, (pad + c * (w + pad), pad + r * (h + pad)))
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\时钟样式")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    glyphs = cp.load_glcd(cp.GLCD)
    cjk = cp.build_cjk(cp.CJK_CHARS, cp.CJK_SIZES)

    total = ANIM_MS // FRAME_MS
    seq = [to_screen(frame(i / float(total - 1), glyphs, cjk)) for i in range(total)]
    end = to_screen(settled(glyphs, cjk))
    seq += [end] * 15

    gif = os.path.join(args.out, "S8-开机动画.gif")
    seq[0].save(gif, save_all=True, append_images=seq[1:], duration=FRAME_MS,
                loop=0, optimize=False, disposal=2)
    print("动画 GIF → %s（%d 帧 × %d ms）" % (os.path.basename(gif), len(seq), FRAME_MS))

    picks = [0, 3, 7, 11, 15, 19, 24, 30]
    strip = [to_screen(frame(picks[i] / float(total - 1), glyphs, cjk), zoom=2) for i in range(len(picks))]
    strip.append(to_screen(settled(glyphs, cjk), zoom=2))
    path = os.path.join(args.out, "S8-开机动画-分帧.png")
    filmstrip(strip, path, cols=3)
    print("分帧图 → %s" % os.path.basename(path))

    old = os.path.join(args.out, "S5-开机动画.gif")
    if os.path.isfile(old):
        os.remove(old)
        os.remove(os.path.join(args.out, "S5-开机动画-分帧.png"))
        print("已删除误做的 S5 版本")


if __name__ == "__main__":
    main()
