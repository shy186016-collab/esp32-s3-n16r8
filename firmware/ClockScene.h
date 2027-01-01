#pragma once
// 数据核心时钟（S8）+ 开机「进入视角」动画。
// 全部画在 216×216 的 RGB565 画布上，再由 fullScreenFrame::expand() 放大到 240。
// 只依赖 5×7 点阵（ClockFont.h），不引入额外字库。
#include <Arduino.h>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cmath>
#include "ClockFont.h"
#include "CjkFont.h"

namespace clockcore {

constexpr int kSize = 216;
constexpr int kCx = kSize / 2;
constexpr int kCy = 102;
constexpr int kROut = 84, kRTick = 77, kRIn = 74, kRCore = 56;
constexpr float kPi = 3.14159265f;
constexpr uint32_t kAnimMs = 1400;
constexpr uint32_t kAnimFrameMs = 40;

constexpr uint16_t rgb565(int r, int g, int b) {
  return (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
}
constexpr uint16_t kAcc = rgb565(0x77, 0xd4, 0xff);
constexpr uint16_t kMid = rgb565(0x2a, 0x7f, 0xa8);
constexpr uint16_t kDim = rgb565(0x12, 0x38, 0x4a);
constexpr uint16_t kDark = rgb565(0x0d, 0x27, 0x33);
constexpr uint16_t kPink = rgb565(0xff, 0x6b, 0x8a);
constexpr uint16_t kGood = rgb565(0x7d, 0xff, 0xb0);
constexpr uint16_t kWarn = rgb565(0xff, 0x9d, 0x4d);
constexpr uint16_t kWhite = 0xFFFF;

// ---------------------------------------------------------------- 画布图元
inline void px(uint16_t *b, int x, int y, uint16_t c) {
  if ((unsigned)x < (unsigned)kSize && (unsigned)y < (unsigned)kSize) b[y * kSize + x] = c;
}

inline void fillRect(uint16_t *b, int x, int y, int w, int h, uint16_t c) {
  for (int j = 0; j < h; ++j) {
    const int yy = y + j;
    if ((unsigned)yy >= (unsigned)kSize) continue;
    for (int i = 0; i < w; ++i) {
      const int xx = x + i;
      if ((unsigned)xx < (unsigned)kSize) b[yy * kSize + xx] = c;
    }
  }
}

inline void circle(uint16_t *b, int cx, int cy, int r, uint16_t c) {
  if (r < 1) return;
  int x = r, y = 0, err = 1 - r;
  while (x >= y) {
    px(b, cx + x, cy + y, c); px(b, cx + y, cy + x, c);
    px(b, cx - y, cy + x, c); px(b, cx - x, cy + y, c);
    px(b, cx - x, cy - y, c); px(b, cx - y, cy - x, c);
    px(b, cx + y, cy - x, c); px(b, cx + x, cy - y, c);
    ++y;
    if (err < 0) err += 2 * y + 1;
    else { --x; err += 2 * (y - x) + 1; }
  }
}

inline void dot(uint16_t *b, int cx, int cy, int r, uint16_t c) {
  for (int dy = -r; dy <= r; ++dy)
    for (int dx = -r; dx <= r; ++dx)
      if (dx * dx + dy * dy <= r * r) px(b, cx + dx, cy + dy, c);
}

// 小爱心：两个圆瓣 + 一个收尖的三角，纯图形，不占字库
inline void heart(uint16_t *b, int cx, int cy, int w, uint16_t c) {
  const int r = w / 4 > 1 ? w / 4 : 2;
  const int top = cy - w / 2 + r;
  dot(b, cx - w / 4, top, r, c);
  dot(b, cx + w / 4, top, r, c);
  const int y0 = top + r / 2;
  const int y1 = cy + w / 2;
  for (int y = y0; y <= y1; ++y) {
    const float t = (y1 > y0) ? (float)(y - y0) / (float)(y1 - y0) : 1.0f;
    const int half = (int)((w / 2.0f) * (1.0f - t));
    if (half > 0) fillRect(b, cx - half, y, half * 2 + 1, 1, c);
  }
}

// ---------------------------------------------------------------- 汉字
// GB2312 一级字表按码位升序存放，二分查找
inline const uint8_t *cjkGlyph(uint32_t cp) {
  int lo = 0, hi = CJK_COUNT - 1;
  while (lo <= hi) {
    const int mid = (lo + hi) / 2;
    const uint16_t c = CJK_CHARS[mid];
    if (c == cp) return CJK_GLYPHS[mid];
    if (c < cp) lo = mid + 1; else hi = mid - 1;
  }
  return nullptr;
}

inline void cjkDraw(uint16_t *b, int x, int y, const uint8_t *g, uint16_t c) {
  for (int row = 0; row < 16; ++row) {
    const uint16_t bits = (uint16_t)((g[row * 2] << 8) | g[row * 2 + 1]);
    if (!bits) continue;
    for (int col = 0; col < 16; ++col)
      if (bits & (1u << (15 - col))) px(b, x + col, y + row, c);
  }
}

// 解一个 UTF-8 字符，i 前移；非法序列返回 0xFFFD
inline uint32_t utf8Next(const char *s, int &i) {
  const unsigned char c = (unsigned char)s[i];
  if (!c) return 0;
  uint32_t cp;
  int extra;
  if (c < 0x80) { cp = c; extra = 0; }
  else if ((c >> 5) == 0x6) { cp = c & 0x1F; extra = 1; }
  else if ((c >> 4) == 0xE) { cp = c & 0x0F; extra = 2; }
  else if ((c >> 3) == 0x1E) { cp = c & 0x07; extra = 3; }
  else { ++i; return 0xFFFD; }
  ++i;
  for (int k = 0; k < extra; ++k) {
    if (!s[i]) return 0xFFFD;
    cp = (cp << 6) | ((unsigned char)s[i] & 0x3F);
    ++i;
  }
  return cp;
}

inline void line(uint16_t *b, int x0, int y0, int x1, int y1, uint16_t c, int th = 1) {
  int dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1;
  int dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
  int err = dx + dy;
  for (;;) {
    if (th <= 1) px(b, x0, y0, c); else dot(b, x0, y0, th / 2, c);
    if (x0 == x1 && y0 == y1) break;
    const int e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}

// 5×7 点阵字符：字模列优先、bit0 在上，和 Adafruit GFX 完全一致
inline void glyph(uint16_t *b, int x, int y, char c, uint16_t col, int size = 1) {
  if (c < 0x20 || c > 0x7E) c = ' ';
  const uint8_t *g = CLOCK_FONT5X7[c - 0x20];
  for (int gx = 0; gx < 5; ++gx)
    for (int gy = 0; gy < 7; ++gy)
      if (g[gx] & (1 << gy)) fillRect(b, x + gx * size, y + gy * size, size, size, col);
}

inline int textWidth(const char *s, int size = 1) { return (int)strlen(s) * 6 * size; }

inline void text(uint16_t *b, int x, int y, const char *s, uint16_t col, int size = 1) {
  for (; *s; ++s, x += 6 * size) glyph(b, x, y, *s, col, size);
}

inline void textRight(uint16_t *b, int xRight, int y, const char *s, uint16_t col, int size = 1) {
  text(b, xRight - textWidth(s, size), y, s, col, size);
}

inline void textCenter(uint16_t *b, int y, const char *s, uint16_t col, int size = 1) {
  text(b, (kSize - textWidth(s, size)) / 2, y, s, col, size);
}

inline uint16_t mix(uint16_t a, uint16_t b, float t) {
  if (t <= 0) return a;
  if (t >= 1) return b;
  const int ar = (a >> 11) & 0x1F, ag = (a >> 5) & 0x3F, ab = a & 0x1F;
  const int br = (b >> 11) & 0x1F, bg = (b >> 5) & 0x3F, bb = b & 0x1F;
  const int r = ar + (int)((br - ar) * t);
  const int g = ag + (int)((bg - ag) * t);
  const int bl = ab + (int)((bb - ab) * t);
  return (uint16_t)((r << 11) | (g << 5) | bl);
}

inline float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

inline float easeBack(float t) {
  t = clamp01(t);
  const float c1 = 1.70158f, c3 = 2.70158f;
  const float u = t - 1;
  return 1 + c3 * u * u * u + c1 * u * u;
}

inline uint32_t prng(uint32_t seed) {
  uint32_t x = (seed * 1103515245u + 12345u) & 0x7FFFFFFFu;
  return (x >> 8) & 0x7FFF;
}

// ---------------------------------------------------------------- 场景
struct DateTime { int year, month, day, hour, minute, second; };

class Scene {
 public:
  // 网页把手机的系统时间推过来；epoch 是 UTC 秒，显示时按东八区 +8h。
  void setEpoch(uint32_t epoch) {
    epoch_ = epoch;
    baseMs_ = millis();
    valid_ = true;
    dirty_ = true;
  }

  // 左下角签名：左右两段文字 + 中间那颗爱心。都由网页改，存 NVS。
  void setSignature(const char *left, const char *right, uint8_t heartSize, uint16_t heartColor) {
    strncpy(sigLeft_, left, sizeof(sigLeft_) - 1);
    sigLeft_[sizeof(sigLeft_) - 1] = 0;
    strncpy(sigRight_, right, sizeof(sigRight_) - 1);
    sigRight_[sizeof(sigRight_) - 1] = 0;
    heartSize_ = heartSize;
    heartColor_ = heartColor;
    dirty_ = true;
  }
  const char *sigLeft() const { return sigLeft_; }
  const char *sigRight() const { return sigRight_; }
  uint8_t heartSize() const { return heartSize_; }
  uint16_t heartColor() const { return heartColor_; }
  bool timeValid() const { return valid_; }

  static void civil(uint32_t t, DateTime &dt) {
    const uint32_t days = t / 86400u;
    uint32_t rem = t % 86400u;
    dt.hour = (int)(rem / 3600u);
    dt.minute = (int)((rem % 3600u) / 60u);
    dt.second = (int)(rem % 60u);
    // Howard Hinnant civil_from_days
    int32_t z = (int32_t)days + 719468;
    const int32_t era = (z >= 0 ? z : z - 146096) / 146097;
    const uint32_t doe = (uint32_t)(z - era * 146097);
    const uint32_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    int32_t y = (int32_t)yoe + era * 400;
    const uint32_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const uint32_t mp = (5 * doy + 2) / 153;
    dt.day = (int)(doy - (153 * mp + 2) / 5 + 1);
    dt.month = (int)(mp < 10 ? mp + 3 : mp - 9);
    if (dt.month <= 2) ++y;
    dt.year = (int)y;
  }

  uint32_t epochNow() const {
    return valid_ ? epoch_ + (millis() - baseMs_) / 1000u : 0;
  }

  // 一秒一变，没必要每帧重绘
  bool needsRedraw() {
    if (dirty_) { dirty_ = false; lastKey_ = 0xFFFFFFFFu; }
    const uint32_t key = valid_ ? epochNow() : 0xFFFFFFFEu;
    if (key != lastKey_) { lastKey_ = key; return true; }
    return false;
  }

  void touch() { dirty_ = true; }

  // ---- 静态画面 ----
  void render(uint16_t *b) {
    memset(b, 0, (size_t)kSize * kSize * sizeof(uint16_t));
    DateTime dt{};
    if (valid_) civil(epochNow() + 8 * 3600u, dt);
    const int sec = valid_ ? dt.second : 0;

    circle(b, kCx, kCy, kROut, kDim);
    circle(b, kCx, kCy, kRIn, kDim);
    circle(b, kCx, kCy, kRCore, kDark);

    for (int i = 0; i < 60; ++i) {
      const float a = (i * 6 - 90) * kPi / 180.0f;
      const int r0 = (i % 5 == 0) ? kRTick : kRTick + 3;
      const uint16_t col = (i == sec) ? kAcc : (i < sec ? kMid : kDim);
      line(b, kCx + (int)(r0 * cosf(a)), kCy + (int)(r0 * sinf(a)),
           kCx + (int)((kROut - 1) * cosf(a)), kCy + (int)((kROut - 1) * sinf(a)),
           col, (i == sec) ? 2 : 1);
    }
    for (int i = 0; i < 12; ++i) {
      const float a0 = (i * 30 + sec * 6 - 90) * kPi / 180.0f;
      const float a1 = (i * 30 + sec * 6 - 90 + 16) * kPi / 180.0f;
      line(b, kCx + (int)(64 * cosf(a0)), kCy + (int)(64 * sinf(a0)),
           kCx + (int)(64 * cosf(a1)), kCy + (int)(64 * sinf(a1)),
           (i == sec % 12) ? kAcc : kMid, 2);
    }

    char buf[24];
    if (valid_) {
      snprintf(buf, sizeof(buf), "%02d:%02d", dt.hour, dt.minute);
      textCenter(b, 84, buf, kAcc, 3);
      snprintf(buf, sizeof(buf), "%02d", dt.second);
      textCenter(b, 110, buf, kAcc, 2);
      snprintf(buf, sizeof(buf), "%04d-%02d-%02d", dt.year, dt.month, dt.day);
      textCenter(b, 132, buf, kMid, 1);
      dot(b, kCx, kCy - 40, 2, (dt.second % 2 == 0) ? kAcc : kDim);
    } else {
      textCenter(b, 84, "--:--", kMid, 3);
      textCenter(b, 110, "--", kMid, 2);
      textCenter(b, 132, "NO SYNC", kDim, 1);
      dot(b, kCx, kCy - 40, 2, kDim);
    }

    // 左上：时间校准状态（真实）
    text(b, 18, 5, valid_ ? "SYNC OK" : "NO SYNC", valid_ ? kGood : kWarn, 1);
    // 右上：上电运行秒数（真实）
    snprintf(buf, sizeof(buf), "UP %lus", (unsigned long)(millis() / 1000));
    textRight(b, kSize - 18, 5, buf, kDim, 1);
    // 左下：左文字 ♥ 右文字。汉字 16×16、英文数字放大 2 倍、♥ 用图形画。
    int x = 18;
    drawSigText(b, x, kSigY, sigLeft_);
    if (heartSize_ > 0) {
      heart(b, x + heartSize_ / 2, kSigY + 8, heartSize_, heartColor_);
      x += heartSize_ + 4;
    } else {
      x += 6;
    }
    drawSigText(b, x, kSigY, sigRight_);
    // 右下：剩余内存（真实）。签名太长时让位，不叠字。
    if (x + 10 <= kSize - 18 - 48) {
      snprintf(buf, sizeof(buf), "RAM %luK", (unsigned long)(ESP.getFreeHeap() / 1024));
      textRight(b, kSize - 18, 194, buf, kDim, 1);
    }
  }

  // ---- 开机动画单帧：t ∈ [0,1] ----
  void drawAnim(uint16_t *b, float t) {
    if (t >= 0.999f) { render(b); return; }
    memset(b, 0, (size_t)kSize * kSize * sizeof(uint16_t));
    const uint32_t seed = (uint32_t)(t * 1000.0f);

    if (t < 0.26f) {                                   // 点火脉冲
      const float u = t / 0.26f;
      for (int k = 0; k < 3; ++k) {
        float ph = u + k / 3.0f;
        ph -= (int)ph;
        const int r = (int)(6 + 190 * ph);
        circle(b, kCx, kCy, r, mix(kAcc, 0, ph));
      }
      dot(b, kCx, kCy, 3, mix(kAcc, kWhite, 0.4f * (1 - u)));
    }

    const float k = easeBack((t - 0.10f) / 0.60f);     // 环展开
    if (k > 0.03f) {
      circle(b, kCx, kCy, (int)(kROut * k), kDim);
      if (k > 0.86f) {
        circle(b, kCx, kCy, (int)(kRIn * k), kDim);
        circle(b, kCx, kCy, (int)(kRCore * k), kDark);
      }
    }

    const float sweep = clamp01((t - 0.45f) / 0.40f);  // 刻度扫出
    const int shown = (int)(sweep * 60);
    for (int i = 0; i < shown; ++i) {
      const float a = (i * 6 - 90) * kPi / 180.0f;
      const int r0 = (i % 5 == 0) ? kRTick : kRTick + 3;
      line(b, kCx + (int)(r0 * cosf(a)), kCy + (int)(r0 * sinf(a)),
           kCx + (int)((kROut - 1) * cosf(a)), kCy + (int)((kROut - 1) * sinf(a)),
           kMid, (i % 5 == 0) ? 2 : 1);
    }

    if (k > 0.9f) {                                     // 旋转虚线环
      for (int i = 0; i < 12; ++i) {
        const float a0 = (i * 30 + (int)(t * 90) - 90) * kPi / 180.0f;
        const float a1 = (i * 30 + (int)(t * 90) - 90 + 16) * kPi / 180.0f;
        line(b, kCx + (int)(64 * cosf(a0)), kCy + (int)(64 * sinf(a0)),
             kCx + (int)(64 * cosf(a1)), kCy + (int)(64 * sinf(a1)),
             (i == 0) ? kAcc : kMid, 2);
      }
    }

    const float lock = clamp01((t - 0.55f) / 0.33f);    // 乱码 → 锁定
    if (lock > 0.02f) {
      char buf[12];
      if (lock < 0.92f) {
        snprintf(buf, sizeof(buf), "%02u:%02u",
                 (unsigned)(prng(seed) % 100), (unsigned)(prng(seed + 77) % 100));
      } else if (valid_) {
        DateTime d{};
        civil(epochNow() + 8 * 3600u, d);
        snprintf(buf, sizeof(buf), "%02d:%02d", d.hour, d.minute);
      } else {
        snprintf(buf, sizeof(buf), "--:--");
      }
      textCenter(b, 84, buf, mix(kDim, kAcc, lock), 3);
    }

    if (t >= 0.965f) {                                  // 锁定闪一帧
      memset(b, 0, (size_t)kSize * kSize * sizeof(uint16_t));
      circle(b, kCx, kCy, kROut, kAcc);
      DateTime dt{};
      char buf[12];
      if (valid_) {
        civil(epochNow() + 8 * 3600u, dt);
        snprintf(buf, sizeof(buf), "%02d:%02d", dt.hour, dt.minute);
        textCenter(b, 84, buf, kWhite, 3);
        snprintf(buf, sizeof(buf), "%02d", dt.second);
        textCenter(b, 110, buf, kWhite, 2);
      } else {
        textCenter(b, 84, "--:--", kWhite, 3);
      }
    }
  }

 private:
  static constexpr int kSigY = 192;      // 签名行顶边
  static constexpr int kAsciiSize = 2;   // 英文数字放大 2 倍，和 16px 汉字齐高

  void drawSigText(uint16_t *b, int &x, int y, const char *s) const {
    int i = 0;
    while (s[i]) {
      const uint32_t cp = utf8Next(s, i);
      if (cp == 0x2665) {                       // 用户自己打的 ♥ 也画成图形
        if (heartSize_ > 0) {
          heart(b, x + heartSize_ / 2, y + 8, heartSize_, heartColor_);
          x += heartSize_ + 4;
        } else {
          x += 12;
        }
      } else if (cp < 0x80) {
        glyph(b, x, y + 1, (char)cp, kMid, kAsciiSize);
        x += 6 * kAsciiSize;
      } else {
        const uint8_t *g = cjkGlyph(cp);
        if (g) cjkDraw(b, x, y, g, kAcc);
        x += 16;
      }
    }
  }

  bool valid_ = false;
  bool dirty_ = true;
  uint32_t epoch_ = 0;
  uint32_t baseMs_ = 0;
  uint32_t lastKey_ = 0xFFFFFFFFu;
  char sigLeft_[40] = "SHY";
  char sigRight_[40] = "MSF";
  uint8_t heartSize_ = 13;
  uint16_t heartColor_ = kPink;
};

}  // namespace clockcore
