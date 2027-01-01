#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博鱼缸 · 素材预览总图

把素材目录里的图排成一张带编号的表，方便「按编号挑选要进固件的那几张」。
静态图按设备真实处理方式预览（居中裁成正方形 → 216×216）；动图取 4 帧并排。

用法：
  F:\\Python313\\python.exe scripts\\preview_assets.py --dir 素材库\\_归档\\旧素材_20270101
"""
import argparse
import os
import sys
import zlib

from PIL import Image, ImageDraw, ImageFont

CANVAS = 216
EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
CJK = r"C:\Windows\Fonts\msyh.ttc"
STATIC_BYTES = CANVAS * CANVAS * 2
MAX_FRAMES = 90


def anim_bytes(im, frames, size=CANVAS):
    """按固件真实算法估压缩后大小：共用 256 色调色板 + 每帧 zlib。"""
    idx = [int(k * frames / MAX_FRAMES) for k in range(MAX_FRAMES)] if frames > MAX_FRAMES \
        else list(range(frames))
    thumbs, tiles = [], []
    cols, thumb = 8, 32
    rows = (len(idx) + cols - 1) // cols
    montage = Image.new("RGB", (cols * thumb, rows * thumb), (0, 0, 0))
    for k, fr in enumerate(idx):
        im.seek(fr)
        f = im.convert("RGB")
        tiles.append(f)
        montage.paste(f.resize((thumb, thumb), Image.LANCZOS),
                      ((k % cols) * thumb, (k // cols) * thumb))
    pal = montage.quantize(colors=256, method=Image.MEDIANCUT)
    total = 0
    for f in tiles:
        q = square(f, size).quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG)
        total += len(zlib.compress(q.tobytes(), 9))
    return total


def square(im, size=CANVAS):
    w, h = im.size
    side = min(w, h)
    im = im.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    return im.resize((size, size), Image.LANCZOS)


def collect(root):
    """递归找图，返回 [(相对路径, 绝对路径)]，按路径排序保证编号稳定。"""
    hits = []
    for base, _dirs, files in os.walk(root):
        for f in sorted(files):
            if f.lower().endswith(EXTS):
                p = os.path.join(base, f)
                hits.append((os.path.relpath(p, root), p))
    return sorted(hits)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=r"F:\esp32调试区\素材库\_归档\旧素材_20270101")
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\素材预览.png")
    ap.add_argument("--cols", type=int, default=3)
    args = ap.parse_args()

    if not os.path.isdir(args.dir):
        sys.exit("目录不存在：%s" % args.dir)
    items = collect(args.dir)
    if not items:
        sys.exit("目录里没有图片：%s" % args.dir)

    cell, pad, bar = CANVAS * 2, 14, 96
    cols = args.cols
    rows = (len(items) + cols - 1) // cols
    W = pad + cols * (cell + pad)
    H = pad + rows * (cell + bar + pad)
    sheet = Image.new("RGB", (W, H), (16, 20, 24))
    d = ImageDraw.Draw(sheet)
    f_big = ImageFont.truetype(CJK, 24)
    f_mid = ImageFont.truetype(CJK, 17)
    f_small = ImageFont.truetype(CJK, 15)

    rows_out = []
    for i, (rel, path) in enumerate(items, 1):
        im = Image.open(path)
        animated = getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1
        orig = im.size
        frames = getattr(im, "n_frames", 1) if animated else 1
        r, c = divmod(i - 1, cols)
        x = pad + c * (cell + pad)
        y = pad + r * (cell + bar + pad)

        if animated:
            # 动图：取 4 帧拼 2×2，每格 108
            sub = cell // 2
            picks = [int(k * frames / 4) for k in range(4)]
            for k, fr in enumerate(picks):
                im.seek(min(fr, frames - 1))
                tile = square(im.convert("RGB"), sub)
                sheet.paste(tile, (x + (k % 2) * sub, y + (k // 2) * sub))
            kind = "动态"
            cost = "压缩后 %.1f KB（%d 帧）" % (anim_bytes(Image.open(path), frames) / 1024, frames)
        else:
            sheet.paste(square(im, cell), (x, y))
            kind, cost = "静态", "Flash 占用 %.1f KB" % (STATIC_BYTES / 1024)

        d.rectangle([x, y, x + cell - 1, y + cell - 1], outline=(58, 74, 86))
        # 左上角编号
        d.rectangle([x, y, x + 46, y + 40], fill=(0, 0, 0))
        d.text((x + 9, y + 4), "%d" % i, fill=(120, 232, 210), font=f_big)

        name = os.path.splitext(os.path.basename(rel))[0]
        d.text((x + 4, y + cell + 8), "%d. %s" % (i, name[:26]), fill=(230, 238, 242), font=f_mid)
        d.text((x + 4, y + cell + 36), "%s · %d×%d%s" % (
            kind, orig[0], orig[1], (" · %d 帧" % frames) if animated else ""),
            fill=(150, 166, 178), font=f_small)
        d.text((x + 4, y + cell + 60),
               cost,
               fill=(150, 166, 178), font=f_small)

        rows_out.append((i, rel, kind, orig, frames))

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    sheet.save(args.out)
    print("预览图 → %s" % args.out)
    print()
    print("%-3s %-34s %-4s %-12s %s" % ("#", "文件", "类型", "原始尺寸", "帧数"))
    for i, rel, kind, orig, frames in rows_out:
        print("%-3d %-34s %-4s %-12s %d" % (i, rel, kind, "%d×%d" % orig, frames))


if __name__ == "__main__":
    main()
