#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 Adafruit_GFX 的 glcdfont.c 生成 ClockFont.h（5×7 ASCII 0x20–0x7E）。

注意：glcdfont.c 里的字模是从 0x00 开始一共 256 个，每个 5 字节。
要取第 code 个字符就必须用 code*5 去切；早期版本误用 (code-0x20)*5，
导致整张表错位 32 个字符，屏上显示成乱码。

用法：
  F:\\Python313\\python.exe scripts/make_clock_font.py
"""
import re

SRC = r"C:\Users\admin\Documents\Arduino\libraries\Adafruit_GFX_Library\src\glcdfont.c"
DST = r"C:\aquarium\src\firmware\CyberAquariumC3\ClockFont.h"


def main():
    src = open(SRC, encoding="utf-8", errors="ignore").read()
    body = src.split("font[]", 1)[1].split("};", 1)[0]
    nums = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", body)]
    assert len(nums) >= 256 * 5, "字模数量不对：%d" % len(nums)

    lines = [
        "// 由 scripts/make_clock_font.py 从 Adafruit_GFX glcdfont.c 生成，勿手改。",
        "#pragma once",
        "#include <cstdint>",
        "// 5×7 ASCII 字模，下标 = ch - 0x20（共 95 个，0x20..0x7E）；每列一个字节，bit0 在上",
        "static const uint8_t CLOCK_FONT5X7[95][5] = {",
    ]
    for i in range(95):
        code = 0x20 + i
        cols = nums[code * 5: code * 5 + 5]     # 关键：用绝对码位切，不是 i*5
        label = chr(code) if 0x20 < code < 0x7F else " "
        lines.append("  {%s}, // 0x%02X %s" % (",".join("0x%02X" % c for c in cols), code, label))
    lines.append("};")

    open(DST, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")

    # 自检：'0' 应该是 0x3E,0x51,0x49,0x45,0x3E，'!' 应该是 0x00,0x00,0x5F,0x00,0x00
    zero = nums[ord("0") * 5: ord("0") * 5 + 5]
    bang = nums[ord("!") * 5: ord("!") * 5 + 5]
    print("ClockFont.h 已生成，95 个字形")
    print("  自检 '0' =", ["0x%02X" % v for v in zero])
    print("  自检 '!' =", ["0x%02X" % v for v in bang])


if __name__ == "__main__":
    main()
