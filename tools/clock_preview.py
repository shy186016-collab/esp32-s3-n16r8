#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博鱼缸 · 时钟样式示意图渲染器

按设备的真实渲染管线出图，不是美术稿：
  216×216 画布（Adafruit_GFX 同款 5×7 点阵、无抗锯齿图元、无缩放插值）
    → 双线性放大到 240×240（固件 fullScreenFrame::expand 就是这么做的）
    → 颜色全部量化到 RGB565（面板实际能显示的颜色）

所以图上的样子 = 烧进板子后屏幕上的样子，可以直接拿来挑样式。

用法：
  F:\\Python313\\python.exe scripts\\clock_preview.py --out docs\\时钟样式
"""
import argparse
import math
import os
import re

from PIL import Image, ImageDraw, ImageFont

CANVAS = 216          # 固件画布边长
SCREEN = 240          # 面板边长
GLCD = r"C:\Users\admin\Documents\Arduino\libraries\Adafruit_GFX_Library\src\glcdfont.c"
CJK_FONT = r"C:\Windows\Fonts\msyh.ttc"

CJK_CHARS = "周一二三四五六日年月"
CJK_SIZES = (16, 24)


# ----------------------------------------------------------------- 颜色
def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def unpack565(v):
    return (((v >> 11) & 0x1F) << 3, ((v >> 5) & 0x3F) << 2, (v & 0x1F) << 3)


def C(hexcolor):
    """把 #rrggbb / #rgb 变成面板真能显示的颜色（RGB565 往返）。"""
    h = hexcolor.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return unpack565(rgb565(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))


# ----------------------------------------------------------------- 5×7 字库
def load_glcd(path):
    """从 Adafruit glcdfont.c 取出 0x20..0x7E 字模，和固件完全同一份。"""
    src = open(path, encoding="utf-8", errors="ignore").read()
    body = src.split("font[]", 1)[1].split("};", 1)[0]
    nums = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", body)]
    glyphs = {}
    for code in range(0x20, 0x7F):
        cols = nums[code * 5:code * 5 + 5]
        rows = []
        for y in range(7):
            bits = 0
            for x in range(5):
                if cols[x] & (1 << y):
                    bits |= 1 << (4 - x)
            rows.append(bits)
        glyphs[chr(code)] = rows
    return glyphs


def build_cjk(chars, sizes):
    """把汉字压成单色点阵，固件里内嵌的就是这些表。"""
    out = {}
    for size in sizes:
        font = ImageFont.truetype(CJK_FONT, size - 1)
        table = {}
        for ch in chars:
            im = Image.new("L", (size, size), 0)
            ImageDraw.Draw(im).text((0, -1), ch, fill=255, font=font)
            th = 110 if size <= 16 else 115
            rows = []
            for y in range(size):
                bits = 0
                for x in range(size):
                    if im.getpixel((x, y)) > th:
                        bits |= 1 << (size - 1 - x)
                rows.append(bits)
            table[ch] = rows
        out[size] = table
    return out


class Panel:
    """只暴露 Adafruit_GFX 里真实存在的图元：画出什么，屏上就是什么。"""

    def __init__(self, glyphs, cjk):
        self.img = Image.new("RGB", (CANVAS, CANVAS), (0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.glyphs = glyphs
        self.cjk = cjk

    # --- 基础图元 ---
    def fill_rect(self, x, y, w, h, c):
        if w > 0 and h > 0:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], fill=c)

    def rect(self, x, y, w, h, c):
        self.d.rectangle([x, y, x + w - 1, y + h - 1], outline=c)

    def round_rect(self, x, y, w, h, r, c, fill=None):
        box = [x, y, x + w - 1, y + h - 1]
        if fill is None:
            self.d.rounded_rectangle(box, radius=r, outline=c, width=1)
        else:
            self.d.rounded_rectangle(box, radius=r, outline=c, fill=fill, width=1)

    def line(self, x0, y0, x1, y1, c, width=1):
        self.d.line([x0, y0, x1, y1], fill=c, width=width)

    def thick_line(self, x0, y0, x1, y1, c, width):
        """GFX 没有粗线：粗线 = 线段 + 两端圆帽，固件里也是这么写的。"""
        self.d.line([x0, y0, x1, y1], fill=c, width=width)
        r = max(0, width // 2)
        self.d.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=c)
        self.d.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=c)

    def circle(self, cx, cy, r, c, fill=False, width=1):
        box = [cx - r, cy - r, cx + r, cy + r]
        if fill:
            self.d.ellipse(box, fill=c)
        else:
            self.d.ellipse(box, outline=c, width=width)

    def poly(self, pts, c):
        self.d.polygon(pts, fill=c)

    def poly_outline(self, pts, c):
        self.d.polygon(pts, outline=c)

    # --- 5×7 文字 ---
    @staticmethod
    def text_width(s, size=1):
        return len(s) * 6 * size

    def text(self, x, y, s, c, size=1):
        cx = x
        for ch in s:
            rows = self.glyphs.get(ch)
            if rows:
                for gy in range(7):
                    for gx in range(5):
                        if rows[gy] & (1 << (4 - gx)):
                            self.fill_rect(cx + gx * size, y + gy * size, size, size, c)
            cx += 6 * size

    def text_center(self, y, s, c, size=1):
        self.text((CANVAS - self.text_width(s, size)) // 2, y, s, c, size)

    def text_right(self, x_right, y, s, c, size=1):
        self.text(x_right - self.text_width(s, size), y, s, c, size)

    # --- 汉字点阵 ---
    def cjk_char(self, x, y, ch, c, size=24):
        rows = self.cjk.get(size, {}).get(ch)
        if not rows:
            return
        for gy in range(size):
            bits = rows[gy]
            for gx in range(size):
                if bits & (1 << (size - 1 - gx)):
                    self.fill_rect(x + gx, y + gy, 1, 1, c)

    def cjk_text(self, x, y, s, c, size=24):
        for ch in s:
            self.cjk_char(x, y, ch, c, size)
            x += size

    def cjk_center(self, y, s, c, size=24):
        self.cjk_text((CANVAS - len(s) * size) // 2, y, s, c, size)

    # --- 7 段数码管（实心）---
    @staticmethod
    def _ink_shift(mask, w, t):
        """「1」这类只有半边的字，把墨迹居中到字格里，不然整行会偏。"""
        left = bool(mask & 0x30)     # F|E
        right = bool(mask & 0x06)    # B|C
        horiz = bool(mask & 0x49)    # A|G|D
        lo = 0 if (left or horiz) else w - t
        hi = w if (right or horiz) else t
        return int(round(w / 2 - (lo + hi) / 2))

    @staticmethod
    def _hseg(x, y, ln, t):
        ch = t // 2
        return [(x + ch, y), (x + ln - ch, y), (x + ln, y + ch),
                (x + ln - ch, y + t), (x + ch, y + t), (x, y + ch)]

    @staticmethod
    def _vseg(x, y, ln, t):
        ch = t // 2
        return [(x, y + ch), (x + ch, y), (x + t, y + ch),
                (x + t, y + ln - ch), (x + ch, y + ln), (x, y + ln - ch)]

    def _seg(self, x, y, w, h, t, mask, color):
        hh = h // 2
        if mask & 1 << 0:
            self.poly(self._hseg(x, y, w, t), color)
        if mask & 1 << 6:
            self.poly(self._hseg(x, y + hh - t // 2, w, t), color)
        if mask & 1 << 3:
            self.poly(self._hseg(x, y + h - t, w, t), color)
        if mask & 1 << 5:
            self.poly(self._vseg(x, y, hh, t), color)
        if mask & 1 << 1:
            self.poly(self._vseg(x + w - t, y, hh, t), color)
        if mask & 1 << 4:
            self.poly(self._vseg(x, y + hh, hh, t), color)
        if mask & 1 << 2:
            self.poly(self._vseg(x + w - t, y + hh, hh, t), color)

    def seg_digit(self, x, y, w, h, t, mask, color, glow=None, center=True):
        if center:
            x += self._ink_shift(mask, w, t)
        if glow:
            self._seg(x - 2, y - 2, w + 4, h + 4, t + 4, mask, glow)
        self._seg(x, y, w, h, t, mask, color)

    # --- 7 段数码管（细线版）---
    def thin_seg(self, x, y, w, h, t, mask, color, lw=2, center=True):
        if center:
            x += self._ink_shift(mask, w, t)
        ax0, ax1 = x + t, x + w - t
        ya, yg, yd = y + t // 2, y + h // 2, y + h - t // 2
        xl, xr = x + t // 2, x + w - t // 2
        if mask & 1 << 0:
            self.line(ax0, ya, ax1, ya, color, lw)
        if mask & 1 << 6:
            self.line(ax0, yg, ax1, yg, color, lw)
        if mask & 1 << 3:
            self.line(ax0, yd, ax1, yd, color, lw)
        if mask & 1 << 5:
            self.line(xl, y + t, xl, yg - t // 2, color, lw)
        if mask & 1 << 1:
            self.line(xr, y + t, xr, yg - t // 2, color, lw)
        if mask & 1 << 4:
            self.line(xl, yg + t // 2, xl, y + h - t, color, lw)
        if mask & 1 << 2:
            self.line(xr, yg + t // 2, xr, y + h - t, color, lw)

    def outline_seg(self, x, y, w, h, t, mask, color, center=True):
        """空心七段：只描段轮廓，1px 线，适合「极简」那一档。"""
        if center:
            x += self._ink_shift(mask, w, t)
        hh = h // 2
        if mask & 1 << 0:
            self.poly_outline(self._hseg(x, y, w, t), color)
        if mask & 1 << 6:
            self.poly_outline(self._hseg(x, y + hh - t // 2, w, t), color)
        if mask & 1 << 3:
            self.poly_outline(self._hseg(x, y + h - t, w, t), color)
        if mask & 1 << 5:
            self.poly_outline(self._vseg(x, y, hh, t), color)
        if mask & 1 << 1:
            self.poly_outline(self._vseg(x + w - t, y, hh, t), color)
        if mask & 1 << 4:
            self.poly_outline(self._vseg(x, y + hh, hh, t), color)
        if mask & 1 << 2:
            self.poly_outline(self._vseg(x + w - t, y + hh, hh, t), color)

    # --- 输出 ---
    def save(self, path):
        self.img.resize((SCREEN, SCREEN), Image.BILINEAR).resize(
            (SCREEN * 3, SCREEN * 3), Image.NEAREST).save(path)


SEG7 = {
    "0": 0b0111111, "1": 0b0000110, "2": 0b1011011, "3": 0b1001111,
    "4": 0b1100110, "5": 0b1101101, "6": 0b1111101, "7": 0b0000111,
    "8": 0b1111111, "9": 0b1101111, "-": 0b1000000, " ": 0,
}

# ----------------------------------------------------------------- 样式
DAY = "2027-01-01"
WEEK = "周五"
TIME = (12, 31, 12)


def seg_row(p, y, text, w, h, t, color, glow=None, gap=8, colon=14):
    """一行「HH:MM」，返回四位数字的 x 列表。"""
    total = 4 * w + 3 * gap + colon
    x0 = (CANVAS - total) // 2
    xs = [x0, x0 + w + gap,
          x0 + 2 * (w + gap) + colon + gap,
          x0 + 3 * (w + gap) + colon + gap]
    for x, ch in zip(xs, text):
        p.seg_digit(x, y, w, h, t, SEG7[ch], color, glow=glow)
    return xs, x0 + 2 * (w + gap)


def style_neon(p):
    """S1 霓虹七段：实心七段 + 发光描边，冒号每秒闪，底部当天进度条。"""
    acc, dim = C("#3ff2d0"), C("#0b5a4e")
    h, m, s = TIME
    p.text_center(14, DAY, dim, 2)
    _, colon_x = seg_row(p, 48, "%02d%02d" % (h, m), 34, 78, 8, acc, glow=dim)
    if s % 2 == 0:
        p.fill_rect(colon_x + 4, 48 + 20, 7, 7, acc)
        p.fill_rect(colon_x + 4, 48 + 52, 7, 7, acc)
    p.text_center(138, "%02d" % s, acc, 3)
    p.cjk_center(168, WEEK, dim, 24)
    done = (h * 3600 + m * 60 + s) / 86400.0
    p.fill_rect(24, 204, CANVAS - 48, 3, C("#102a26"))
    p.fill_rect(24, 204, max(1, int((CANVAS - 48) * done)), 3, acc)


def style_minimal(p):
    """S2 极简细段：2px 细线七段 + 大量留白，只在角落写日期和秒。"""
    fg, dim, acc = C("#eef3f5"), C("#5a6872"), C("#7fd6c4")
    h, m, s = TIME
    p.text(14, 18, DAY, fg, 2)
    p.cjk_text(CANVAS - 14 - len(WEEK) * 16, 16, WEEK, dim, 16)

    w, hgt, t = 36, 78, 5
    gap, colon = 9, 18
    total = 4 * w + 3 * gap + colon
    x0, y = (CANVAS - total) // 2, 62
    xs = [x0, x0 + w + gap,
          x0 + 2 * (w + gap) + colon + gap,
          x0 + 3 * (w + gap) + colon + gap]
    colon_x = x0 + 2 * (w + gap)
    for x, ch in zip(xs[:2], "%02d" % h):
        p.seg_digit(x, y, w, hgt, t, SEG7[ch], fg)
    for x, ch in zip(xs[2:], "%02d" % m):
        p.seg_digit(x, y, w, hgt, t, SEG7[ch], fg)
    p.circle(colon_x + 9, y + hgt // 3, 3, acc, fill=True)
    p.circle(colon_x + 9, y + hgt * 2 // 3, 3, acc, fill=True)

    p.text(14, 156, "SEC", dim, 1)
    p.text_right(CANVAS - 14, 150, "%02d" % s, acc, 3)
    p.fill_rect(14, 188, CANVAS - 28, 1, dim)
    p.text(14, 198, "CYBER AQUARIUM", dim, 1)


def style_ring(p):
    """S3 双环指针：外环 60 格跑秒，内圈刻度，三针 + 底部数字。"""
    acc, fg, dim = C("#ffcf6b"), C("#e8f2ef"), C("#26404a")
    cx, cy = CANVAS // 2, 90
    h, m, s = TIME

    p.circle(cx, cy, 74, dim, width=1)
    for i in range(60):
        a = math.radians(i * 6 - 90)
        col = acc if i == s else (C("#6f6031") if i < s else dim)
        rr = 3 if i % 5 == 0 else 2
        p.circle(int(cx + 66 * math.cos(a)), int(cy + 66 * math.sin(a)), rr, col, fill=True)
    for i in range(12):
        a = math.radians(i * 30 - 90)
        r0, r1 = (50, 58) if i % 3 == 0 else (54, 58)
        p.line(int(cx + r0 * math.cos(a)), int(cy + r0 * math.sin(a)),
               int(cx + r1 * math.cos(a)), int(cy + r1 * math.sin(a)), fg, 2)

    def hand(deg, length, width, col):
        a = math.radians(deg - 90)
        p.thick_line(cx, cy, int(cx + length * math.cos(a)),
                     int(cy + length * math.sin(a)), col, width)

    hand((h % 12) * 30 + m * 0.5, 34, 6, fg)
    hand(m * 6 + s * 0.1, 48, 4, fg)
    hand(s * 6, 52, 2, acc)
    p.circle(cx, cy, 4, acc, fill=True)
    p.circle(cx, cy, 2, C("#000000"), fill=True)

    p.text_center(172, "%02d:%02d:%02d" % TIME, fg, 2)
    p.text_center(196, DAY, dim, 1)


def style_flip(p):
    """S4 翻牌：两块大卡片，中缝分割，秒变化触发翻页动画。"""
    card, edge, num = C("#12181c"), C("#2b3a42"), C("#f0e6d2")
    acc, dim = C("#e2785a"), C("#6b7a83")
    h, m, s = TIME

    def card_pair(x, y, w, hh, text):
        p.round_rect(x, y, w, hh, 8, edge, fill=card)
        p.fill_rect(x + 2, y + hh // 2, w - 4, 2, C("#000000"))
        p.line(x + 2, y + hh // 2 - 1, x + w - 3, y + hh // 2 - 1, C("#2f4048"), 1)
        dw, dh, t = 28, 50, 7
        tw = len(text) * dw + (len(text) - 1) * 6
        gx = x + (w - tw) // 2
        gy = y + (hh - dh) // 2
        for ch in text:
            p.seg_digit(gx, gy, dw, dh, t, SEG7[ch], num, center=False)
            gx += dw + 6

    card_pair(6, 42, 100, 104, "%02d" % h)
    card_pair(110, 42, 100, 104, "%02d" % m)
    p.text_center(16, DAY, dim, 2)
    p.cjk_text(14, 160, WEEK, dim, 24)
    p.text_right(CANVAS - 14, 156, "%02d" % s, acc, 3)
    p.fill_rect(24, 200, CANVAS - 48, 2, C("#1d262c"))
    p.fill_rect(24, 200, int((CANVAS - 48) * (s / 60.0)), 2, acc)


def style_pixel(p):
    """S5 像素点阵：5×7 圆点阵，老式 LED 广告牌质感。"""
    amber, dim = C("#ffb43c"), C("#7a5215")
    h, m, s = TIME
    scale, gap = 5, 1
    cellw = 5 * scale + 4 * gap
    adv = cellw + 8
    colon_w = 16
    total = 2 * adv + colon_w + 2 * adv
    x0 = (CANVAS - total) // 2

    def dots(x, y, text):
        cx = x
        for ch in text:
            rows = p.glyphs[ch]
            for gy in range(7):
                for gx in range(5):
                    if rows[gy] & (1 << (4 - gx)):
                        px = cx + gx * (scale + gap)
                        py = y + gy * (scale + gap)
                        p.circle(px + scale // 2, py + scale // 2, scale // 2, amber, fill=True)
            cx += adv

    y = 44
    dots(x0, y, "%02d" % h)
    cx = x0 + 2 * adv + colon_w // 2
    for dy in (15, 31):
        p.circle(cx, y + dy, scale // 2, amber, fill=True)
    dots(x0 + 2 * adv + colon_w, y, "%02d" % m)

    p.text_center(134, DAY, dim, 2)
    p.cjk_center(160, WEEK, amber, 24)
    if s % 2 == 0:
        p.circle(26, 24, 5, amber, fill=True)
    p.text_right(CANVAS - 24, 20, "%02d" % s, amber, 2)


def style_terminal(p):
    """S6 赛博终端：等宽信息流 + 扫描线，时间和运行状态同屏。"""
    green, dim, head = C("#7ef0a6"), C("#1f5c39"), C("#c9f7d8")
    h, m, s = TIME
    p.text(8, 8, "SYS//CYBER-CLOCK v0.20", dim, 1)
    p.text_right(CANVAS - 8, 8, "SYNC", green, 1)
    p.text_center(30, DAY, head, 2)
    p.text_center(58, "%02d:%02d:%02d" % TIME, green, 3)
    p.cjk_center(94, WEEK, head, 16)

    p.fill_rect(8, 118, CANVAS - 16, 1, dim)
    p.text(10, 128, "UPTIME  00:12:31", dim, 1)
    p.text(10, 142, "FPS 20.0  HEAP 262K", dim, 1)
    p.text(10, 156, "AP CyberFishS3-A1B2", dim, 1)
    p.text(10, 170, "IP 192.168.4.1 RSSI --", dim, 1)

    for i in range(32):
        p.fill_rect(10 + i * 6, 192, 4, 9, green if i < s // 2 else C("#123a24"))

    # 扫描线：每 4 行压暗一次，模拟 CRT
    for y in range(0, CANVAS, 4):
        for x in range(CANVAS):
            r, g, b = p.img.getpixel((x, y))
            p.img.putpixel((x, y), (r * 3 // 4, g * 3 // 4, b * 3 // 4))


# ==================== 赛博科幻组 S7–S12 ====================

def _rnd(seed):
    """确定性伪随机：同一 seed 每次出同一张图，固件里也能照抄。"""
    x = (seed * 1103515245 + 12345) & 0x7FFFFFFF
    return (x >> 8) & 0x7FFF


def _crumbs(p, y, color, n=14, w=6):
    """一排零碎刻度，做「数据流」质感。"""
    for i in range(n):
        x = 8 + i * (CANVAS - 16) // n
        p.fill_rect(x, y, w if i % 3 else 2, 1, color)


def _seg_ends(x, y, w, h, t, mask):
    """返回被点亮的那几段的端点，用来在端点打 PCB 焊盘。"""
    pts = set()
    hh = h // 2
    if mask & 1 << 0:
        pts |= {(x + t, y + t // 2), (x + w - t, y + t // 2)}
    if mask & 1 << 6:
        pts |= {(x + t, y + hh), (x + w - t, y + hh)}
    if mask & 1 << 3:
        pts |= {(x + t, y + h - t // 2), (x + w - t, y + h - t // 2)}
    if mask & 1 << 5:
        pts |= {(x + t // 2, y + t), (x + t // 2, y + hh)}
    if mask & 1 << 1:
        pts |= {(x + w - t // 2, y + t), (x + w - t // 2, y + hh)}
    if mask & 1 << 4:
        pts |= {(x + t // 2, y + hh), (x + t // 2, y + h - t)}
    if mask & 1 << 2:
        pts |= {(x + w - t // 2, y + hh), (x + w - t // 2, y + h - t)}
    return pts


def style_hologram(p):
    """S7 全息投影：RGB 色散重影 + 扫描线 + 四角括号 + 故障条。"""
    cy, dim, red, blue = C("#5ff2ff"), C("#0d3b44"), C("#4a1520"), C("#152a52")
    grid = C("#08171c")
    h, m, s = TIME

    for y in range(0, CANVAS, 3):
        p.line(0, y, CANVAS, y, grid, 1)
    for x in range(0, CANVAS, 24):
        p.line(x, 0, x, CANVAS, grid, 1)

    w, hgt, t = 34, 64, 8
    gap, colon = 9, 15
    xs = [(CANVAS - (4 * w + 3 * gap + colon)) // 2 + k * (w + gap)
          for k in range(2)] + [0, 0]
    x0 = (CANVAS - (4 * w + 3 * gap + colon)) // 2
    xs = [x0, x0 + w + gap,
          x0 + 2 * (w + gap) + colon + gap,
          x0 + 3 * (w + gap) + colon + gap]
    text = "%02d%02d" % (h, m)
    y = 58
    for dx, col in ((-2, red), (2, blue), (0, cy)):
        for x, ch in zip(xs, text):
            p.thin_seg(x + dx, y, w, hgt, t, SEG7[ch], col, lw=3)

    # 冒号
    if s % 2 == 0:
        p.fill_rect(x0 + 2 * (w + gap) + 4, y + 16, 6, 6, cy)
        p.fill_rect(x0 + 2 * (w + gap) + 4, y + 42, 6, 6, cy)

    # 四角括号
    for cx, cyy, sx, sy in ((6, 6, 1, 1), (209, 6, -1, 1), (6, 209, 1, -1), (209, 209, -1, -1)):
        p.line(cx, cyy, cx + sx * 20, cyy, cy, 2)
        p.line(cx, cyy, cx, cyy + sy * 20, cy, 2)

    p.text(30, 14, "HOLO//SYNC  98.4%", dim, 1)
    if s % 2 == 0:
        p.circle(186, 17, 3, C("#ff5470"), fill=True)
        p.text(192, 14, "REC", C("#ff5470"), 1)
    p.text_center(132, "%02d" % s, cy, 3)
    p.text_center(160, DAY, dim, 1)
    _crumbs(p, 178, dim, 12, 8)
    p.text_center(190, "CH-07  PHASE LOCK", dim, 1)
    # 两条故障亮带
    p.fill_rect(0, 46, 52, 2, dim)
    p.fill_rect(CANVAS - 60, 120, 60, 2, dim)
    p.fill_rect(20, 148, 34, 2, dim)


def style_core(p):
    """S8 数据核心：同心环 + 60 格秒刻度 + 每秒钟跳的虚线环。"""
    acc, mid, dim = C("#77d4ff"), C("#2a7fa8"), C("#12384a")
    cx, cy = CANVAS // 2, 102
    h, m, s = TIME

    p.circle(cx, cy, 84, dim, width=1)
    p.circle(cx, cy, 74, dim, width=1)
    p.circle(cx, cy, 56, C("#0d2733"), width=1)

    for i in range(60):
        a = math.radians(i * 6 - 90)
        r0, r1 = (77, 83) if i % 5 == 0 else (80, 83)
        col = acc if i == s else (mid if i < s else dim)
        p.line(int(cx + r0 * math.cos(a)), int(cy + r0 * math.sin(a)),
               int(cx + r1 * math.cos(a)), int(cy + r1 * math.sin(a)),
               col, 2 if i == s else 1)

    for i in range(12):
        a0 = math.radians(i * 30 + s * 6 - 90)
        a1 = math.radians(i * 30 + s * 6 - 90 + 16)
        p.line(int(cx + 64 * math.cos(a0)), int(cy + 64 * math.sin(a0)),
               int(cx + 64 * math.cos(a1)), int(cy + 64 * math.sin(a1)),
               acc if i == s % 12 else mid, 2)

    p.text_center(84, "%02d:%02d" % (h, m), acc, 3)
    p.text_center(110, "%02d" % s, acc, 2)
    p.text_center(132, DAY, mid, 1)
    p.circle(cx, cy - 40, 2, acc, fill=(s % 2 == 0))

    p.text(18, 5, "CORE STABLE", mid, 1)
    p.text_right(CANVAS - 18, 5, "TEM 36.2C", dim, 1)
    p.text(18, 194, "REACTOR 07", dim, 1)
    p.text_right(CANVAS - 18, 194, "LOAD 41%", dim, 1)


def style_arcade(p):
    """S9 霓虹街机：城市剪影 + 霓虹描边数字 + 斜雨。"""
    pink, cyan, dark = C("#ff4fd8"), C("#4fe3ff"), C("#2a0a2e")
    h, m, s = TIME

    # 天幕：横向暗色带，越往上越黑
    for i, y in enumerate(range(0, 150, 5)):
        t = i / 30.0
        p.fill_rect(0, y, CANVAS, 5,
                    (int(6 + 26 * t), int(2 + 8 * t), int(16 + 30 * t)))

    # 城市剪影
    heights = [46, 72, 54, 88, 62, 96, 50, 74]
    x = 0
    for k, hh in enumerate(heights):
        w = 27
        p.fill_rect(x, CANVAS - hh, w, hh, C("#0d0510"))
        p.line(x, CANVAS - hh, x + w - 1, CANVAS - hh, pink if k % 2 else dark, 1)
        for wy in range(CANVAS - hh + 8, CANVAS - 8, 12):
            for wx in range(x + 5, x + w - 5, 8):
                if _rnd(k * 31 + wy) % 3 == 0:
                    p.fill_rect(wx, wy, 2, 2, cyan if _rnd(wy) % 2 else pink)
        x += w

    # 斜雨
    for i in range(26):
        rx = _rnd(i * 13) % CANVAS
        ry = _rnd(i * 29) % 130
        p.line(rx, ry, rx - 3, ry + 9, C("#26403f"), 1)

    # 霓虹时间
    w, hgt, t = 34, 60, 8
    gap, colon = 9, 14
    x0 = (CANVAS - (4 * w + 3 * gap + colon)) // 2
    xs = [x0, x0 + w + gap,
          x0 + 2 * (w + gap) + colon + gap,
          x0 + 3 * (w + gap) + colon + gap]
    for x, ch in zip(xs, "%02d%02d" % (h, m)):
        p.seg_digit(x, 34, w, hgt, t, SEG7[ch], pink, glow=dark)
    if s % 2 == 0:
        p.fill_rect(x0 + 2 * (w + gap) + 4, 52, 6, 6, cyan)
        p.fill_rect(x0 + 2 * (w + gap) + 4, 72, 6, 6, cyan)

    p.text_center(14, "NEO KOWLOON 2077", cyan, 1)
    p.text_center(104, "%02d SEC" % s, cyan, 1)
    p.text_center(118, DAY, cyan, 1)


def style_circuit(p):
    """S10 电路板：网格 + 90° 走线 + 焊盘化的七段数字。"""
    sig, dim, pad = C("#6ef08a"), C("#0d2a15"), C("#d8ffe4")
    grid = C("#0a1f10")
    h, m, s = TIME

    for x in range(0, CANVAS, 18):
        p.line(x, 0, x, CANVAS, grid, 1)
    for y in range(0, CANVAS, 18):
        p.line(0, y, CANVAS, y, grid, 1)

    # 走线：拐直角，末端点焊盘
    traces = [
        [(0, 30), (54, 30), (54, 12), (216, 12)],
        [(0, 186), (72, 186), (72, 204), (216, 204)],
        [(12, 0), (12, 60), (30, 78), (30, 216)],
        [(204, 0), (204, 54), (186, 72), (186, 216)],
    ]
    for pts in traces:
        for i in range(len(pts) - 1):
            p.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], dim, 2)
        p.circle(pts[-1][0], pts[-1][1], 3, pad, fill=True)

    w, hgt, t = 32, 74, 7
    gap, colon = 8, 14
    x0 = (CANVAS - (4 * w + 3 * gap + colon)) // 2
    xs = [x0, x0 + w + gap,
          x0 + 2 * (w + gap) + colon + gap,
          x0 + 3 * (w + gap) + colon + gap]
    for x, ch in zip(xs, "%02d%02d" % (h, m)):
        mask = SEG7[ch]
        p.thin_seg(x, 58, w, hgt, t, mask, sig, lw=3)
        gx = x + Panel._ink_shift(mask, w, t)      # 和 thin_seg 的居中对齐保持一致
        for px, py in _seg_ends(gx, 58, w, hgt, t, mask):
            p.circle(px, py, 2, pad, fill=True)
    if s % 2 == 0:
        p.fill_rect(x0 + 2 * (w + gap) + 4, 70, 6, 6, sig)
        p.fill_rect(x0 + 2 * (w + gap) + 4, 108, 6, 6, sig)

    p.text(22, 40, "U1  ESP32-S3", dim, 1)
    p.text_right(CANVAS - 22, 40, "CLK 240MHz", dim, 1)
    p.text(22, 152, "%02d SEC" % s, sig, 2)
    p.text_right(CANVAS - 22, 156, DAY, dim, 1)
    p.text_center(176, "REV 0.20  /  QIO 16M", dim, 1)


def style_matrix(p):
    """S11 故障矩阵：数据雨背景 + 亮绿主时间 + 一条错位故障带。"""
    green, dim, fade = C("#4dff88"), C("#0f3a1e"), C("#0a2513")
    h, m, s = TIME

    for col in range(0, CANVAS, 13):
        seed = col * 7 + 3
        top = _rnd(seed) % 150
        for k in range(20):
            y = top + k * 7 - 40
            if y < -6 or y > CANVAS:
                continue
            ch = "0123456789ABCDEF"[_rnd(seed + k) % 16]
            p.text(col, y, ch, green if k < 2 else (dim if k < 8 else fade), 1)

    p.fill_rect(6, 66, CANVAS - 12, 84, C("#000000"))
    p.fill_rect(6, 66, CANVAS - 12, 1, dim)
    p.fill_rect(6, 149, CANVAS - 12, 1, dim)
    p.text_center(76, "%02d:%02d:%02d" % TIME, green, 3)
    p.text_center(112, DAY, dim, 1)
    p.text_center(126, "SIGNAL 100%  LOCKED", fade, 1)

    # 故障带：一条错位的横条
    p.fill_rect(0, 34, CANVAS, 5, C("#123a20"))
    for i in range(0, CANVAS, 8):
        p.fill_rect(i + (s % 4), 34, 5, 5, green if i % 24 == 0 else C("#1c5c33"))


def style_hud(p):
    """S12 赛博 HUD：四角括号 + 大号等宽时间 + 两侧仪表。"""
    acc, mid, dim, warn = C("#7ef0ff"), C("#2b7f92"), C("#153540"), C("#ff9d4d")
    h, m, s = TIME
    L = 24
    for x, y, sx, sy in ((5, 5, 1, 1), (210, 5, -1, 1), (5, 210, 1, -1), (210, 210, -1, -1)):
        p.line(x, y, x + sx * L, y, acc, 2)
        p.line(x, y, x, y + sy * L, acc, 2)

    p.text(34, 12, "SYS.OK", acc, 1)
    p.text(84, 12, "PWR 5.02V", dim, 1)
    p.text_right(182, 12, "LINK", acc, 1)
    p.line(34, 26, 182, 26, dim, 1)

    p.text_center(52, "%02d:%02d" % (h, m), acc, 5)

    p.text(34, 112, "SEC", dim, 1)
    p.text_right(182, 104, "%02d" % s, warn, 4)

    for i in range(10):
        y = 120 + i * 6
        on = i < 7
        p.fill_rect(34, y, 14 if on else 6, 3, acc if on else dim)
    p.line(34, 182, 182, 182, dim, 1)
    p.text(34, 190, DAY, dim, 1)
    p.text_right(182, 190, "GPS LOCK", dim, 1)
    p.circle(108, 104, 2, acc, fill=(s % 2 == 0))


STYLES = [
    ("S1", "霓虹七段", "neon", style_neon,
     "实心七段 + 发光描边，冒号每秒闪，底部当天进度条。最像电子钟，一眼可读。"),
    ("S2", "极简细线", "minimal", style_minimal,
     "2px 细段 + 大量留白，只在角落写日期和秒。最安静，适合当摆件。"),
    ("S3", "双环指针", "ring", style_ring,
     "外环 60 格跑秒，内圈刻度，三根指针 + 底部数字。机械感强，秒针连续走动。"),
    ("S4", "翻牌卡片", "flip", style_flip,
     "两块翻牌卡片显示时/分，秒变化触发翻页。复古机场牌气质。"),
    ("S5", "像素点阵", "pixel", style_pixel,
     "5×7 圆点阵，琥珀色，老式 LED 广告牌质感。"),
    ("S6", "赛博终端", "terminal", style_terminal,
     "等宽信息流 + 扫描线，可同时显示运行状态，和鱼缸赛博主题最搭。"),
    ("S7", "全息投影", "hologram", style_hologram,
     "RGB 色散重影 + 扫描线 + 四角括号 + 故障亮带。全息投影仪质感。"),
    ("S8", "数据核心", "core", style_core,
     "同心环 + 60 格秒刻度 + 每秒跳一格的虚线环，像反应堆读数。"),
    ("S9", "霓虹街机", "arcade", style_arcade,
     "城市剪影 + 粉紫霓虹描边数字 + 斜雨，赛博朋克夜景。"),
    ("S10", "电路板", "circuit", style_circuit,
     "网格 + 直角走线 + 焊盘化数字，时间像长在 PCB 上。"),
    ("S11", "故障矩阵", "matrix", style_matrix,
     "数据雨背景 + 亮绿主时间 + 一条错位故障带，黑客帝国感。"),
    ("S12", "赛博 HUD", "hud", style_hud,
     "四角括号 + 大号等宽时间 + 左侧仪表柱，座舱仪表盘。"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"F:\esp32调试区\docs\时钟样式")
    ap.add_argument("--glcd", default=GLCD)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    glyphs = load_glcd(args.glcd)
    cjk = build_cjk(CJK_CHARS, CJK_SIZES)
    print("字模：5×7 %d 个字符，汉字点阵 %s，共 %d 字形（%d 字节）"
          % (len(glyphs), "/".join("%d×%d" % (s, s) for s in CJK_SIZES),
             len(CJK_CHARS) * len(CJK_SIZES),
             sum(s * s // 8 * len(CJK_CHARS) for s in CJK_SIZES)))

    for code, name, slug, fn, _desc in STYLES:
        p = Panel(glyphs, cjk)
        fn(p)
        path = os.path.join(args.out, "%s-%s.png" % (code, slug))
        p.save(path)
        print("  %s %-6s → %s" % (code, name, os.path.basename(path)))

    make_sheet(args.out, STYLES, "对比图.png", "全部 12 种")
    cyber = STYLES[6:]          # S7–S12 是赛博科幻组
    make_sheet(args.out, cyber, "对比图-赛博.png", "赛博科幻 6 种")


def make_sheet(out_dir, items, filename, title=""):
    """把若干张图拼成一张对比总图，方便一次挑完。"""
    cell, pad, bar = 480, 16, 92
    cols = 3
    rows = (len(items) + cols - 1) // cols
    head = 46 if title else 0
    W = pad + cols * (cell + pad)
    H = head + pad + rows * (cell + bar + pad)
    sheet = Image.new("RGB", (W, H), (10, 14, 18))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(CJK_FONT, 22)
    small = ImageFont.truetype(CJK_FONT, 15)
    if title:
        d.text((pad + 2, 10), title, fill=(120, 232, 210), font=font)

    for i, (code, name, slug, _fn, desc) in enumerate(items):
        r, c = divmod(i, cols)
        x = pad + c * (cell + pad)
        y = head + pad + r * (cell + bar + pad)
        shot = Image.open(os.path.join(out_dir, "%s-%s.png" % (code, slug)))
        sheet.paste(shot.resize((cell, cell), Image.LANCZOS), (x, y))
        d.rectangle([x, y, x + cell - 1, y + cell - 1], outline=(40, 52, 62))
        d.text((x + 4, y + cell + 8), "%s  %s" % (code, name), fill=(168, 229, 214), font=font)
        line = desc
        while line:
            cut = len(line)
            while cut > 1 and small.getlength(line[:cut]) > cell - 8:
                cut -= 1
            d.text((x + 4, y + cell + 40 + (0 if cut == len(line) else 0)), line[:cut],
                   fill=(140, 156, 168), font=small)
            line = line[cut:]
            if line:
                d.text((x + 4, y + cell + 58), line[:40], fill=(140, 156, 168), font=small)
                break

    path = os.path.join(out_dir, filename)
    sheet.save(path)
    print("对比总图 → %s" % os.path.basename(path))


if __name__ == "__main__":
    main()
