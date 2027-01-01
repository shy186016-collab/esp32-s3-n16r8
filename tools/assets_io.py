#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博鱼缸 · 素材库工具箱（工作区唯一入口脚本）

职责：
  1. 扫描素材库，按「帧数」把每个文件判定成 静态图 / 动图（内容判定，不看扩展名）
  2. 把放错文件夹的文件归位到 素材库\静态 或 素材库\动态
  3. 生成固件头文件：UserArt.h / AutoAnimArt.h / AutoScenes.h / SceneSwitches.h / BuiltinScenes.h
  4. 输出占用清单 清单\素材清单.md 与 清单\素材清单.json

场景 id = 文件名 sha1 前 8 位，搬动文件夹不影响、改名会变成新场景。

用法：
  python assets_io.py                      # 默认：分类 + 归位 + 生成 + 清单
  python assets_io.py --report-only         # 只清点，不动任何文件
  python assets_io.py --no-move             # 生成头文件但不搬动文件
  python assets_io.py --lib D:\\素材 --fw C:\\aquarium\\src\\firmware\\CyberAquariumC3
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zlib

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    sys.exit("缺少 Pillow：F:\\Python313\\python.exe -m pip install pillow")

# ---------------------------------------------------------------- 常量
EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
SIZE = 216                       # 画布边长；固件再用双线性放大到 240
STATIC_BYTES = SIZE * SIZE * 2   # 一张静态图占的 Flash（RGB565）
MAX_APP = 8126464                # 应用分区上限（upload.maximum_size）
# 下面三个数是用「多次编译做差」实测反推的，不是查表得来的：
#   c(代码框架) = 全素材无内置(2,366,917) - 素材(1,365,681) = 1,001,236
#   e(地球与月亮) = 只有月亮(1,663,129) - c = 约 660,500
#   s(太阳系)    = 全素材全内置(3,226,649) - c - e - 素材 = 约 197,800
# 预估误差 < 1%，真正的数字仍以编译输出为准。
CODE_BASELINE = 1002600

DIR_INBOX = "收件箱"
DIR_STATIC = "静态"
DIR_ANIM = "动态"
DIR_MANIFEST = "清单"

# 内置（代码）场景：可在 场景开关.json 里关掉，不用改代码
BUILTINS = {
    "clock_core": {
        "name": "数据核心时钟",
        "desc": "同心环数据核心，60 格秒刻度逐格点亮，时间为网页自动校准。",
        "style": "Clock", "bytes": 6000,
    },
    "earth_moon": {
        "name": "地球与月亮",
        "desc": "蓝色地球被云层和大气环绕，小小月亮沿轨道运行。",
        "style": "EarthMoon", "bytes": 660500,
    },
    "solar_system": {
        "name": "太阳系",
        "desc": "八颗行星围绕太阳公转，轨道与速度采用适合观赏的艺术比例。",
        "style": "SolarSystem", "bytes": 197800,
    },
}


# ---------------------------------------------------------------- 基础工具
def file_id(name):
    """场景 id 只跟文件名有关，保证跨次运行稳定（id 存在设备 NVS 里）。"""
    return "asset_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]


def load_frames(path):
    """返回 (帧列表, 每帧毫秒)。多帧 GIF/WebP 才算动图。"""
    im = Image.open(path)
    frames, delays = [], []
    if getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1:
        for i in range(im.n_frames):
            im.seek(i)
            frames.append(im.convert("RGB"))
            delays.append(im.info.get("duration", 100) or 100)
    else:
        frames.append(im.convert("RGB"))
    return frames, delays


def square(im, size):
    """居中裁成正方形再缩放，避免拉伸变形。"""
    w, h = im.size
    side = min(w, h)
    im = im.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    return im.resize((size, size), Image.LANCZOS)


def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def build_palette(frames):
    """整个动图共用一个 256 色调色板：把所有帧缩略拼一张图再量化。"""
    cols, thumb = 8, 32
    rows = (len(frames) + cols - 1) // cols
    montage = Image.new("RGB", (cols * thumb, rows * thumb), (0, 0, 0))
    for i, f in enumerate(frames):
        montage.paste(f.resize((thumb, thumb), Image.LANCZOS),
                      ((i % cols) * thumb, (i // cols) * thumb))
    pal = montage.quantize(colors=256, method=Image.MEDIANCUT)
    flat = pal.getpalette()[:256 * 3]
    flat += [0] * (256 * 3 - len(flat))
    return pal, flat


def emit_u16(values, per_line=16):
    return [",".join("0x%04x" % v for v in values[i:i + per_line]) + ","
            for i in range(0, len(values), per_line)]


def emit_u8(data, per_line=24):
    return [",".join(str(b) for b in data[i:i + per_line]) + ","
            for i in range(0, len(data), per_line)]


def pick_frames(frames, delays, max_frames):
    """帧太多就等间隔抽帧，保持时长比例。"""
    if len(frames) <= max_frames:
        return frames, delays, False
    step = len(frames) / float(max_frames)
    idx = [int(i * step) for i in range(max_frames)]
    return [frames[i] for i in idx], [delays[i] for i in idx], True


# ---------------------------------------------------------------- 扫描分类
def scan_library(lib):
    """遍历 收件箱 / 静态 / 动态，逐个判定类型。返回记录列表。"""
    recs = []
    seen = {}
    for sub in (DIR_INBOX, DIR_STATIC, DIR_ANIM):
        d = os.path.join(lib, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            path = os.path.join(d, name)
            if not (os.path.isfile(path) and name.lower().endswith(EXTS)):
                continue
            if name in seen:
                raise SystemExit("素材重名，无法区分：%s（%s 与 %s）" % (name, seen[name], sub))
            seen[name] = sub
            try:
                frames, delays = load_frames(path)
            except Exception as exc:
                raise SystemExit("读不了这张图：%s（%s）" % (name, exc))
            kind = "anim" if len(frames) > 1 else "static"
            w, h = Image.open(path).size
            recs.append({
                "file": name, "path": path, "folder": sub, "kind": kind,
                "w": w, "h": h, "frames": len(frames), "delays": delays,
                "frames_rgb": frames, "id": file_id(name),
            })
    return recs


# ---------------------------------------------------------------- 生成头文件
def write_headers(recs, fw_dir, cfg, max_frames, size):
    statics = [r for r in recs if r["kind"] == "static"]
    anims = [r for r in recs if r["kind"] == "anim"]

    # ---- 静态图 ----
    lines = ["// 由 scripts/assets_io.py 生成，勿手改。", "#pragma once", "#include <cstdint>",
             "namespace userArt {",
             "static constexpr int kWidth=%d, kHeight=%d, kCount=%d;" % (size, size, max(1, len(statics)))]
    if not statics:
        lines.append("static const uint16_t kImage0[kWidth*kHeight] = {0};")
        statics_entries = [("kImage0", "<none>")]
    else:
        statics_entries = []
        for idx, r in enumerate(statics):
            im = square(r["frames_rgb"][0], size)
            px = im.load()
            vals = [rgb565(*px[x, y]) for y in range(size) for x in range(size)]
            lines.append("static const uint16_t kImage%d[kWidth*kHeight] = {" % idx)
            lines += emit_u16(vals, 18)
            lines.append("};")
            statics_entries.append(("kImage%d" % idx, r["file"]))
    lines.append("static const uint16_t *const kImages[kCount] = {%s};"
                 % ",".join(n for n, _ in statics_entries))
    lines.append("} // namespace userArt")
    _write(os.path.join(fw_dir, "UserArt.h"), lines)

    # ---- 动图 ----
    anim_lines = ["// 由 scripts/assets_io.py 生成，勿手改。", "#pragma once", "#include <cstdint>",
                  "namespace autoAnim {",
                  "static constexpr int kWidth=%d, kHeight=%d, kCount=%d;"
                  % (size, size, max(1, len(anims)))]
    pal_names, off_names, dat_names, meta = [], [], [], []
    for idx, r in enumerate(anims):
        frames, delays, trimmed = pick_frames(r["frames_rgb"], r["delays"], max_frames)
        fps_delay = sum(delays) / len(delays)
        frame_ms = max(20, int(round(fps_delay)))
        pal_img, palette_flat = build_palette(frames)
        offsets, blob = [0], bytearray()
        for f in frames:
            q = square(f, size).quantize(palette=pal_img, dither=Image.Dither.FLOYDSTEINBERG)
            raw = q.tobytes()
            assert len(raw) == size * size, (len(raw), size * size)
            blob += zlib.compress(raw, 9)
            offsets.append(len(blob))
        pal565 = [rgb565(*palette_flat[i * 3:i * 3 + 3]) for i in range(256)]

        anim_lines.append("static const uint16_t kPalette%d[256] = {" % idx)
        anim_lines += emit_u16(pal565)
        anim_lines.append("};")
        anim_lines.append("static const uint32_t kOffsets%d[%d] = {" % (idx, len(offsets)))
        anim_lines += [",".join(str(v) for v in offsets[i:i + 12]) + ","
                       for i in range(0, len(offsets), 12)]
        anim_lines.append("};")
        anim_lines.append("static const uint8_t kData%d[%d] = {" % (idx, len(blob)))
        anim_lines += emit_u8(blob)
        anim_lines.append("};")
        pal_names.append("kPalette%d" % idx)
        off_names.append("kOffsets%d" % idx)
        dat_names.append("kData%d" % idx)
        meta.append({"file": r["file"], "id": r["id"], "frames": len(frames),
                     "frame_ms": frame_ms, "bytes": len(blob), "trimmed": trimmed})
        r["bytes"] = len(blob)
        r["frames_used"] = len(frames)
        r["frame_ms"] = frame_ms
        print("  动图 %-24s %3d 帧  %4d ms/帧  压缩后 %7.1f KB" %
              (r["file"], len(frames), frame_ms, len(blob) / 1024))
        if trimmed:
            print("        （原 %d 帧，已等间隔抽到 %d 帧）" % (r["frames"], len(frames)))

    if not anims:
        anim_lines += ["static const uint16_t kPalette0[256] = {0};",
                       "static const uint32_t kOffsets0[2] = {0,0};",
                       "static const uint8_t kData0[1] = {0};"]
        pal_names, off_names, dat_names = ["kPalette0"], ["kOffsets0"], ["kData0"]
        frame_ms = [100]
        frame_cnt = [1]
    else:
        frame_ms = [m["frame_ms"] for m in meta]
        frame_cnt = [m["frames"] for m in meta]

    anim_lines.append("static constexpr uint32_t kFrameMs[kCount] = {%s};" % ",".join(map(str, frame_ms)))
    anim_lines.append("static constexpr uint32_t kFrameCount[kCount] = {%s};" % ",".join(map(str, frame_cnt)))
    anim_lines.append("static const uint16_t *const kPalette[kCount] = {%s};" % ",".join(pal_names))
    anim_lines.append("static const uint32_t *const kOffsets[kCount] = {%s};" % ",".join(off_names))
    anim_lines.append("static const uint8_t *const kData[kCount] = {%s};" % ",".join(dat_names))
    anim_lines.append("} // namespace autoAnim")
    _write(os.path.join(fw_dir, "AutoAnimArt.h"), anim_lines)

    for r in statics:
        r["bytes"] = STATIC_BYTES
        r["frames_used"] = 1
        r["frame_ms"] = 0

    # ---- 场景表（静态在前、动图在后，顺序必须和 kImages/kData 索引一致）----
    cat = lambda s: json.dumps(s, ensure_ascii=False)
    entries = []
    for idx, r in enumerate(statics):
        stem = os.path.splitext(r["file"])[0]
        entries.append('  {"%s", %s, "静态图：%s", SceneStyle::Botanical, 0, 22, -1, 176, 1, false, %d},'
                       % (r["id"], cat(stem), stem, idx))
    for idx, m in enumerate(meta):
        stem = os.path.splitext(m["file"])[0]
        desc = "动图：%s，%d 帧，%.0f ms/帧" % (stem, m["frames"], m["frame_ms"])
        entries.append('  {"%s", %s, %s, SceneStyle::Animation, 0, 22, -1, 176, 1, false, %d},'
                       % (m["id"], cat(stem), cat(desc), idx))
    _write(os.path.join(fw_dir, "AutoScenes.h"),
           ["// 由 scripts/assets_io.py 生成，勿手改。"] + entries)

    # ---- 内置场景开关 ----
    on = [k for k in BUILTINS if cfg.get(k, True)]
    boot = cfg.get("boot_scene", "")
    if boot not in on:
        boot = on[0] if on else (statics[0]["id"] if statics else (meta[0]["id"] if meta else ""))
    if not boot:
        sys.exit("场景表会是空的：素材库里没有图，内置场景也全关了。至少留一个场景，否则开机会黑屏。")
    switches = ["// 由 scripts/assets_io.py 生成，勿手改。", "#pragma once"]
    for k in BUILTINS:
        switches.append("#define AQUARIUM_SCENE_%s %d" % (k.upper(), 1 if k in on else 0))
    switches.append('#define AQUARIUM_BOOT_SCENE_ID "%s"' % boot)
    _write(os.path.join(fw_dir, "SceneSwitches.h"), switches)

    entries = ["// 由 scripts/assets_io.py 生成，勿手改。", "#pragma once"]
    for k, v in BUILTINS.items():
        entries.append("#if AQUARIUM_SCENE_%s" % k.upper())
        entries.append('  {"%s", %s, %s, SceneStyle::%s, 0, 22, -1, 176, 1, false},'
                       % (k, cat(v["name"]), cat(v["desc"]), v["style"]))
        entries.append("#endif")
    _write(os.path.join(fw_dir, "BuiltinScenes.h"), entries)
    return statics, anims, meta, boot


def _write(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- 清单
def write_manifest(lib, statics, anims, meta, boot, cfg):
    static_bytes = len(statics) * STATIC_BYTES
    anim_bytes = sum(m["bytes"] for m in meta)
    total = static_bytes + anim_bytes
    builtin_bytes = sum(BUILTINS[k]["bytes"] for k in BUILTINS if cfg.get(k, True))
    est_fw = CODE_BASELINE + total + builtin_bytes
    free = MAX_APP - est_fw

    rows = []
    for i, r in enumerate(statics):
        rows.append("| %d | 静态 | %s | %d×%d | 1 | — | %.1f KB | %s | `%s` |"
                    % (i + 1, r["file"], r["w"], r["h"], r["bytes"] / 1024,
                       os.path.splitext(r["file"])[0], r["id"]))
    for i, m in enumerate(meta):
        rows.append("| %d | 动态 | %s | %d×%d | %d | %d ms | %.1f KB | %s | `%s` |"
                    % (len(statics) + i + 1, m["file"], anims[i]["w"], anims[i]["h"],
                       m["frames"], m["frame_ms"],
                       m["bytes"] / 1024, os.path.splitext(m["file"])[0], m["id"]))

    builtin_rows = []
    for k, v in BUILTINS.items():
        builtin_rows.append("| %s | %s | %s | %s | %.0f KB |"
                            % (k, v["name"], v["style"], "启用" if cfg.get(k, True) else "已关闭",
                               v["bytes"] / 1024))

    md = []
    md.append("# 赛博鱼缸 · 素材清单")
    md.append("")
    md.append("> 生成时间：%s　｜　素材库：`%s`" % (time.strftime("%Y-%m-%d %H:%M:%S"), lib))
    md.append("> 判定方式：打开文件数帧数，1 帧 = 静态，>1 帧 = 动态（不看扩展名）")
    md.append("")
    # 设备实况：由 check_device.py 写进 清单\设备实况.json，这里只引用，不重复耗时去读设备
    dev_path = os.path.join(lib, DIR_MANIFEST, "设备实况.json")
    if os.path.isfile(dev_path):
        dev = json.load(open(dev_path, encoding="utf-8"))
        md.append("## 零、设备实况（重要：素材库 ≠ 设备）")
        md.append("")
        md.append("| 项 | 结果 |")
        md.append("|---|---|")
        md.append("| 核对时间 | %s |" % dev.get("checked_at", "—"))
        md.append("| 设备 vs 当前源码 | %s |" % ("一致" if dev.get("matches_local_build") else "**不一致**"))
        md.append("| 设备里的素材场景 | %s |" % (
            "、".join(dev.get("asset_ids_on_device") or []) or "**一个都没有**"))
        md.append("| 设备里的原厂场景 | %d 个 |" % len(dev.get("factory_scenes_on_device") or []))
        md.append("")
        md.append("> %s" % dev.get("verdict", ""))
        md.append("")
    else:
        md.append("> ⚠ 还没有核对过设备实况。跑 `python scripts/check_device.py` 补上，")
        md.append("> 否则这份清单只代表**素材库文件夹**，不代表板子上真正在跑什么。")
        md.append("")
    md.append("## 一、素材库总览")
    md.append("")
    md.append("| 板块 | 数量 | 占用 Flash |")
    md.append("|---|---|---|")
    md.append("| 静态板块 | %d 张 | %.1f KB |" % (len(statics), static_bytes / 1024))
    md.append("| 动态板块 | %d 个 | %.1f KB |" % (len(anims), anim_bytes / 1024))
    md.append("| **合计** | **%d** | **%.1f KB（%.2f MB）** |" % (len(statics) + len(anims), total / 1024, total / 1048576))
    md.append("")
    md.append("## 二、逐条清单")
    md.append("")
    md.append("| # | 板块 | 源文件 | 原始尺寸 | 帧数 | 帧时长 | 占用 | 场景名 | 场景 id |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    md.extend(rows)
    md.append("")
    md.append("## 三、内置（代码）场景")
    md.append("")
    md.append("| id | 名称 | 风格 | 状态 | 占用 |")
    md.append("|---|---|---|---|---|")
    md.extend(builtin_rows)
    md.append("")
    md.append("## 四、容量核算")
    md.append("")
    md.append("| 项目 | 数值 |")
    md.append("|---|---|")
    md.append("| 应用分区上限 | %d 字节（%.2f MB） |" % (MAX_APP, MAX_APP / 1048576))
    md.append("| 素材占用 | %d 字节（%.2f MB） |" % (total, total / 1048576))
    md.append("| 固件预估（代码 %d + 素材 %d + 内置场景 %d） | %d 字节（%.2f MB） |"
              % (CODE_BASELINE, total, builtin_bytes, est_fw, est_fw / 1048576))
    md.append("| 剩余预估 | %d 字节（%.2f MB，≈%d 张静态图） |"
              % (free, free / 1048576, max(0, free // STATIC_BYTES)))
    md.append("| 开机默认场景 | `%s` |" % boot)
    md.append("")
    md.append("## 五、怎么删")
    md.append("")
    md.append("1. 从 `素材库\\静态` 或 `素材库\\动态` 里把文件删掉／挪走")
    md.append("2. 双击 `一键添加素材.bat`：场景表自动重排，不会留下悬空引用")
    md.append("3. 内置场景（地球与月亮、太阳系）在 `素材库\\场景开关.json` 里改 `false` 即可")
    md.append("")
    md.append("> 场景 id 由文件名决定，改文件夹不影响已保存的选择；**改名等于新增一个场景**。")
    _write(os.path.join(lib, DIR_MANIFEST, "素材清单.md"), md)

    js = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "library": lib,
        "statics": [{"file": r["file"], "id": r["id"], "w": r["w"], "h": r["h"],
                     "bytes": r["bytes"]} for r in statics],
        "animations": meta,
        "builtin": {k: {"name": v["name"], "enabled": bool(cfg.get(k, True)),
                        "bytes": v["bytes"]} for k, v in BUILTINS.items()},
        "bytes": {"static": static_bytes, "anim": anim_bytes, "total": total},
        "budget": {"max_app": MAX_APP, "code_baseline": CODE_BASELINE,
                   "estimated_firmware": est_fw, "free": free},
        "boot_scene": boot,
    }
    _write(os.path.join(lib, DIR_MANIFEST, "素材清单.json"), [json.dumps(js, ensure_ascii=False, indent=2)])
    return total, est_fw, free


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", default=r"F:\esp32调试区\素材库")
    ap.add_argument("--fw", default=r"C:\aquarium\src\firmware\CyberAquariumC3")
    ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--max-frames", type=int, default=90)
    ap.add_argument("--max-bytes", type=int, default=5800000)
    ap.add_argument("--report-only", action="store_true", help="只清点，不改文件")
    ap.add_argument("--no-move", action="store_true", help="不搬动文件")
    args = ap.parse_args()

    if not os.path.isdir(args.lib):
        sys.exit("素材库不存在：%s" % args.lib)
    for sub in (DIR_INBOX, DIR_STATIC, DIR_ANIM, DIR_MANIFEST):
        os.makedirs(os.path.join(args.lib, sub), exist_ok=True)
    os.makedirs(args.fw, exist_ok=True)

    cfg_path = os.path.join(args.lib, "场景开关.json")
    cfg = {}
    if os.path.isfile(cfg_path):
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)

    print("扫描素材库：%s" % args.lib)
    recs = scan_library(args.lib)
    if not recs:
        keep = [k for k in BUILTINS if cfg.get(k, True)]
        print("素材库里没有图片：这是合法状态，只生成内置场景 %s" %
              ("、".join(BUILTINS[k]["name"] for k in keep) if keep else "（无）"))
    statics = [r for r in recs if r["kind"] == "static"]
    anims = [r for r in recs if r["kind"] == "anim"]
    print("识别结果：静态 %d 张，动态 %d 个，共 %d 个文件" % (len(statics), len(anims), len(recs)))

    # 归位：内容判定为谁，就搬到谁的文件夹
    moved = 0
    if not args.report_only and not args.no_move:
        for r in recs:
            want = DIR_STATIC if r["kind"] == "static" else DIR_ANIM
            if r["folder"] != want:
                dst = os.path.join(args.lib, want, r["file"])
                if os.path.exists(dst):
                    raise SystemExit("目标已存在同名文件，先处理：%s" % dst)
                shutil.move(r["path"], dst)
                print("  归位 %s：%s → %s" % (r["file"], r["folder"], want))
                r["path"], r["folder"] = dst, want
                moved += 1
        print("归位文件 %d 个（放错文件夹的已自动搬正）" % moved)

    if args.report_only:
        for r in statics:
            print("  [静态] %-30s %d×%d" % (r["file"], r["w"], r["h"]))
        for r in anims:
            print("  [动态] %-30s %d×%d  %d 帧" % (r["file"], r["w"], r["h"], r["frames"]))
        print("--report-only：没有改任何文件。")
        return

    print("\n生成头文件 → %s" % args.fw)
    statics, anims, meta, boot = write_headers(recs, args.fw, cfg, args.max_frames, args.size)
    total, est_fw, free = write_manifest(args.lib, statics, anims, meta, boot, cfg)

    print("\n静态 %d 张 × %d 字节 = %.1f KB" % (len(statics), STATIC_BYTES,
                                              len(statics) * STATIC_BYTES / 1024))
    print("动图 %d 个，合计 %.1f KB" % (len(anims), sum(m['bytes'] for m in meta) / 1024))
    print("素材合计 %.1f KB（预算 %d 字节）" % (total / 1024, args.max_bytes))
    print("固件预估 %.2f MB / 上限 %.2f MB，剩余 ≈ %.2f MB（还能放 %d 张静态图）"
          % (est_fw / 1048576, MAX_APP / 1048576, free / 1048576, max(0, free // STATIC_BYTES)))
    print("开机默认场景：%s" % boot)
    if total > args.max_bytes:
        sys.exit("素材超出预算（%d > %d），先删一些或降低帧数" % (total, args.max_bytes))
    print("清单：%s" % os.path.join(args.lib, DIR_MANIFEST, "素材清单.md"))
    print("OK")


if __name__ == "__main__":
    main()
