#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 CjkFont.h：GB2312 一级字表（3755 个常用汉字）16×16 点阵。

为什么是 GB2312 一级字表：覆盖日常用语 99% 以上，字符集固定、体积可控（约 120 KB），
不用带一整套 Unicode 映射表。生僻字/繁体不在表内，渲染时会被跳过。

输出两个数组：
  CJK_CHARS[3755]     —— 按 Unicode 码位升序排列，供二分查找
  CJK_GLYPHS[3755][32] —— 每个字 16 行 × 16 位 = 32 字节（行优先，高位在左）

用法：
  F:\\Python313\\python.exe scripts/make_cjk_font.py
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

FONT = r"C:\Windows\Fonts\msyh.ttc"
DST = r"C:\aquarium\src\firmware\CyberAquariumC3\CjkFont.h"
SIZE = 16
THRESHOLD = 110
PER_LINE = 16


def gb2312_level1():
    """遍历 GB2312 一级字区（0xB0A1–0xD7F9），拿到字符并按码位排序。"""
    chars = []
    for hi in range(0xB0, 0xD8):
        for lo in range(0xA1, 0xFF):
            try:
                ch = bytes([hi, lo]).decode("gb2312")
            except UnicodeDecodeError:
                continue
            chars.append(ch)
    return chars


def render(ch, font):
    im = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(im).text((0, -1), ch, fill=255, font=font)
    rows = []
    for y in range(SIZE):
        bits = 0
        for x in range(SIZE):
            if im.getpixel((x, y)) > THRESHOLD:
                bits |= 1 << (SIZE - 1 - x)
        rows.append(bits)
    # 大端打包成 32 字节
    out = []
    for bits in rows:
        out.append((bits >> 8) & 0xFF)
        out.append(bits & 0xFF)
    return out


def main():
    chars = gb2312_level1()
    chars = sorted(set(chars), key=ord)
    print("GB2312 一级字表：%d 个字符" % len(chars))

    font = ImageFont.truetype(FONT, SIZE - 1)
    glyphs = []
    empty = 0
    for ch in chars:
        g = render(ch, font)
        if not any(g):
            empty += 1
        glyphs.append(g)
    print("空字形：%d 个（字体里没有这个字时会全黑）" % empty)

    lines = [
        "// 由 scripts/make_cjk_font.py 生成，勿手改。",
        "// GB2312 一级字表 %d 个汉字，16×16 点阵，行优先、高位在左。" % len(chars),
        "#pragma once",
        "#include <cstdint>",
        "",
        "static constexpr int CJK_COUNT = %d;" % len(chars),
        "",
        "// 按 Unicode 码位升序，供二分查找",
        "static const uint16_t CJK_CHARS[CJK_COUNT] = {",
    ]
    for i in range(0, len(chars), 16):
        lines.append("  " + ",".join("0x%04X" % ord(c) for c in chars[i:i + 16]) + ",")
    lines.append("};")
    lines.append("")
    lines.append("// 每字 32 字节 = 16 行 × 2 字节")
    lines.append("static const uint8_t CJK_GLYPHS[CJK_COUNT][32] = {")
    for g in glyphs:
        lines.append("  {" + ",".join("0x%02X" % b for b in g) + "},")
    lines.append("};")
    lines.append("")

    os.makedirs(os.path.dirname(DST), exist_ok=True)
    with open(DST, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))

    size = os.path.getsize(DST)
    print("已生成 %s" % DST)
    print("  字模字节：%d（%.1f KB）" % (len(chars) * 32, len(chars) * 32 / 1024))
    print("  头文件大小：%.1f KB" % (size / 1024))
    # 抽查几个常用字，确认不是空壳
    for probe in "小猪爱你永远一明":
        if probe in chars:
            idx = chars.index(probe)
            on = sum(bin(b).count("1") for b in glyphs[idx])
            print("  抽查 %r：第 %d 个，点亮 %d 个像素" % (probe, idx, on))


if __name__ == "__main__":
    main()
