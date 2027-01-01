# firmware/ 说明

这里只放**手写的、体积小的**源代码。体积大或可由脚本再生的文件都不进仓库。

## 包含什么

| 文件 | 说明 | 生成方式 |
|---|---|---|
| `ClockScene.h` | 数据核心时钟（S8）+ 开机「进入视角」动画。纯几何 + 5×7/16×16 点阵，不依赖任何绘图库 | 手写 |
| `ClockFont.h` | 5×7 ASCII 字模，95 个字符 / 475 字节 | `tools/make_clock_font.py` |

## 不进仓库的（用脚本再生）

| 文件 | 体积 | 生成方式 |
|---|---|---|
| `UserArt.h` / `AutoAnimArt.h` / `AutoScenes.h` | 数百 KB ~ 数 MB | `tools/assets_io.py` |
| `SceneSwitches.h` / `BuiltinScenes.h` | 几百字节 | `tools/assets_io.py` |
| `CjkFont.h` | 397 KB | `tools/make_cjk_font.py` |
| `ControlPageGzip.h` | 8 KB | 上游的 `tools/build-control-page.py` |

---

## 接入上游固件要改的 4 个地方

以下以「CyberAquariumC3.ino + SceneCatalog.h + BoardProfile.h」这一套上游代码为例。

### 1. `SceneCatalog.h`

```cpp
#pragma once
#include <cstddef>
#include <cstring>
#include "SceneSwitches.h"   // 生成文件：AQUARIUM_SCENE_* 与 AQUARIUM_BOOT_SCENE_ID

// 末尾加上 Clock
enum class SceneStyle {
  Symbols, Pixels, NeonRay, CompleteReef, Dandelion, Botanical, Cosmos,
  EarthMoon, SolarSystem, Andromeda, JellyfishChase, Planet, Animation, Clock };

static constexpr SceneInfo SCENES[] = {
#if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(AQUARIUM_C3_SCENE_TEST)
#include "AutoScenes.h"      // 素材场景（生成）
#include "BuiltinScenes.h"   // 代码场景（生成，按开关裁剪）
#endif
};
```

原来的写法是把「地球与月亮 / 太阳系」两条硬编码在数组里，删场景要手改；改成 include 生成文件后，
**删场景 = 改 JSON**。

### 2. `BoardProfile.h`

```cpp
#include "SceneSwitches.h"

// 开机默认场景由生成文件决定，删了会自动回退
#if defined(AQUARIUM_BOOT_SCENE_ID)
constexpr const char *BOOT_SCENE_ID = AQUARIUM_BOOT_SCENE_ID;
#else
constexpr const char *BOOT_SCENE_ID = "earth_moon";
#endif

constexpr const char *AP_PREFIX = "esp32";   // 热点名
```

### 3. `CyberAquariumC3.ino` —— 场景分派

```cpp
#if AQUARIUM_SCENE_CLOCK_CORE
#include "ClockScene.h"
clockcore::Scene clockScene;
#endif

// renderAquarium() 里加分支
#if AQUARIUM_SCENE_CLOCK_CORE
  } else if (activeScene->style == SceneStyle::Clock) {
    clockScene.render(frame.getBuffer());
#endif

// loop() 里，时钟一秒才变一次，别 20fps 重绘整屏
#if AQUARIUM_SCENE_CLOCK_CORE
    if (activeScene->style == SceneStyle::Clock) wantsFrame = clockScene.needsRedraw();
#endif
```

### 4. `CyberAquariumC3.ino` —— 开机动画与时序

```cpp
void setup() {
  // 屏幕点亮后先让供电稳定，再起射频，降低 AP 启动瞬间欠压的概率
  delay(1200);
  startNetwork();

#if AQUARIUM_SCENE_CLOCK_CORE
  // 先起 AP 再播动画：AP 启动的电流尖峰落在屏幕还黑着的时候
  delay(700);
  playBootAnimation();
#endif
  ...
}
```

`playBootAnimation()` 的完整实现见 `ClockScene.h` 与本仓库文档；它把动画帧直接画进
216×216 画布，再走和其它场景相同的 `expand() → drawRGBBitmap()` 路径，约 1.4 秒。

---

## 两个容易踩的点

### `Serial` 和 `Serial0` 不是一回事

- `Serial` = USB CDC（原生 USB 引脚），**随芯片一起复位，崩溃日志发不出来**
- `Serial0` = UART0（CH343 转串口），**芯片复位它还在**

所以 `[boot]` 这类启动标记必须走 `Serial0`，否则板子一崩就什么都看不到。

### 画面方向存在 NVS 的 `display` 键里

打包格式：`rotation(0-3) | inverted<<2 | mirrored<<3`。

整片擦除 Flash 会把 NVS 一起清掉，方向回到默认值 —— 表现就是「屏幕突然倒过来了」，
不是固件坏了。
