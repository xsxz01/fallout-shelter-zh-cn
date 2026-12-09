"""生成 ``installer/icon.ico`` —— 避难所大门 / Pip-Boy 终端风格图标。

纯 Pillow 程序化绘制，不使用任何游戏美术资源：

* 深绿黑圆角底板 + CRT 扫描线 + 荧光绿暗角；
* 中央为带 8 个齿的避难所大门，三根辐条与中心指示灯；
* 四角终端括角，16–256 px 多尺寸 ICO。

用法：

    python installer/make_icon.py            # 写入 installer/icon.ico
    python installer/make_icon.py --out x.ico --png preview.png
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE = (12, 16, 12)
PANEL = (23, 29, 23)
PANEL_ALT = (31, 38, 31)
LINE = (58, 74, 58)
ACCENT = (143, 224, 138)
ACCENT_BRIGHT = (200, 255, 192)
ACCENT_DIM = (96, 150, 94)

SIZE = 256
SS = 4                      # 超采样倍数
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48),
         (64, 64), (128, 128), (256, 256)]

FONT_DIR = Path(r"C:\Windows\Fonts")


def _px(value: float) -> int:
    return int(round(value * SS))


def _radial_glow(image: Image.Image, center, radius: float,
                 color, alpha: int) -> None:
    side = _px(SIZE)
    mask = Image.new("L", (side, side), 0)
    draw = ImageDraw.Draw(mask)
    steps = 26
    for step in range(steps, 0, -1):
        ratio = step / steps
        spread = radius * SS * (0.10 + 0.90 * ratio)
        value = int(alpha * (1 - ratio) ** 1.5)
        draw.ellipse([center[0] * SS - spread, center[1] * SS - spread * 0.9,
                      center[0] * SS + spread, center[1] * SS + spread * 0.9],
                     fill=value)
    mask = mask.filter(ImageFilter.GaussianBlur(radius * SS * 0.22))
    layer = Image.new("RGBA", image.size, (color[0], color[1], color[2], 0))
    layer.putalpha(mask)
    image.alpha_composite(layer)


def _rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def draw_icon() -> Image.Image:
    side = _px(SIZE)
    radius = _px(52)
    image = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # 底板：深绿黑 + 左上柔光 + 底部压暗
    draw.rounded_rectangle([0, 0, side - 1, side - 1], radius=radius,
                           fill=(*BASE, 255))
    _radial_glow(image, (70, 58), 120, ACCENT_DIM, 42)
    _radial_glow(image, (196, 214), 110, (0, 0, 0), 90)
    draw = ImageDraw.Draw(image)

    # CRT 扫描线
    for y in range(0, side, _px(3)):
        draw.line([(0, y), (side, y)], fill=(0, 0, 0, 26),
                  width=max(1, _px(0.7)))

    # 四角括角
    arm, pad = _px(20), _px(14)
    for cx, cy, dx, dy in ((pad, pad, 1, 1), (side - pad, pad, -1, 1),
                           (pad, side - pad, 1, -1),
                           (side - pad, side - pad, -1, -1)):
        draw.line([(cx, cy), (cx + dx * arm, cy)], fill=(*ACCENT, 160),
                  width=_px(2.2))
        draw.line([(cx, cy), (cx, cy + dy * arm)], fill=(*ACCENT, 160),
                  width=_px(2.2))

    cx = cy = side / 2.0
    # 大门齿（8 个梯形）
    outer, inner = 88 * SS, 64 * SS
    half = math.radians(12.0)
    for index in range(8):
        angle = index * math.pi / 4.0
        points = []
        for delta, radius_value in ((-half, inner), (half, inner),
                                    (half * 1.35, outer),
                                    (-half * 1.35, outer)):
            points.append((cx + radius_value * math.cos(angle + delta),
                           cy + radius_value * math.sin(angle + delta)))
        draw.polygon(points, fill=(*ACCENT, 235))

    # 外圈 / 内圈
    ring = 63 * SS
    draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring],
                 fill=(*BASE, 255), outline=(*ACCENT, 255), width=_px(4.5))
    draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring],
                 outline=(*ACCENT_BRIGHT, 120), width=_px(1.0))

    # 三根辐条
    for index in range(3):
        angle = -math.pi / 2.0 + index * 2.0 * math.pi / 3.0
        x0 = cx + _px(12) * math.cos(angle)
        y0 = cy + _px(12) * math.sin(angle)
        x1 = cx + 52 * SS * math.cos(angle)
        y1 = cy + 52 * SS * math.sin(angle)
        draw.line([(x0, y0), (x1, y1)], fill=(*ACCENT_DIM, 255),
                  width=_px(4.0))

    # 中心指示灯
    draw.ellipse([cx - 14 * SS, cy - 14 * SS, cx + 14 * SS, cy + 14 * SS],
                 fill=(*ACCENT_BRIGHT, 255))
    draw.ellipse([cx - 6 * SS, cy - 6 * SS, cx + 6 * SS, cy + 6 * SS],
                 fill=(*BASE, 255))

    # 底部型号小字（大图标可见，小尺寸会自然糊掉）
    font = None
    for name in ("bahnschrift.ttf", "seguisb.ttf"):
        path = FONT_DIR / name
        if path.is_file():
            try:
                font = ImageFont.truetype(str(path), _px(13))
                try:
                    font.set_variation_by_name("SemiBold SemiCondensed")
                except (OSError, ValueError):
                    pass
                break
            except OSError:
                continue
    if font is not None:
        draw.text((cx, side - _px(22)), "VAULT-TEC", font=font,
                  fill=(*ACCENT_DIM, 220), anchor="ms")

    # 圆角裁切
    mask = _rounded_mask(side, radius)
    image.putalpha(mask)
    return image.resize((SIZE, SIZE), Image.LANCZOS)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 Fallout Shelter 管理器图标")
    parser.add_argument("--out", default=str(Path(__file__).with_name("icon.ico")))
    parser.add_argument("--png", default=None, help="可选：同时输出 256px PNG 预览")
    args = parser.parse_args(argv)

    image = draw_icon()
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, format="ICO", sizes=SIZES)
    print(f"wrote {target} ({target.stat().st_size} bytes)")

    if args.png:
        preview = Path(args.png)
        preview.parent.mkdir(parents=True, exist_ok=True)
        image.save(preview, "PNG")
        print(f"wrote {preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
