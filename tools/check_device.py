#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博鱼缸 · 设备实况核对

问题背景：素材清单只反映「素材库文件夹」，但设备里跑的是**另一次烧录**的固件。
两者会悄悄脱节（比如用桌面离线烧录包重烧一遍，素材就全没了，而清单还写着有）。

这个脚本直接从 COM3 把 app 分区读回来，做两件事：
  1. 和设备里实际内容比对 sha256 —— 判断设备是不是「当前源码编出来的那份」
  2. 扫出固件里真实存在的场景 id 与中文场景名

结果写 清单\\设备实况.md / .json；assets_io.py 生成素材清单时会自动引用。

用法：
  python scripts/check_device.py                  # 读设备（约 80 秒）
  python scripts/check_device.py --cached         # 复用上次读回的镜像，不连设备
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

ESPTOOL = (r"C:\Users\admin\AppData\Local\Arduino15\packages\esp32\tools"
           r"\esptool_py\5.3.1\esptool.exe")
APP_OFFSET = 0x10000
READ_BYTES = 0x340000          # 3.4 MB：够覆盖本项目的 app 与大部分 rodata
CACHE = r"C:\fwbuild\device-app.bin"

# 原厂 v0.19 固件里存在的 18 个场景（离线烧录包里的名字）
FACTORY = [
    ("symbol_reef", "符号鱼缸"), ("complete_reef", "荧光鱼缸"),
    ("dandelion", "蒲公英"), ("jellyfish_chase", "抓水母"),
    ("blue_flower", "西伯利亚燕草"), ("red_rose", "玫瑰"),
    ("golden_seed_head", "矢车菊"), ("pine_cone", "松果"),
    ("pink_flower_sprig", "夏樱"), ("cosmos_saturn", "土星"),
    ("earth_moon", "地球与月亮"), ("solar_system", "太阳系"),
    ("planet_mercury", "水星"), ("planet_venus", "金星"),
    ("planet_mars", "火星"), ("planet_jupiter", "木星"),
    ("planet_uranus", "天王星"), ("planet_neptune", "海王星"),
]


def read_device(port, force=False):
    """把 app 分区读回来（有缓存就复用）。"""
    if not force and os.path.isfile(CACHE) and os.path.getsize(CACHE) >= 1024 * 1024:
        print("复用缓存镜像：%s（要看最新请加 --force）" % CACHE)
        return open(CACHE, "rb").read()

    if not os.path.isfile(ESPTOOL):
        sys.exit("找不到 esptool：%s" % ESPTOOL)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    cmd = [ESPTOOL, "--port", port, "--baud", "460800", "--after", "hard-reset",
           "read-flash", hex(APP_OFFSET), hex(READ_BYTES), CACHE]
    print("读取设备 %s @ 0x%05x，%d 字节（约 80 秒）…" % (port, APP_OFFSET, READ_BYTES))
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").splitlines()[-6:])
        sys.exit("读设备失败（串口被占用？）：\n%s" % tail)
    return open(CACHE, "rb").read()


def extract(blob):
    """从镜像里认出场景 id 与中文场景名。"""
    ids = sorted(set(m.group(0).decode() for m in re.finditer(rb"asset_[0-9a-f]{8}", blob)))
    factory = []
    for sid, name in FACTORY:
        if sid.encode() in blob:
            factory.append((sid, name))
    text = blob.decode("utf-8", "ignore")
    names = []
    for ch in re.findall(r"[\u4e00-\u9fff][\u4e00-\u9fff0-9A-Za-z_\-]{1,40}", text):
        if ch not in names:
            names.append(ch)
    return ids, factory, names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--bin", default=r"C:\fwbuild\lean\CyberAquariumS3N16R8.ino.bin",
                    help="本地刚编出来的固件，用来判断设备是不是同一份")
    ap.add_argument("--manifest", default=r"F:\esp32调试区\素材库\清单")
    ap.add_argument("--cached", action="store_true", help="用上次的镜像，不连设备")
    ap.add_argument("--force", action="store_true", help="强制重新读设备")
    args = ap.parse_args()

    blob = read_device(args.port, force=args.force and not args.cached)
    ids, factory, names = extract(blob)

    local_bytes, same = 0, False
    if os.path.isfile(args.bin):
        local = open(args.bin, "rb").read()
        local_bytes = len(local)
        same = local == blob[:len(local)]

    if same:
        verdict = "设备 = 当前源码：本地编出来的固件就在板子上跑"
    elif ids:
        verdict = "设备 ≠ 当前源码：板子上是**另一次**带素材的烧录结果"
    else:
        verdict = "设备 ≠ 当前源码：板子上是**原厂固件**（没有任何 asset_ 素材场景）"

    os.makedirs(args.manifest, exist_ok=True)
    js = {
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "port": args.port,
        "device_bytes_read": len(blob),
        "local_bin_bytes": local_bytes,
        "matches_local_build": same,
        "verdict": verdict,
        "asset_ids_on_device": ids,
        "factory_scenes_on_device": [{"id": s, "name": n} for s, n in factory],
    }
    with open(os.path.join(args.manifest, "设备实况.json"), "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=2)

    md = ["# 设备实况（直接从 COM3 读回的分区内容）", "",
          "> 核对时间：%s　｜　端口：%s　｜　读取 %d 字节" % (js["checked_at"], args.port, len(blob)),
          "> 本地固件 `%s`：%d 字节" % (os.path.basename(args.bin), local_bytes), "",
          "## 结论", "", "**%s**" % verdict, ""]
    md.append("## 设备里存在的素材场景（`asset_*`）")
    md.append("")
    md.append(("共 **%d** 个：%s" % (len(ids), "、".join(ids))) if ids else "**一个都没有** —— 板子上没有导入过任何素材图。")
    md.append("")
    md.append("## 设备里存在的原厂场景")
    md.append("")
    if factory:
        md.append("共 **%d** 个：" % len(factory))
        md.append("")
        md.append("| id | 名称 |")
        md.append("|---|---|")
        for sid, name in factory:
            md.append("| `%s` | %s |" % (sid, name))
    else:
        md.append("没检测到原厂场景 id。")
    md.append("")
    with open(os.path.join(args.manifest, "设备实况.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")

    print(verdict)
    print("设备素材场景 %d 个，原厂场景 %d 个" % (len(ids), len(factory)))
    print("报告：%s" % os.path.join(args.manifest, "设备实况.md"))


if __name__ == "__main__":
    main()
