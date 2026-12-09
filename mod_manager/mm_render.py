"""Fallout Shelter 简体中文汉化 Mod 管理器 —— Pip-Boy / 避难所终端风格渲染器。

纯 Pillow 实现，不依赖 Tkinter 或 mm_core：

* 背景为程序生成的深绿黑渐变 + 细网格 + CRT 扫描线 + 噪点 + 暗角，
  不引用任何游戏美术资源。
* 居中的暗色圆角面板，四角荧光绿括角、隐约的避难所大门水印。
* 顶部 VAULT-TEC 标识 / 标题，左侧终端导航，右侧内容区，底部状态栏。
* 每个页面渲染成一张 PIL 图片，同时返回可点击区域（Region）列表；
  Tkinter 只负责显示图片、处理鼠标 / 键盘与进度刷新。

对外入口：

    View / Theme / Region / save_png(view, path) / render_page(view)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------
# 调色板（契约第 8 节）
# --------------------------------------------------------------------------

BG = (14, 18, 14)                 # #0E120E
PANEL = (23, 29, 23)              # #171D17
PANEL_ALT = (31, 38, 31)          # #1F261F
PANEL_DEEP = (12, 16, 12)
SCAN = (17, 23, 17)
LINE = (58, 74, 58)               # #3A4A3A
LINE_SOFT = (42, 53, 42)
TEXT = (214, 224, 214)            # #D6E0D6
DIM = (140, 153, 140)             # #8C998C
FAINT = (100, 112, 100)
ACCENT = (143, 224, 138)          # #8FE08A
ACCENT_BRIGHT = (200, 255, 192)   # #C8FFC0
ACCENT_DIM = (96, 150, 94)
WARN = (255, 204, 102)            # #FFCC66
DANGER = (255, 107, 94)           # #FF6B5E
BLACK = (0, 0, 0)

VERSION_TAG = "PIP-BOY 3000 MK IV"

# --------------------------------------------------------------------------
# 布局（1000 x 680 逻辑像素）
# --------------------------------------------------------------------------

W_LOGICAL = 1000.0
H_LOGICAL = 680.0

PANEL_X0, PANEL_Y0, PANEL_X1, PANEL_Y1 = 52.0, 28.0, 948.0, 652.0
PANEL_RADIUS = 16.0

CL = 80.0                         # 面板内左边界
CR = 920.0                        # 面板内右边界

NAV_X0, NAV_X1 = CL, 228.0
CONTENT_X0, CONTENT_X1 = 262.0, CR

HEADER_RULE_Y = 112.0
FOOTER_RULE_Y = 594.0

PAGE_TITLE_Y = 144.0
PAGE_RULE_Y = 197.0
BODY_TOP = 208.0
BODY_BOTTOM = 586.0

NAV_TOP = 150.0
NAV_STEP = 50.0
NAV_ITEM_H = 44.0

ROWS_PER_PAGE = 4
ROW_H = 74.0
ROW_STEP = 82.0

FONT_DIR = Path(r"C:\Windows\Fonts")

# kind -> [(文件名, ttc face index), ...]；全部从 C:\Windows\Fonts 探测
_FONT_CANDIDATES: dict[str, list[tuple[str, int]]] = {
    "head": [("bahnschrift.ttf", 0), ("seguisb.ttf", 0), ("msyhbd.ttc", 1),
             ("msyh.ttc", 1), ("segoeui.ttf", 0)],
    "head_semibold": [("bahnschrift.ttf", 0), ("seguisb.ttf", 0),
                      ("msyhbd.ttc", 1), ("segoeui.ttf", 0)],
    "head_bold": [("bahnschrift.ttf", 0), ("seguisb.ttf", 0),
                  ("msyhbd.ttc", 1), ("segoeuib.ttf", 0)],
    "head_light": [("bahnschrift.ttf", 0), ("segoeuisl.ttf", 0),
                   ("segoeuil.ttf", 0), ("segoeui.ttf", 0)],
    "ui": [("msyh.ttc", 1), ("msyh.ttc", 0), ("segoeui.ttf", 0), ("arial.ttf", 0)],
    "ui_bold": [("msyhbd.ttc", 1), ("msyhbd.ttc", 0), ("msyh.ttc", 1),
                ("msyh.ttc", 0), ("seguisb.ttf", 0)],
    "ui_light": [("msyhl.ttc", 1), ("msyhl.ttc", 0), ("msyh.ttc", 1)],
    "mono": [("CascadiaMono.ttf", 0), ("consola.ttf", 0), ("lucon.ttf", 0)],
    "mono_bold": [("consolab.ttf", 0), ("CascadiaMono.ttf", 0), ("consola.ttf", 0)],
}

# 可变字体实例（Bahnschrift / Cascadia Mono）
_FONT_VARIATIONS: dict[str, str] = {
    "head": "SemiCondensed",
    "head_semibold": "SemiBold SemiCondensed",
    "head_bold": "Bold SemiCondensed",
    "head_light": "Light SemiCondensed",
    "mono_bold": "Bold",
}

# 标题 / 等宽字体只含拉丁字形，中文回退到雅黑
_HEAD_FALLBACK: dict[str, str] = {
    "head": "ui",
    "head_light": "ui_light",
    "head_semibold": "ui_bold",
    "head_bold": "ui_bold",
    "mono": "ui",
    "mono_bold": "ui_bold",
}

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("main", "概览", "OVERVIEW"),
    ("mods", "Mod 管理", "MODULES"),
    ("backups", "备份与恢复", "BACKUPS"),
    ("settings", "设置", "CONFIG"),
)


# --------------------------------------------------------------------------
# 主题 / 字体
# --------------------------------------------------------------------------

@dataclass
class Theme:
    scale: float = 1.0

    def __post_init__(self) -> None:
        try:
            self.scale = float(self.scale) or 1.0
        except (TypeError, ValueError):
            self.scale = 1.0
        self.scale = max(0.6, min(4.0, self.scale))
        self.W = self.px(W_LOGICAL)
        self.H = self.px(H_LOGICAL)
        self._fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

    def px(self, value: float) -> int:
        return int(round(float(value) * self.scale))

    def box(self, x0, y0, x1, y1) -> tuple[int, int, int, int]:
        return (self.px(x0), self.px(y0), self.px(x1), self.px(y1))

    def font(self, kind: str, size: float) -> ImageFont.FreeTypeFont:
        pixel = max(6, int(round(float(size) * self.scale)))
        key = (kind, pixel)
        font = self._fonts.get(key) or _FONT_CACHE.get(key)
        if font is not None:
            self._fonts[key] = font
            return font

        font = None
        for name, index in _FONT_CANDIDATES.get(kind, _FONT_CANDIDATES["ui"]):
            path = FONT_DIR / name
            if not path.is_file():
                continue
            try:
                font = ImageFont.truetype(str(path), pixel, index=index)
                break
            except (OSError, ValueError):
                continue
        if font is None:
            try:
                font = ImageFont.load_default(size=pixel)
            except TypeError:
                font = ImageFont.load_default()

        variation = _FONT_VARIATIONS.get(kind)
        if variation:
            try:
                font.set_variation_by_name(variation)
            except (OSError, ValueError, AttributeError):
                pass

        self._fonts[key] = font
        _FONT_CACHE[key] = font
        return font


# --------------------------------------------------------------------------
# 区域 / 视图
# --------------------------------------------------------------------------

@dataclass
class Region:
    id: str
    box: tuple[int, int, int, int]
    cursor: str = "hand"
    focusable: bool = True

    def contains(self, x: int, y: int) -> bool:
        x0, y0, x1, y1 = self.box
        return x0 <= x <= x1 and y0 <= y <= y1


@dataclass
class View:
    """与 Wavetale Mod 管理器保持一致的视图字段。"""

    page: str = "main"
    game: object | None = None            # mm_core.GameState
    payload_ready: bool = False
    payload_version: str = ""
    payload_error: str = ""
    mods: list = field(default_factory=list)
    active_key: str | None = None
    mod_page: int = 0
    backups: list = field(default_factory=list)
    backup_page: int = 0
    hover: str | None = None
    busy: bool = False
    progress: float = 0.0
    progress_label: str = ""
    busy_log: list[str] = field(default_factory=list)
    modal: dict | None = None
    status: str = ""
    keep_backup: bool = True
    launch_args: str = ""
    mods_dir: str = ""
    log_path: str = ""
    app_version: str = "2.0.1"
    scale: float = 1.0


# --------------------------------------------------------------------------
# 文本：混合字体（拉丁用 Bahnschrift，中文回退微软雅黑）
# --------------------------------------------------------------------------

def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x2E80 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0xFE30 <= code <= 0xFE4F
        or 0xFF00 <= code <= 0xFFEF
        or 0x3000 <= code <= 0x303F
        or 0x2190 <= code <= 0x21FF      # 箭头
        or 0x25A0 <= code <= 0x25FF      # 方块 / 几何符号
        or 0x2600 <= code <= 0x27BF      # 警示 / 勾叉
    )


def _font_runs(theme: Theme, text: str, kind: str, size: float):
    fallback = _HEAD_FALLBACK.get(kind)
    if not fallback:
        return [(theme.font(kind, size), text)]
    runs: list[tuple[ImageFont.FreeTypeFont, str]] = []
    buffer: list[str] = []
    mode = ""
    for ch in text:
        target = fallback if _is_cjk(ch) else kind
        if target != mode and buffer:
            runs.append((theme.font(mode, size), "".join(buffer)))
            buffer = []
        mode = target
        buffer.append(ch)
    if buffer:
        runs.append((theme.font(mode, size), "".join(buffer)))
    return runs


def _measure_px(theme: Theme, text: str, kind: str, size: float) -> float:
    return float(sum(font.getlength(chunk)
                     for font, chunk in _font_runs(theme, str(text), kind, size)))


def text_width(theme: Theme, text: str, kind: str = "ui", size: float = 10) -> int:
    """逻辑像素宽度，供布局使用。"""
    return int(round(_measure_px(theme, str(text), kind, size) / theme.scale))


def text_height(theme: Theme, kind: str = "ui", size: float = 10) -> int:
    font = theme.font(kind, size)
    ascent, descent = font.getmetrics()
    return int(round((ascent + descent) / theme.scale))


def fit_text(theme: Theme, text: str, kind: str, size: float, max_width: float) -> str:
    text = str(text or "")
    if not text:
        return ""
    limit = max(12.0, theme.px(max_width) * 1.0)
    if _measure_px(theme, text, kind, size) <= limit:
        return text
    ellipsis = "…"
    if _measure_px(theme, ellipsis, kind, size) > limit:
        return ""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if _measure_px(theme, text[:middle] + ellipsis, kind, size) <= limit:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + ellipsis


def draw_text(draw: ImageDraw.ImageDraw, theme: Theme, xy, text: str, *,
              kind: str = "ui", size: float = 10, fill=TEXT,
              anchor: str = "lt") -> None:
    """混合字体文本绘制，支持 lt / mt / rt / lm / mm / rm / lb / mb / rb。"""
    text = str(text or "")
    if not text:
        return
    runs = _font_runs(theme, text, kind, size)
    widths = [font.getlength(chunk) for font, chunk in runs]
    total = float(sum(widths))
    ascent = 0.0
    descent = 0.0
    for font, _chunk in runs:
        a, d = font.getmetrics()
        ascent = max(ascent, float(a))
        descent = max(descent, float(d))
    height = ascent + descent

    x = float(theme.px(xy[0]))
    y = float(theme.px(xy[1]))
    horizontal = anchor[0] if anchor else "l"
    vertical = anchor[1] if len(anchor) > 1 else "t"
    if horizontal == "m":
        x -= total / 2.0
    elif horizontal == "r":
        x -= total
    if vertical == "t":
        baseline = y + ascent
    elif vertical == "m":
        baseline = y - height / 2.0 + ascent
    else:
        baseline = y - height + ascent

    cursor = x
    for font, chunk, width in zip([r[0] for r in runs],
                                  [r[1] for r in runs], widths):
        draw.text((cursor, baseline), chunk, font=font, fill=fill, anchor="ls")
        cursor += float(width)


def draw_spaced_text(draw: ImageDraw.ImageDraw, theme: Theme, xy, text: str, *,
                     kind: str = "head", size: float = 12, fill=TEXT,
                     spacing: float = 2.0, anchor: str = "lt") -> int:
    """带字距的拉丁文本（终端标题）。返回逻辑宽度。"""
    text = str(text or "")
    if not text:
        return 0
    font = theme.font(kind, size)
    gap = float(theme.px(spacing))
    widths = [font.getlength(ch) for ch in text]
    total = sum(widths) + gap * max(0, len(text) - 1)
    x = float(theme.px(xy[0]))
    y = float(theme.px(xy[1]))
    ascent, descent = font.getmetrics()
    if anchor[0] == "m":
        x -= total / 2.0
    elif anchor[0] == "r":
        x -= total
    if anchor[1] == "m":
        y = y - (ascent + descent) / 2.0 + ascent
    elif anchor[1] == "b":
        y = y - (ascent + descent) + ascent
    else:
        y = y + ascent
    cursor = x
    for ch, width in zip(text, widths):
        draw.text((cursor, y), ch, font=font, fill=fill, anchor="ls")
        cursor += float(width) + gap
    return int(round(total / theme.scale))


def draw_wrapped(draw: ImageDraw.ImageDraw, theme: Theme, xy, text: str, *,
                 kind: str = "ui", size: float = 10, fill=TEXT,
                 max_width: float = 400, line_gap: float = 4.0,
                 anchor: str = "lt") -> int:
    """按逻辑像素宽度折行（逐字符，兼容中英文混排）。返回行数。"""
    lines = wrap_text(theme, text, kind, size, max_width)
    x, y = xy
    for index, line in enumerate(lines):
        draw_text(draw, theme, (x, y + index * (text_height(theme, kind, size)
                                                + line_gap)),
                  line, kind=kind, size=size, fill=fill, anchor=anchor)
    return len(lines)


def wrap_text(theme: Theme, text: str, kind: str, size: float,
              max_width: float) -> list[str]:
    limit = max(12.0, theme.px(max_width))
    result: list[str] = []
    for paragraph in str(text or "").splitlines() or [""]:
        if not paragraph:
            result.append("")
            continue
        current = ""
        for ch in paragraph:
            candidate = current + ch
            if not current or _measure_px(theme, candidate, kind, size) <= limit:
                current = candidate
            else:
                result.append(current)
                current = ch
        if current:
            result.append(current)
    return result or [""]


# --------------------------------------------------------------------------
# 低层绘制
# --------------------------------------------------------------------------

def _alpha(color, alpha: int):
    return (color[0], color[1], color[2], max(0, min(255, int(alpha))))


def _rounded(layer: Image.Image, rect, radius: float, *, fill=None,
             outline=None, width: float = 1) -> None:
    """在独立小图上绘制后合成，避免半透明填充“挖洞”。"""
    x0, y0, x1, y1 = (int(round(v)) for v in rect)
    w = max(1, x1 - x0)
    h = max(1, y1 - y0)
    patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(patch).rounded_rectangle(
        [0, 0, w - 1, h - 1], radius=max(0, int(round(radius))),
        fill=fill, outline=outline, width=max(1, int(round(width))))
    layer.alpha_composite(patch, (x0, y0))


def draw_card(layer: Image.Image, theme: Theme, box, *, fill=(31, 38, 31, 210),
              radius: float = 9.0, border=None, width: float = 1.0) -> None:
    _rounded(layer, theme.box(*box), theme.px(radius),
             fill=fill, outline=border, width=max(1, theme.px(width)))


def draw_hline(layer: Image.Image, theme: Theme, x0: float, x1: float, y: float,
               color=LINE, alpha: int = 150, width: float = 1.0) -> None:
    draw = ImageDraw.Draw(layer)
    py = theme.px(y)
    draw.line([(theme.px(x0), py), (theme.px(x1), py)],
              fill=_alpha(color, alpha), width=max(1, theme.px(width)))


def draw_dashed(layer: Image.Image, theme: Theme, x0: float, x1: float, y: float,
                *, color=LINE, alpha: int = 140, dash: float = 6.0,
                gap: float = 5.0, width: float = 1.0) -> None:
    draw = ImageDraw.Draw(layer)
    py = theme.px(y)
    px0, px1 = theme.px(x0), theme.px(x1)
    step = max(2, theme.px(dash))
    space = max(1, theme.px(gap))
    x = px0
    while x < px1:
        draw.line([(x, py), (min(x + step, px1), py)],
                  fill=_alpha(color, alpha), width=max(1, theme.px(width)))
        x += step + space


def draw_spaced_line(layer: Image.Image, theme: Theme, x0: float, x1: float,
                     y: float, *, color=ACCENT, alpha: int = 170,
                     width: float = 1.0) -> None:
    """两端淡出的强调线。"""
    draw = ImageDraw.Draw(layer)
    px0, px1 = theme.px(x0), theme.px(x1)
    py = theme.px(y)
    span = max(1, px1 - px0)
    for offset in range(span):
        ratio = offset / max(1, span - 1)
        strength = math.sin(math.pi * ratio) ** 0.8
        draw.line([(px0 + offset, py), (px0 + offset, py + max(1, theme.px(width)))],
                  fill=_alpha(color, int(alpha * strength)))


def draw_chip(layer: Image.Image, theme: Theme, box, label: str, *,
              color=ACCENT, size: float = 8.4, strong: bool = False) -> None:
    rect = theme.box(*box)
    radius = theme.px(3)
    _rounded(layer, rect, radius, fill=_alpha(color, 26 if not strong else 44),
             outline=_alpha(color, 120 if not strong else 190),
             width=max(1, theme.px(1)))
    ImageDraw.Draw(layer).text(
        ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2),
        label, font=theme.font("ui", size), fill=color, anchor="mm")


def draw_dot(layer: Image.Image, theme: Theme, x: float, y: float,
             color=ACCENT, radius: float = 3.4, ring: bool = True) -> None:
    draw = ImageDraw.Draw(layer)
    cx, cy = theme.px(x), theme.px(y)
    r = max(1, theme.px(radius))
    if ring:
        rr = r + max(1, theme.px(2.2))
        draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                     outline=_alpha(color, 120), width=max(1, theme.px(1)))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)


def draw_button(layer: Image.Image, theme: Theme, box, label: str, *,
                primary: bool = False, danger: bool = False,
                hover: bool = False, size: float = 10.2,
                disabled: bool = False) -> None:
    rect = theme.box(*box)
    radius = theme.px(5)
    if disabled:
        fill = _alpha(PANEL_ALT, 150)
        border = _alpha(LINE_SOFT, 170)
        text_fill = (106, 118, 106)
    elif primary:
        fill = ACCENT_BRIGHT if hover else ACCENT
        border = ACCENT_BRIGHT
        text_fill = (10, 16, 10)
        if hover:
            glow = theme.px(3)
            _rounded(layer, (rect[0] - glow, rect[1] - glow,
                             rect[2] + glow, rect[3] + glow), radius + glow,
                     fill=_alpha(ACCENT, 26))
    else:
        fill = _alpha(ACCENT, 20) if hover else _alpha(PANEL_ALT, 200)
        border = _alpha(ACCENT, 150) if hover else _alpha(LINE, 170)
        text_fill = DANGER if danger else (ACCENT_BRIGHT if hover else TEXT)
    _rounded(layer, rect, radius, fill=fill, outline=border,
             width=max(1, theme.px(1)))
    ImageDraw.Draw(layer).text(
        ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2),
        label, font=theme.font("ui", size), fill=text_fill, anchor="mm")


def draw_link(layer: Image.Image, theme: Theme, x: float, y: float, label: str,
              hover: bool, *, size: float = 9.2, anchor: str = "lt") -> int:
    draw = ImageDraw.Draw(layer)
    color = ACCENT_BRIGHT if hover else DIM
    draw_text(draw, theme, (x, y), label, kind="ui", size=size, fill=color,
              anchor=anchor)
    if hover:
        width = text_width(theme, label, "ui", size)
        if anchor == "rt":
            draw_hline(layer, theme, x - width, x, y + size + 3, color=ACCENT,
                       alpha=190)
        else:
            draw_hline(layer, theme, x, x + width, y + size + 3, color=ACCENT,
                       alpha=190)
    return text_width(theme, label, "ui", size)


def draw_glyph(layer: Image.Image, theme: Theme, x: float, y: float,
               color=ACCENT, r: float = 17.0) -> None:
    """状态圆环 + 中心点。"""
    draw = ImageDraw.Draw(layer)
    cx, cy = theme.px(x), theme.px(y)
    radius = theme.px(r)
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                 outline=_alpha(color, 130), width=max(1, theme.px(1.4)))
    inner = int(radius * 0.55)
    draw.ellipse([cx - inner, cy - inner, cx + inner, cy + inner],
                 fill=_alpha(color, 24))
    dot = max(2, theme.px(r * 0.22))
    draw.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=color)


def _human_size(num) -> str:
    try:
        value = float(num or 0)
    except (TypeError, ValueError):
        return "—"
    units = ("B", "KB", "MB", "GB", "TB")
    index = 0
    while value >= 1024.0 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f"{int(value)} B"
    return f"{value:.1f} {units[index]}"


def _short_time(raw) -> str:
    """把 ISO 时间裁剪成 ``YYYY-MM-DD HH:MM``（不依赖 mm_core）。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        from datetime import datetime
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return text[:16].replace("T", " ")


# --------------------------------------------------------------------------
# 背景（程序化：渐变 + 网格 + 光晕 + 暗角）
# --------------------------------------------------------------------------

def _vgrad(width: int, height: int,
           stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    base = Image.new("RGB", (1, height))
    pixels = base.load()
    for y in range(height):
        ratio = y / max(1, height - 1)
        left, right = stops[0], stops[-1]
        for index in range(len(stops) - 1):
            if stops[index][0] <= ratio <= stops[index + 1][0]:
                left, right = stops[index], stops[index + 1]
                break
        span = max(1e-6, right[0] - left[0])
        blend = min(1.0, max(0.0, (ratio - left[0]) / span))
        pixels[0, y] = tuple(int(left[1][i] + (right[1][i] - left[1][i]) * blend)
                             for i in range(3))
    return base.resize((width, height), Image.BILINEAR)


def _color_layer(size, color, mask: Image.Image) -> Image.Image:
    layer = Image.new("RGBA", size, (color[0], color[1], color[2], 0))
    layer.putalpha(mask)
    return layer


def _radial_mask(size, center, radius, alpha, squash=1.0, steps=30,
                 blur_factor=0.22) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    for step in range(steps, 0, -1):
        ratio = step / steps
        spread = radius * (0.10 + 0.90 * ratio)
        value = int(alpha * (1 - ratio) ** 1.45)
        draw.ellipse([center[0] - spread, center[1] - spread * squash,
                      center[0] + spread, center[1] + spread * squash],
                     fill=value)
    return mask.filter(ImageFilter.GaussianBlur(radius * blur_factor))


@lru_cache(maxsize=6)
def background(width: int, height: int) -> Image.Image:
    """深绿黑终端背景：渐变 + 微光 + 网格 + 暗角。固定种子，画面稳定。"""
    scale = width / W_LOGICAL
    image = _vgrad(width, height, [
        (0.00, (8, 11, 8)),
        (0.18, (13, 18, 13)),
        (0.46, (19, 26, 17)),
        (0.72, (13, 18, 12)),
        (1.00, (6, 8, 6)),
    ]).convert("RGBA")

    # 荧光绿光晕：面板左上方与右下角，让暗背景有层次
    for center, radius, color, alpha, squash in (
        ((0.50 * width, 0.30 * height), 620 * scale, (52, 96, 48), 26, 0.72),
        ((0.13 * width, 0.10 * height), 420 * scale, (68, 130, 60), 22, 0.85),
        ((0.88 * width, 0.88 * height), 460 * scale, (36, 74, 34), 18, 0.80),
        ((0.50 * width, 0.98 * height), 520 * scale, (24, 52, 22), 26, 0.55),
    ):
        image = Image.alpha_composite(
            image, _color_layer((width, height), color,
                                _radial_mask((width, height), center, radius,
                                             alpha, squash)))

    # 终端网格：横竖细线
    grid = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grid)
    step_x = max(24, int(52 * scale))
    step_y = max(20, int(42 * scale))
    for x in range(0, width, step_x):
        draw.line([(x, 0), (x, height)], fill=(120, 190, 118, 7))
    for y in range(0, height, step_y):
        draw.line([(0, y), (width, y)], fill=(120, 190, 118, 6))
    image = Image.alpha_composite(image, grid)

    # 暗角
    mask = Image.radial_gradient("L").resize((width, height), Image.BILINEAR)
    mask = mask.point(lambda value: int((value / 255) ** 1.65 * 108))
    image = Image.alpha_composite(
        image, _color_layer((width, height), (2, 4, 2), mask))

    # 轻微颗粒
    noise = Image.effect_noise((width, height), 9).convert("L")
    noise = noise.point(lambda value: 8 if value > 136 else 0)
    image = Image.alpha_composite(
        image, _color_layer((width, height), (150, 210, 148), noise))

    return image.convert("RGB")


# --------------------------------------------------------------------------
# 面板 / CRT 覆盖层
# --------------------------------------------------------------------------

def _draw_panel(layer: Image.Image, theme: Theme) -> None:
    width, height = layer.size
    box = theme.box(PANEL_X0, PANEL_Y0, PANEL_X1, PANEL_Y1)
    radius = theme.px(PANEL_RADIUS)

    # 投影
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [box[0] + theme.px(3), box[1] + theme.px(9),
         box[2] + theme.px(3), box[3] + theme.px(9)],
        radius=radius, fill=(0, 0, 0, 175))
    shadow = shadow.filter(ImageFilter.GaussianBlur(theme.px(20)))
    layer.alpha_composite(shadow)

    # 面板底色（微弱的上下渐变）
    patch_w = box[2] - box[0]
    patch_h = box[3] - box[1]
    patch = _vgrad(patch_w, patch_h, [
        (0.00, (30, 38, 29)),
        (0.22, (25, 32, 25)),
        (0.70, (20, 26, 20)),
        (1.00, (16, 21, 16)),
    ]).convert("RGBA")
    mask = Image.new("L", (patch_w * 4, patch_h * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, patch_w * 4 - 1, patch_h * 4 - 1], radius=radius * 4, fill=255)
    patch.putalpha(mask.resize((patch_w, patch_h), Image.LANCZOS))
    layer.alpha_composite(patch, (box[0], box[1]))

    # 顶部内高光 / 边框
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle(box, radius=radius,
                           outline=_alpha(LINE, 210), width=max(1, theme.px(1)))
    draw.rounded_rectangle([box[0] + theme.px(2), box[1] + theme.px(2),
                            box[2] - theme.px(2), box[3] - theme.px(2)],
                           radius=max(1, radius - theme.px(2)),
                           outline=(0, 0, 0, 80), width=1)
    draw_spaced_line(layer, theme, PANEL_X0 + 40, PANEL_X1 - 40,
                     PANEL_Y0 + 0.5, color=ACCENT, alpha=90, width=1.0)

    # 四角荧光括角
    arm = theme.px(22)
    pad = theme.px(7)
    for cx, cy, dx, dy in ((box[0], box[1], 1, 1), (box[2], box[1], -1, 1),
                           (box[0], box[3], 1, -1), (box[2], box[3], -1, -1)):
        draw.line([(cx + dx * pad, cy + dy * pad),
                   (cx + dx * (pad + arm), cy + dy * pad)],
                  fill=_alpha(ACCENT, 110), width=max(1, theme.px(1.6)))
        draw.line([(cx + dx * pad, cy + dy * pad),
                   (cx + dx * pad, cy + dy * (pad + arm))],
                  fill=_alpha(ACCENT, 110), width=max(1, theme.px(1.6)))

    # 右下角隐约的避难所大门水印
    mark = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    mdraw = ImageDraw.Draw(mark)
    mcx, mcy = theme.px(872), theme.px(505)
    for r in (76, 104, 132):
        rr = theme.px(r)
        mdraw.ellipse([mcx - rr, mcy - rr, mcx + rr, mcy + rr],
                      outline=(143, 224, 138, 13), width=max(1, theme.px(1)))
    for index in range(12):
        angle = index * math.pi / 6.0
        x0 = mcx + theme.px(70) * math.cos(angle)
        y0 = mcy + theme.px(70) * math.sin(angle)
        x1 = mcx + theme.px(84) * math.cos(angle)
        y1 = mcy + theme.px(84) * math.sin(angle)
        mdraw.line([(x0, y0), (x1, y1)], fill=(143, 224, 138, 16),
                   width=max(1, theme.px(1)))
    layer.alpha_composite(mark)


@lru_cache(maxsize=6)
def _crt_overlay(width: int, height: int) -> Image.Image:
    """CRT 扫描线 + 荧光颗粒 + 边缘压暗（整窗覆盖，一次性缓存）。"""
    scale = width / W_LOGICAL
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    step = max(2, int(round(3 * scale)))
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=(0, 0, 0, 22))
    # 缓慢的横向亮带
    band = Image.new("L", (1, height), 0)
    band_px = band.load()
    for y in range(height):
        ratio = y / max(1, height - 1)
        value = int(16 * math.exp(-((ratio - 0.30) ** 2) / 0.006))
        band_px[0, y] = max(0, min(255, value))
    overlay.alpha_composite(
        _color_layer((width, height), (150, 255, 150),
                     band.resize((width, height))))
    # 颗粒
    noise = Image.effect_noise((width, height), 12).convert("L")
    noise = noise.point(lambda value: 10 if value > 150 else 0)
    overlay.alpha_composite(
        _color_layer((width, height), (170, 255, 170), noise))
    return overlay


@lru_cache(maxsize=4)
def _base_image(width: int, height: int) -> Image.Image:
    image = background(width, height).copy().convert("RGBA")
    theme = Theme(scale=width / W_LOGICAL)
    panel_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    _draw_panel(panel_layer, theme)
    image.alpha_composite(panel_layer)
    return image.convert("RGB")


# --------------------------------------------------------------------------
# 顶部 / 左侧导航 / 底部
# --------------------------------------------------------------------------

def _draw_vault_logo(layer: Image.Image, theme: Theme, cx: float, cy: float,
                     r: float = 21.0) -> None:
    draw = ImageDraw.Draw(layer)
    x, y = theme.px(cx), theme.px(cy)
    radius = theme.px(r)
    draw.ellipse([x - radius, y - radius, x + radius, y + radius],
                 outline=_alpha(LINE, 220), width=max(1, theme.px(1.2)))
    for index in range(12):
        angle = index * math.pi / 6.0
        rr0 = radius - theme.px(5)
        rr1 = radius - theme.px(1)
        draw.line([(x + rr0 * math.cos(angle), y + rr0 * math.sin(angle)),
                   (x + rr1 * math.cos(angle), y + rr1 * math.sin(angle))],
                  fill=_alpha(ACCENT_DIM, 170), width=max(1, theme.px(1)))
    inner = theme.px(11)
    draw.ellipse([x - inner, y - inner, x + inner, y + inner],
                 fill=_alpha(ACCENT, 20), outline=_alpha(ACCENT, 180),
                 width=max(1, theme.px(1.2)))
    dot = theme.px(3)
    draw.ellipse([x - dot, y - dot, x + dot, y + dot], fill=ACCENT_BRIGHT)


def _draw_header(layer: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    draw = ImageDraw.Draw(layer)

    _draw_vault_logo(layer, theme, CL + 12, 66, 21)
    draw_text(draw, theme, (CL + 44, 42), "VAULT-TEC // ROBCO INDUSTRIES (TM) TERMLINK",
              kind="mono", size=7.4, fill=FAINT)
    draw_spaced_text(draw, theme, (CL + 44, 53), "FALLOUT SHELTER",
                     kind="head_semibold", size=19, fill=ACCENT_BRIGHT,
                     spacing=1.2)
    draw_text(draw, theme, (CL + 44, 82), "简体中文汉化 · 避难所终端",
              kind="ui", size=9.2, fill=DIM)

    # 右上：终端型号 + 版本徽标
    draw_text(draw, theme, (CR, 42), VERSION_TAG, kind="mono", size=7.4,
              fill=FAINT, anchor="rt")

    chips: list[tuple[str, tuple[int, int, int]]] = []
    if view.payload_ready:
        chips.append((f"数据包 v{view.payload_version or '?'}", ACCENT))
    else:
        chips.append(("数据包缺失", WARN))
    chips.append((f"管理器 v{view.app_version}", DIM))
    x_right = CR
    for label, color in reversed(chips):
        width = text_width(theme, label, "ui", 8.2) + 18
        box = (x_right - width, 56, x_right, 78)
        draw_chip(layer, theme, box, label, color=color, size=8.2)
        x_right -= width + 8

    draw_hline(layer, theme, CL, CR, HEADER_RULE_Y, color=LINE, alpha=190)
    draw_hline(layer, theme, CL, CL + 96, HEADER_RULE_Y, color=ACCENT, alpha=210,
               width=1.4)
    return regions


def _draw_nav(layer: Image.Image, theme: Theme,
              view: View) -> list[Region]:
    regions: list[Region] = []
    draw = ImageDraw.Draw(layer)

    draw_text(draw, theme, (NAV_X0, 132), "NAVIGATION", kind="mono", size=7.4,
              fill=FAINT)
    draw_spaced_line(layer, theme, NAV_X0, NAV_X1 - 24, 143,
                     color=LINE, alpha=80)

    for index, (page, label, latin) in enumerate(NAV_ITEMS):
        y = NAV_TOP + index * NAV_STEP
        action = f"nav:{page}"
        active = view.page == page
        hover = view.hover == action
        if active:
            _rounded(layer, theme.box(NAV_X0, y, NAV_X1, y + NAV_ITEM_H),
                     theme.px(5), fill=_alpha(ACCENT, 20),
                     outline=_alpha(ACCENT, 90), width=max(1, theme.px(1)))
            _rounded(layer, theme.box(NAV_X0, y + 6, NAV_X0 + 2.6,
                                      y + NAV_ITEM_H - 6), theme.px(1),
                     fill=ACCENT)
        elif hover:
            _rounded(layer, theme.box(NAV_X0, y, NAV_X1, y + NAV_ITEM_H),
                     theme.px(5), fill=_alpha(ACCENT, 10))

        index_color = ACCENT if active else (DIM if hover else FAINT)
        label_color = ACCENT_BRIGHT if active else (TEXT if hover else TEXT)
        draw_text(draw, theme, (NAV_X0 + 14, y + 10),
                  f"{index + 1:02d}", kind="mono_bold", size=8.6,
                  fill=index_color)
        draw_text(draw, theme, (NAV_X0 + 38, y + 8), label, kind="ui_bold",
                  size=12.2, fill=label_color)
        draw_text(draw, theme, (NAV_X0 + 38, y + 26), latin, kind="mono",
                  size=6.8, fill=ACCENT_DIM if active else FAINT)
        regions.append(Region(action, theme.box(NAV_X0, y, NAV_X1,
                                                y + NAV_ITEM_H)))

    # 状态摘要卡
    top = 372.0
    bottom = 522.0
    draw_card(layer, theme, (NAV_X0, top, NAV_X1, bottom),
              fill=_alpha(PANEL_ALT, 190), border=_alpha(LINE, 130))

    game = view.game
    valid = bool(getattr(game, "valid", False))
    installed = bool(getattr(game, "installed", False))
    rows: list[tuple[str, str, tuple[int, int, int]]] = []
    if view.payload_ready:
        rows.append((f"v{view.payload_version or '?'}", "READY · 就绪", ACCENT))
    else:
        rows.append(("—", "MISSING · 缺失", WARN))
    rows.append((f"{len(view.backups)} 份",
                 f"{_human_size(sum(int(getattr(b, 'total_size', 0) or 0) for b in view.backups))}",
                 TEXT))
    if valid:
        rows.append(("已连接" if installed else "原版",
                     "ONLINE" if installed else "STANDBY",
                     ACCENT if installed else TEXT))
    else:
        rows.append(("未连接", "OFFLINE", WARN))

    labels = ("数据包 DATA", "备份 BACKUP", "终端 TERMINAL")
    y = top + 12
    for label, (value, sub, color) in zip(labels, rows):
        draw_text(draw, theme, (NAV_X0 + 12, y), label, kind="mono", size=6.6,
                  fill=FAINT)
        draw_text(draw, theme, (NAV_X0 + 12, y + 11),
                  fit_text(theme, value, "ui_bold", 11.4, 120),
                  kind="ui_bold", size=11.4, fill=color)
        draw_text(draw, theme, (NAV_X0 + 12, y + 28),
                  fit_text(theme, sub, "mono", 7.0, 118),
                  kind="mono", size=7.0, fill=DIM)
        y += 48

    draw_text(draw, theme, (NAV_X0, 536), "↑ ↓ 移动焦点", kind="mono", size=6.8,
              fill=FAINT)
    draw_text(draw, theme, (NAV_X0, 548), "ENTER 执行 · ESC 返回", kind="mono",
              size=6.8, fill=FAINT)
    return regions


def _page_status(view: View) -> tuple[str, tuple[int, int, int]]:
    if view.status:
        return view.status, ACCENT_BRIGHT
    return {
        "main": ("系统就绪 · 请选择操作", DIM),
        "mods": ("同一时间只能启用一个 Mod", DIM),
        "backups": ("恢复前会自动创建一份安全备份", DIM),
        "settings": ("修改后请点击「保存并返回」", DIM),
    }.get(str(view.page), ("系统就绪", DIM))


def _draw_footer(layer: Image.Image, theme: Theme, view: View) -> None:
    draw = ImageDraw.Draw(layer)
    draw_hline(layer, theme, CL, CR, FOOTER_RULE_Y, color=LINE, alpha=190)
    draw_hline(layer, theme, CL, CL + 140, FOOTER_RULE_Y, color=ACCENT, alpha=200,
               width=1.2)

    text, color = _page_status(view)
    draw_dot(layer, theme, CL + 4, 610, color=color, radius=3.0, ring=False)
    marker = "VAULT-TEC // " if view.status else ""
    shown = fit_text(theme, marker + text, "ui", 9.2, 520)
    draw_text(draw, theme, (CL + 14, 603), shown, kind="ui", size=9.2, fill=color)
    # 终端光标
    cursor_x = CL + 18 + text_width(theme, shown, "ui", 9.2)
    if cursor_x < CR - 260:
        ImageDraw.Draw(layer).rectangle(
            theme.box(cursor_x, 605, cursor_x + 5, 614), fill=_alpha(ACCENT, 190))

    draw_text(draw, theme, (CR, 603), "ESC 返回 · ENTER 确认 · ↑↓ 选择",
              kind="mono", size=7.4, fill=FAINT, anchor="rt")
    draw_text(draw, theme, (CL, 628),
              "VAULT-TEC INDUSTRIES · ROBCO TERMLINK // FALLOUT SHELTER CHS",
              kind="mono", size=6.8, fill=(74, 86, 74))
    draw_text(draw, theme, (CR, 628), f"v{view.app_version}", kind="mono",
              size=7.4, fill=ACCENT_DIM, anchor="rt")


def _page_header(layer: Image.Image, theme: Theme, crumb: str, title: str,
                 subtitle: str) -> None:
    draw = ImageDraw.Draw(layer)
    draw_text(draw, theme, (CONTENT_X0, 131), crumb, kind="mono", size=7.4,
              fill=FAINT)
    draw_text(draw, theme, (CONTENT_X0, PAGE_TITLE_Y), title, kind="ui_bold",
              size=20, fill=(226, 236, 226))
    draw_text(draw, theme, (CONTENT_X0, 176),
              fit_text(theme, subtitle, "ui", 9.2, 470), kind="ui", size=9.2,
              fill=DIM)
    draw_dashed(layer, theme, CONTENT_X0, CONTENT_X1, PAGE_RULE_Y,
                color=LINE, alpha=150, dash=7, gap=5)


# --------------------------------------------------------------------------
# 主页
# --------------------------------------------------------------------------

def _page_main(image: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    game = view.game
    valid = bool(getattr(game, "valid", False))
    installed = bool(getattr(game, "installed", False))
    path = str(getattr(game, "path", "") or "")

    _page_header(
        layer, theme, "VAULT-TEC // OVERVIEW", "概览",
        "游戏状态、汉化数据包与常用操作。安装 / 停用均会自动备份原始文件。",
    )

    # -- 状态卡 ---------------------------------------------------------
    draw_card(layer, theme, (CONTENT_X0, 208, CONTENT_X1, 300),
              fill=_alpha(PANEL_ALT, 205), border=_alpha(LINE, 150))
    if installed:
        status_color = ACCENT
        status_text = (f"已安装 {getattr(game, 'name', '') or '简体中文汉化'}"
                       f" v{getattr(game, 'version', '') or '?'}")
    elif valid:
        status_color = TEXT
        status_text = "原版英文 · 未启用汉化"
    elif path:
        status_color = DANGER
        status_text = "游戏目录无效，请重新选择"
    else:
        status_color = WARN
        status_text = "未检测到游戏目录"

    _rounded(layer, theme.box(CONTENT_X0, 208, CONTENT_X0 + 3, 300),
             theme.px(1.5), fill=status_color)
    draw_text(draw, theme, (CONTENT_X0 + 20, 218), "SYSTEM STATUS",
              kind="mono", size=7.2, fill=FAINT)
    draw_glyph(layer, theme, CONTENT_X0 + 30, 253, status_color, 13)
    draw = ImageDraw.Draw(layer)
    draw_text(draw, theme, (CONTENT_X0 + 56, 232),
              fit_text(theme, status_text, "ui_bold", 15.2, 352),
              kind="ui_bold", size=15.2, fill=(230, 240, 230))
    shown_path = fit_text(theme, path or "尚未选择 FalloutShelter.exe 所在目录",
                          "ui", 8.6, 360)
    draw_text(draw, theme, (CONTENT_X0 + 56, 262), shown_path, kind="ui",
              size=8.6, fill=DIM)
    draw_text(draw, theme, (CONTENT_X0 + 56, 278),
              "数据文件  FalloutShelter_Data\\data.unity3d", kind="mono",
              size=7.0, fill=FAINT)

    online = "ONLINE" if valid else "OFFLINE"
    online_color = ACCENT if valid else WARN
    draw_text(draw, theme, (CONTENT_X1 - 20, 222), "TERMINAL STATUS",
              kind="mono", size=6.8, fill=FAINT, anchor="rt")
    draw_text(draw, theme, (CONTENT_X1 - 20, 232), online,
              kind="head_semibold", size=25, fill=online_color, anchor="rt")
    draw_text(draw, theme, (CONTENT_X1 - 20, 270),
              f"MOD {'ACTIVE' if installed else 'IDLE'} · 2.8.0",
              kind="mono", size=6.8, fill=DIM, anchor="rt")
    if valid:
        regions.append(Region("action:open_game_path",
                              theme.box(CONTENT_X0 + 16, 268,
                                        CONTENT_X1 - 150, 296),
                              focusable=False))

    # -- 三个统计块 -----------------------------------------------------
    tiles = [
        ("游戏目录 / GAME DIR", "已连接" if valid else "未设置",
         (path.rsplit("\\", 1)[-1] if path else "请选择游戏目录"),
         ACCENT if valid else WARN),
        ("内置数据包 / DATA",
         f"v{view.payload_version}" if view.payload_ready else "不可用",
         "就绪 · READY" if view.payload_ready else "缺失 · MISSING",
         ACCENT if view.payload_ready else WARN),
        ("备份快照 / BACKUPS", f"{len(view.backups)} 份",
         _human_size(sum(int(getattr(b, "total_size", 0) or 0)
                         for b in view.backups)),
         TEXT),
    ]
    gap = 12.0
    tile_w = (CONTENT_X1 - CONTENT_X0 - gap * 2) / 3.0
    for index, (label, value, sub, color) in enumerate(tiles):
        x0 = CONTENT_X0 + index * (tile_w + gap)
        x1 = x0 + tile_w
        draw_card(layer, theme, (x0, 312, x1, 384),
                  fill=_alpha(PANEL, 215), border=_alpha(LINE, 120))
        draw_text(draw, theme, (x0 + 14, 322), label, kind="mono", size=6.8,
                  fill=FAINT)
        draw_text(draw, theme, (x0 + 14, 334), fit_text(theme, value, "ui_bold",
                                                        13.2, tile_w - 28),
                  kind="ui_bold", size=13.2, fill=color)
        draw_text(draw, theme, (x0 + 14, 360), fit_text(theme, sub, "mono", 7.0,
                                                        tile_w - 28),
                  kind="mono", size=7.0, fill=DIM)

    # -- 操作 -----------------------------------------------------------
    draw_text(draw, theme, (CONTENT_X0, 398), "OPERATIONS // 操作",
              kind="mono", size=7.6, fill=ACCENT_DIM)
    button_gap = 10.0
    button_w = (CONTENT_X1 - CONTENT_X0 - button_gap * 3) / 4.0
    if installed:
        first = ("action:uninstall", "停用汉化", True, False)
    else:
        first = ("action:install", "安装汉化", True,
                 not (view.payload_ready and valid))
    buttons = [
        first,
        ("action:verify", "校验文件", False, not valid),
        ("action:launch", "启动游戏", False, not valid),
        ("action:open_game", "打开目录", False, not valid),
    ]
    for index, (action, label, primary, disabled) in enumerate(buttons):
        x0 = CONTENT_X0 + index * (button_w + button_gap)
        box = (x0, 414, x0 + button_w, 450)
        draw_button(layer, theme, box, label, primary=primary,
                    hover=view.hover == action, size=10.0, disabled=disabled)
        regions.append(Region(action, theme.box(*box)))

    hint = "安装前会自动备份原版 data.unity3d；请先退出游戏，避免文件占用。"
    if not view.payload_ready and view.payload_error:
        hint = "内置数据包不可用：" + view.payload_error
    draw_text(draw, theme, (CONTENT_X0, 460),
              fit_text(theme, hint, "ui", 8.4, 560), kind="ui", size=8.4,
              fill=WARN if (view.payload_error or not valid) else DIM)

    # -- 提示卡 ---------------------------------------------------------
    draw_card(layer, theme, (CONTENT_X0, 486, CONTENT_X1, 566),
              fill=_alpha(PANEL_ALT, 150), border=_alpha(LINE, 110))
    draw_text(draw, theme, (CONTENT_X0 + 16, 496), "NOTICE // 说明",
              kind="mono", size=7.2, fill=ACCENT_DIM)
    if view.payload_error:
        lines = ["无法读取内置汉化数据包，请确认 payload.zip 已随管理器分发。",
                 view.payload_error]
        color = WARN
    elif installed:
        lines = [
            f"当前启用：{getattr(game, 'name', '')} v{getattr(game, 'version', '?')}",
            "安装完成，直接通过 Steam 或桌面快捷方式启动游戏即可。停用后会自动恢复原版文件。",
        ]
        color = DIM
    else:
        lines = [
            "尚未启用汉化。选择「安装汉化」写入简体中文资源，原文件会先备份。",
            "管理器内置完整汉化数据包，无需单独运行安装程序。",
        ]
        color = DIM
    for index, line in enumerate(lines[:2]):
        draw_text(draw, theme, (CONTENT_X0 + 16, 514 + index * 19),
                  fit_text(theme, line, "ui", 8.8, 470), kind="ui", size=8.8,
                  fill=color)

    link_label = "备份与恢复 ›"
    link_w = text_width(theme, link_label, "ui", 8.8)
    draw_link(layer, theme, CONTENT_X1 - 18, 520, link_label,
              view.hover == "nav:backups", size=8.8, anchor="rt")
    regions.append(Region("main:backups", theme.box(
        CONTENT_X1 - 18 - link_w - 8, 514, CONTENT_X1 - 10, 542)))

    image.alpha_composite(layer)
    return regions


# --------------------------------------------------------------------------
# Mod 列表
# --------------------------------------------------------------------------

def _mod_chip(mod, active: bool) -> tuple[str, tuple[int, int, int]]:
    if not getattr(mod, "valid", False):
        return "包错误", WARN
    if active:
        return "已启用", ACCENT
    if getattr(mod, "source", "") == "builtin":
        return "内置", ACCENT_DIM
    if getattr(mod, "imported", False) or getattr(mod, "source", "") == "zip":
        return "外部 Mod", DIM
    return "未启用", DIM


def _draw_mod_row(layer: Image.Image, theme: Theme, view: View, mod,
                  y: float, regions: list[Region]) -> None:
    key = str(getattr(mod, "key", ""))
    active = view.active_key == key
    hovered = view.hover == f"mod:row:{key}"
    fill = _alpha(ACCENT, 16) if (active or hovered) else _alpha(PANEL, 215)
    border = _alpha(ACCENT, 130 if active else (100 if hovered else 80),
                    ) if (active or hovered) else _alpha(LINE, 105)
    draw_card(layer, theme, (CONTENT_X0, y, CONTENT_X1, y + ROW_H),
              fill=fill, border=border, radius=8)
    draw = ImageDraw.Draw(layer)
    if active:
        _rounded(layer, theme.box(CONTENT_X0, y + 8, CONTENT_X0 + 2.6,
                                  y + ROW_H - 8), theme.px(1.2), fill=ACCENT)

    name = str(getattr(mod, "name", "未命名 Mod"))
    version = str(getattr(mod, "version", "") or "")
    name_text = fit_text(theme, name, "ui_bold", 12.6, 270)
    draw_text(draw, theme, (CONTENT_X0 + 16, y + 10), name_text,
              kind="ui_bold", size=12.6, fill=(226, 236, 226))
    if version:
        offset = text_width(theme, name_text, "ui_bold", 12.6) + 8
        draw_text(draw, theme, (CONTENT_X0 + 16 + offset, y + 12),
                  f"v{version}", kind="mono_bold", size=8.0, fill=ACCENT_DIM)

    if not getattr(mod, "valid", False):
        meta = f"[!] {getattr(mod, 'error', '')}"
        meta_color = WARN
    else:
        meta = (f"{getattr(mod, 'source_label', 'Mod')} · "
                f"{int(getattr(mod, 'file_count', 0) or 0)} 个文件 · "
                f"{_human_size(getattr(mod, 'total_size', 0))}")
        meta_color = DIM
    draw_text(draw, theme, (CONTENT_X0 + 16, y + 34),
              fit_text(theme, meta, "ui", 8.2, 330), kind="ui", size=8.2,
              fill=meta_color)
    built = str(getattr(mod, "built_at", "") or "")
    if built:
        draw_text(draw, theme, (CONTENT_X0 + 16, y + 50),
                  fit_text(theme, "构建 " + _short_time(built), "mono", 6.8, 330),
                  kind="mono", size=6.8, fill=FAINT)

    chip_text, chip_color = _mod_chip(mod, active)
    chip_w = max(58.0, text_width(theme, chip_text, "ui", 8.0) + 16)
    draw_chip(layer, theme, (CONTENT_X1 - 154 - chip_w, y + 10,
                             CONTENT_X1 - 154, y + 30),
              chip_text, color=chip_color, size=8.0)

    disabled = not bool(getattr(mod, "valid", False))
    if active:
        action, action_label = f"mod:uninstall:{key}", "停用"
    else:
        action, action_label = f"mod:install:{key}", "安装"
    draw_button(layer, theme, (CONTENT_X1 - 76, y + 22, CONTENT_X1 - 12, y + 52),
                action_label, primary=not disabled,
                hover=view.hover == action, size=9.8, disabled=disabled)
    regions.append(Region(action, theme.box(CONTENT_X1 - 76, y + 22,
                                            CONTENT_X1 - 12, y + 52)))

    verify = f"mod:verify:{key}"
    draw_button(layer, theme, (CONTENT_X1 - 144, y + 22, CONTENT_X1 - 84, y + 52),
                "校验", hover=view.hover == verify, size=9.8, disabled=disabled)
    regions.append(Region(verify, theme.box(CONTENT_X1 - 144, y + 22,
                                            CONTENT_X1 - 84, y + 52)))
    regions.append(Region(f"mod:row:{key}",
                          theme.box(CONTENT_X0 + 6, y + 4, CONTENT_X1 - 160,
                                    y + ROW_H - 4)))


def _draw_mods_hint(layer: Image.Image, theme: Theme, view: View, y: float,
                    regions: list[Region]) -> None:
    draw = ImageDraw.Draw(layer)
    draw_card(layer, theme, (CONTENT_X0, y, CONTENT_X1, 528),
              fill=_alpha(PANEL_ALT, 110), border=_alpha(LINE, 90))
    draw_text(draw, theme, (CONTENT_X0 + 18, y + 12),
              "MOD PACKAGE FORMAT // Mod 包格式", kind="mono", size=7.2,
              fill=ACCENT_DIM)
    lines = [
        "zip 根目录包含 manifest.json，files 列出 path / sha256 / size；",
        "文件只写入 FalloutShelter_Data 根目录，安装时逐文件校验 SHA256；",
        "失败自动回滚；导入的包会复制到管理器的 Mod 目录。",
    ]
    for index, line in enumerate(lines):
        draw_text(draw, theme, (CONTENT_X0 + 18, y + 32 + index * 18),
                  fit_text(theme, line, "ui", 8.6, 500), kind="ui", size=8.6,
                  fill=DIM)
    box = (CONTENT_X0 + 18, y + 92, CONTENT_X0 + 138, y + 122)
    draw_button(layer, theme, box, "格式说明",
                hover=view.hover == "mods:format", size=9.4)
    regions.append(Region("mods:format", theme.box(*box)))
    draw_link(layer, theme, CONTENT_X0 + 158, y + 99, "Mod 开发指南 ›",
              view.hover == "mods:dev_guide", size=8.8)
    width = text_width(theme, "Mod 开发指南 ›", "ui", 8.8)
    regions.append(Region("mods:dev_guide", theme.box(
        CONTENT_X0 + 152, y + 92, CONTENT_X0 + 158 + width + 8, y + 122)))


def _page_mods(image: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    verified = sum(1 for mod in view.mods if getattr(mod, "valid", False))
    _page_header(
        layer, theme, "VAULT-TEC // MODULES", "Mod 管理",
        f"共 {len(view.mods)} 个 Mod · 可安装 {verified} 个 · 同一时间只能启用一个",
    )
    draw_link(layer, theme, CONTENT_X1, 152, "Mod 包格式说明 ›",
              view.hover == "mods:format_help", size=8.6, anchor="rt")
    width = text_width(theme, "Mod 包格式说明 ›", "ui", 8.6)
    regions.append(Region("mods:format_help", theme.box(CONTENT_X1 - width - 8,
                                                        146, CONTENT_X1 + 2, 172)))

    total_pages = max(1, (len(view.mods) + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE)
    page = max(0, min(int(view.mod_page or 0), total_pages - 1))
    visible = view.mods[page * ROWS_PER_PAGE:(page + 1) * ROWS_PER_PAGE]

    if not visible:
        draw_text(draw, theme, (500, 300), "还没有可用的 Mod",
                  kind="ui_bold", size=18, fill=TEXT, anchor="mt")
        draw_text(draw, theme, (500, 334),
                  "导入 .zip Mod 包，或直接使用管理器内置的简体中文汉化。",
                  kind="ui", size=9.4, fill=DIM, anchor="mt")
        _draw_mods_hint(layer, theme, view, 372, regions)
    else:
        for index, mod in enumerate(visible):
            _draw_mod_row(layer, theme, view, mod,
                          BODY_TOP + index * ROW_STEP, regions)
        used = BODY_TOP + len(visible) * ROW_STEP
        if used + 120 <= BODY_BOTTOM - 46:
            _draw_mods_hint(layer, theme, view, used + 8, regions)

    # 底部操作条
    draw_hline(layer, theme, CONTENT_X0, CONTENT_X1, 538, color=LINE, alpha=90)
    import_box = (CONTENT_X0, 548, CONTENT_X0 + 148, 578)
    draw_button(layer, theme, import_box, "＋ 导入 Mod 包", primary=True,
                hover=view.hover == "action:import", size=9.6)
    regions.append(Region("action:import", theme.box(*import_box)))
    open_box = (CONTENT_X0 + 160, 548, CONTENT_X0 + 292, 578)
    draw_button(layer, theme, open_box, "打开 Mod 目录",
                hover=view.hover == "action:open_mods", size=9.6)
    regions.append(Region("action:open_mods", theme.box(*open_box)))

    if total_pages > 1:
        prev_box = (CONTENT_X1 - 86, 548, CONTENT_X1 - 50, 578)
        next_box = (CONTENT_X1 - 42, 548, CONTENT_X1 - 6, 578)
        draw_button(layer, theme, prev_box, "‹",
                    hover=view.hover == "pager:mods:prev", size=10)
        draw_button(layer, theme, next_box, "›",
                    hover=view.hover == "pager:mods:next", size=10)
        regions.append(Region("pager:mods:prev", theme.box(*prev_box)))
        regions.append(Region("pager:mods:next", theme.box(*next_box)))
        draw_text(draw, theme, (CONTENT_X1 - 92, 553), f"{page + 1} / {total_pages}",
                  kind="mono", size=8.2, fill=DIM, anchor="rt")
    else:
        draw_text(draw, theme, (CONTENT_X1, 553), "1 / 1", kind="mono", size=8.2,
                  fill=FAINT, anchor="rt")

    image.alpha_composite(layer)
    return regions


# --------------------------------------------------------------------------
# 备份页
# --------------------------------------------------------------------------

_BACKUP_KIND = {
    "install": "安装前备份",
    "safety": "恢复前安全备份",
    "orphan": "缺少清单",
}


def _draw_backup_row(layer: Image.Image, theme: Theme, view: View, backup,
                     y: float, regions: list[Region]) -> None:
    name = str(getattr(backup, "name", ""))
    hovered = view.hover == f"backup:row:{name}"
    draw_card(layer, theme, (CONTENT_X0, y, CONTENT_X1, y + ROW_H),
              fill=_alpha(ACCENT, 14) if hovered else _alpha(PANEL, 215),
              border=_alpha(ACCENT, 90) if hovered else _alpha(LINE, 105),
              radius=8)
    draw = ImageDraw.Draw(layer)

    error = str(getattr(backup, "error", "") or "")
    time_label = str(getattr(backup, "time_label", "") or name)
    draw_text(draw, theme, (CONTENT_X0 + 16, y + 10),
              fit_text(theme, time_label, "ui_bold", 12.6, 280),
              kind="ui_bold", size=12.6, fill=(226, 236, 226))
    draw_text(draw, theme, (CONTENT_X0 + 16 + text_width(theme, time_label,
                                                         "ui_bold", 12.6) + 10,
                            y + 12),
              fit_text(theme, name, "mono", 7.4, 150), kind="mono", size=7.4,
              fill=FAINT)

    if error:
        meta = f"[!] {error}"
        meta_color = WARN
    else:
        kind = _BACKUP_KIND.get(str(getattr(backup, "kind", "")), "备份")
        meta = (f"{kind} · {int(getattr(backup, 'file_count', 0) or 0)} 个文件"
                f" · {_human_size(getattr(backup, 'total_size', 0))}")
        meta_color = DIM
    draw_text(draw, theme, (CONTENT_X0 + 16, y + 36),
              fit_text(theme, meta, "ui", 8.2, 340), kind="ui", size=8.2,
              fill=meta_color)

    if getattr(backup, "is_active", False):
        draw_chip(layer, theme, (CONTENT_X1 - 242, y + 10, CONTENT_X1 - 154,
                                 y + 30), "当前使用中", color=ACCENT, size=8.0)
    elif getattr(backup, "kind", "") == "safety":
        draw_chip(layer, theme, (CONTENT_X1 - 232, y + 10, CONTENT_X1 - 154,
                                 y + 30), "安全备份", color=ACCENT_DIM, size=8.0)

    can_restore = not error
    restore_box = (CONTENT_X1 - 74, y + 22, CONTENT_X1 - 12, y + 52)
    draw_button(layer, theme, restore_box, "恢复", primary=True,
                hover=view.hover == f"backup:restore:{name}", size=9.8,
                disabled=not can_restore)
    regions.append(Region(f"backup:restore:{name}", theme.box(*restore_box)))

    delete_box = (CONTENT_X1 - 142, y + 22, CONTENT_X1 - 82, y + 52)
    draw_button(layer, theme, delete_box, "删除", danger=True,
                hover=view.hover == f"backup:delete:{name}", size=9.8,
                disabled=bool(getattr(backup, "is_active", False)))
    regions.append(Region(f"backup:delete:{name}", theme.box(*delete_box)))
    regions.append(Region(f"backup:row:{name}",
                          theme.box(CONTENT_X0 + 6, y + 4, CONTENT_X1 - 150,
                                    y + ROW_H - 4)))


def _page_backups(image: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    total_size = sum(int(getattr(item, "total_size", 0) or 0)
                     for item in view.backups)
    _page_header(
        layer, theme, "VAULT-TEC // BACKUPS", "备份与恢复",
        f"共 {len(view.backups)} 份备份 · 占用 {_human_size(total_size)}"
        " · 恢复前会自动再备份一次",
    )

    total_pages = max(1, (len(view.backups) + ROWS_PER_PAGE - 1)
                      // ROWS_PER_PAGE)
    page = max(0, min(int(view.backup_page or 0), total_pages - 1))
    visible = view.backups[page * ROWS_PER_PAGE:(page + 1) * ROWS_PER_PAGE]

    if not visible:
        draw_text(draw, theme, (500, 300), "还没有备份",
                  kind="ui_bold", size=18, fill=TEXT, anchor="mt")
        draw_text(draw, theme, (500, 334),
                  "启用汉化时，管理器会自动把原版文件备份到",
                  kind="ui", size=9.4, fill=DIM, anchor="mt")
        draw_text(draw, theme, (500, 352),
                  "FalloutShelter_Data\\.chs_backup\\<时间戳>\\",
                  kind="mono", size=8.6, fill=DIM, anchor="mt")
        draw_card(layer, theme, (CONTENT_X0 + 90, 392, CONTENT_X1 - 90, 470),
                  fill=_alpha(PANEL_ALT, 90), border=_alpha(LINE, 80))
        draw_text(draw, theme, (500, 408), "备份可以随时恢复，恢复后安装记录会被清除。",
                  kind="ui", size=8.8, fill=DIM, anchor="mt")
        draw_text(draw, theme, (500, 430), "建议保留最近一份原版备份。",
                  kind="ui", size=8.8, fill=FAINT, anchor="mt")
    else:
        for index, backup in enumerate(visible):
            _draw_backup_row(layer, theme, view, backup,
                             BODY_TOP + index * ROW_STEP, regions)

    draw_hline(layer, theme, CONTENT_X0, CONTENT_X1, 538, color=LINE, alpha=90)
    open_box = (CONTENT_X0, 548, CONTENT_X0 + 148, 578)
    draw_button(layer, theme, open_box, "打开备份目录",
                hover=view.hover == "action:open_backups", size=9.6)
    regions.append(Region("action:open_backups", theme.box(*open_box)))

    if total_pages > 1:
        prev_box = (CONTENT_X1 - 86, 548, CONTENT_X1 - 50, 578)
        next_box = (CONTENT_X1 - 42, 548, CONTENT_X1 - 6, 578)
        draw_button(layer, theme, prev_box, "‹",
                    hover=view.hover == "pager:backups:prev", size=10)
        draw_button(layer, theme, next_box, "›",
                    hover=view.hover == "pager:backups:next", size=10)
        regions.append(Region("pager:backups:prev", theme.box(*prev_box)))
        regions.append(Region("pager:backups:next", theme.box(*next_box)))
        draw_text(draw, theme, (CONTENT_X1 - 92, 553),
                  f"{page + 1} / {total_pages}", kind="mono", size=8.2,
                  fill=DIM, anchor="rt")
    else:
        draw_text(draw, theme, (CONTENT_X1, 553), "1 / 1", kind="mono", size=8.2,
                  fill=FAINT, anchor="rt")

    image.alpha_composite(layer)
    return regions


# --------------------------------------------------------------------------
# 设置页
# --------------------------------------------------------------------------

def _draw_setting_row(layer: Image.Image, theme: Theme, view: View, y: float,
                      label: str, value: str, buttons, regions) -> None:
    draw = ImageDraw.Draw(layer)
    draw_text(draw, theme, (CONTENT_X0, y), label, kind="mono", size=7.4,
              fill=FAINT)
    draw_text(draw, theme, (CONTENT_X0, y + 14),
              fit_text(theme, value, "ui", 9.6, 420), kind="ui", size=9.6,
              fill=TEXT)
    x_right = CONTENT_X1
    for button_label, action in reversed(buttons):
        width = max(64.0, text_width(theme, button_label, "ui", 9.0) + 26)
        box = (x_right - width, y + 2, x_right, y + 30)
        draw_button(layer, theme, box, button_label,
                    hover=view.hover == action, size=9.0)
        regions.append(Region(action, theme.box(*box)))
        x_right -= width + 8
    draw_dashed(layer, theme, CONTENT_X0, CONTENT_X1, y + 46,
                color=LINE, alpha=110, dash=5, gap=5)


def _page_settings(image: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    _page_header(
        layer, theme, "VAULT-TEC // CONFIG", "设置",
        "游戏目录、Mod 包目录、启动参数与诊断日志。",
    )

    game_path = str(getattr(view.game, "path", "") or "尚未选择")
    rows = [
        ("GAME DIRECTORY // 游戏目录", game_path,
         [("浏览…", "settings:browse"), ("重新检测", "settings:detect")]),
        ("MOD PACKAGES // Mod 包目录", view.mods_dir or "—",
         [("打开", "settings:open_mods")]),
        ("LAUNCH ARGUMENTS // 启动参数", view.launch_args or "（未设置）",
         [("编辑", "settings:edit_args")]),
        ("LOG FILE // 日志文件", view.log_path or "—",
         [("打开日志", "settings:open_log")]),
    ]
    for index, (label, value, buttons) in enumerate(rows):
        _draw_setting_row(layer, theme, view, 208 + index * 56, label, value,
                          buttons, regions)

    # 保留备份开关
    draw_text(draw, theme, (CONTENT_X0, 448),
              "停用 Mod 时保留备份", kind="ui_bold", size=10.4,
              fill=(226, 236, 226))
    draw_text(draw, theme, (CONTENT_X0, 466),
              "推荐开启：停用后仍可从「备份与恢复」页还原。",
              kind="ui", size=8.4, fill=DIM)
    track = (CONTENT_X1 - 58, 448, CONTENT_X1, 474)
    toggle_hover = view.hover == "settings:toggle_keep"
    if view.keep_backup:
        outline_color = ACCENT_BRIGHT if toggle_hover else ACCENT
        outline_alpha = 210 if toggle_hover else 150
    else:
        outline_color = ACCENT if toggle_hover else LINE
        outline_alpha = 200 if toggle_hover else 160
    _rounded(layer, theme.box(*track), theme.px(13),
             fill=_alpha(ACCENT, 60) if view.keep_backup else _alpha(PANEL_ALT, 220),
             outline=_alpha(outline_color, outline_alpha),
             width=max(1, theme.px(1.6 if toggle_hover else 1)))
    knob_x = CONTENT_X1 - 15 if view.keep_backup else CONTENT_X1 - 43
    knob_color = ACCENT_BRIGHT if view.keep_backup else (128, 140, 128)
    ImageDraw.Draw(layer).ellipse(
        theme.box(knob_x - 9, 452, knob_x + 9, 470), fill=knob_color)
    regions.append(Region("settings:toggle_keep", theme.box(
        CONTENT_X1 - 76, 440, CONTENT_X1 + 8, 482)))
    draw_dashed(layer, theme, CONTENT_X0, CONTENT_X1, 492,
                color=LINE, alpha=110, dash=5, gap=5)

    # 版本 / 数据包 / 指南
    version_text = f"管理器 v{view.app_version}"
    if view.payload_version:
        version_text += f" · 内置数据包 v{view.payload_version}"
    draw_text(draw, theme, (CONTENT_X0, 502), version_text, kind="ui", size=8.8,
              fill=DIM)
    if view.payload_error:
        draw_text(draw, theme, (CONTENT_X0, 518),
                  fit_text(theme, "[!] " + view.payload_error, "ui", 8.2, 600),
                  kind="ui", size=8.2, fill=WARN)
    elif view.payload_ready:
        draw_text(draw, theme, (CONTENT_X0, 518), "数据包状态：就绪（READY）",
                  kind="mono", size=7.4, fill=ACCENT_DIM)
    else:
        draw_text(draw, theme, (CONTENT_X0, 518), "数据包状态：缺失（MISSING）",
                  kind="mono", size=7.4, fill=WARN)

    guide_label = "Mod 开发指南 ›"
    draw_link(layer, theme, CONTENT_X1, 502, guide_label,
              view.hover == "link:dev_guide", size=8.8, anchor="rt")
    width = text_width(theme, guide_label, "ui", 8.8)
    regions.append(Region("link:dev_guide", theme.box(CONTENT_X1 - width - 8, 496,
                                                      CONTENT_X1 + 2, 522)))

    save_box = (CONTENT_X0, 552, CONTENT_X0 + 136, 584)
    draw_button(layer, theme, save_box, "保存并返回", primary=True,
                hover=view.hover == "settings:save", size=9.8)
    regions.append(Region("settings:save", theme.box(*save_box)))
    back_box = (CONTENT_X0 + 148, 552, CONTENT_X0 + 220, 584)
    draw_button(layer, theme, back_box, "返回",
                hover=view.hover == "settings:back", size=9.8)
    regions.append(Region("settings:back", theme.box(*back_box)))

    image.alpha_composite(layer)
    return regions


# --------------------------------------------------------------------------
# 弹窗 / 忙碌进度
# --------------------------------------------------------------------------

def input_rect(theme: Theme, modal: dict | None = None) -> tuple[int, int, int, int]:
    return theme.box(500 - 268, 336 - 38, 500 + 268, 336 + 6)


def _modal_geometry(theme: Theme, modal: dict):
    kind = str(modal.get("kind") or "info")
    if kind == "busy":
        width, height = 600.0, 216.0
    elif kind == "input":
        width, height = 600.0, 252.0
    else:
        lines = wrap_text(theme, "\n".join(str(x) for x in modal.get("lines") or []),
                          "ui", 10.2, 496)
        if len(lines) > 24:
            lines = lines[:24]
        width = 600.0
        height = max(176.0, 132.0 + len(lines) * 18.0)
    return 500.0, 340.0, width, height


def _draw_modal(image: Image.Image, theme: Theme, view: View,
                modal: dict | None = None) -> list[Region]:
    modal = dict(modal if modal is not None else (view.modal or {}))
    regions: list[Region] = []
    kind = str(modal.get("kind") or "info")
    busy = kind == "busy"
    danger = kind == "error"
    accent = DANGER if danger else ACCENT

    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    layer.alpha_composite(Image.new("RGBA", image.size, (2, 5, 2, 176)))
    draw = ImageDraw.Draw(layer)

    cx, cy, card_w, card_h = _modal_geometry(theme, modal)
    x0, y0 = cx - card_w / 2.0, cy - card_h / 2.0
    x1, y1 = cx + card_w / 2.0, cy + card_h / 2.0

    shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        theme.box(x0 + 4, y0 + 10, x1 + 4, y1 + 10), radius=theme.px(12),
        fill=(0, 0, 0, 210))
    layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(theme.px(16))))

    draw.rounded_rectangle(theme.box(x0, y0, x1, y1), radius=theme.px(10),
                           fill=(25, 32, 24, 252),
                           outline=_alpha(accent, 170),
                           width=max(1, theme.px(1)))
    draw.rectangle(theme.box(x0, y0 + 14, x0 + 3, y1 - 14), fill=accent)
    draw_text(draw, theme, (x0 + 20, y0 + 12),
              "// VAULT-TEC SYSTEM MESSAGE", kind="mono", size=7.0, fill=FAINT)
    title = str(modal.get("title") or ("正在处理 …" if busy else "提示"))
    draw_text(draw, theme, (x0 + 20, y0 + 26),
              fit_text(theme, title, "ui_bold", 14.6, card_w - 40),
              kind="ui_bold", size=14.6,
              fill=(246, 198, 192) if danger else (230, 240, 230))
    draw_dashed(layer, theme, x0 + 20, x1 - 20, y0 + 56,
                color=LINE, alpha=170, dash=6, gap=4)

    # 四角括角
    arm = theme.px(14)
    pad = theme.px(5)
    for gx, gy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1),
                           (x0, y1, 1, -1), (x1, y1, -1, -1)):
        draw.line([(gx + dx * pad, gy + dy * pad),
                   (gx + dx * (pad + arm), gy + dy * pad)],
                  fill=_alpha(accent, 150), width=max(1, theme.px(1)))
        draw.line([(gx + dx * pad, gy + dy * pad),
                   (gx + dx * pad, gy + dy * (pad + arm))],
                  fill=_alpha(accent, 150), width=max(1, theme.px(1)))

    if busy:
        fraction = max(0.0, min(1.0, float(modal.get("progress") or 0.0)))
        label = str(modal.get("label") or "正在处理 …")
        draw_text(draw, theme, (x0 + 22, y0 + 76),
                  fit_text(theme, label, "ui", 10.0, card_w - 150),
                  kind="ui", size=10.0, fill=TEXT)
        draw_text(draw, theme, (x1 - 22, y0 + 74), f"{int(fraction * 100):02d}%",
                  kind="mono_bold", size=12.0, fill=ACCENT, anchor="rt")
        track = theme.box(x0 + 22, y0 + 100, x1 - 22, y0 + 112)
        draw.rectangle(track, fill=(12, 17, 12, 230),
                       outline=_alpha(LINE, 200), width=max(1, theme.px(1)))
        if fraction > 0:
            fill_w = int((track[2] - track[0]) * fraction)
            draw.rectangle([track[0] + 1, track[1] + 1,
                            track[0] + max(1, fill_w) - 1, track[3] - 1],
                           fill=ACCENT)
        for tick in range(1, 10):
            tx = track[0] + (track[2] - track[0]) * tick // 10
            draw.line([(tx, track[1] + 1), (tx, track[3] - 1)],
                      fill=(10, 14, 10, 200), width=1)
        log_y = y0 + 124
        for line in list(modal.get("logs") or [])[-3:]:
            draw_text(draw, theme, (x0 + 22, log_y),
                      fit_text(theme, str(line), "mono", 8.0, card_w - 44),
                      kind="mono", size=8.0, fill=DIM)
            log_y += 16
        draw_text(draw, theme, (x0 + 22, y1 - 24),
                  "请保持窗口开启，操作完成后会自动关闭。",
                  kind="ui", size=8.2, fill=FAINT)
    elif kind == "input":
        draw_text(draw, theme, (x0 + 22, y0 + 68),
                  fit_text(theme, str(modal.get("label") or ""), "ui", 9.2,
                           card_w - 44), kind="ui", size=9.2, fill=DIM)
        rect = input_rect(theme, modal)
        draw.rectangle(rect, fill=(11, 15, 11, 240),
                       outline=_alpha(ACCENT, 130), width=max(1, theme.px(1)))
        regions.append(Region("modal_input", rect, cursor="xterm"))
        hint = str(modal.get("hint") or "")
        if hint:
            draw_text(draw, theme, (x0 + 22, y0 + 146),
                      fit_text(theme, hint, "ui", 8.2, card_w - 44), kind="ui",
                      size=8.2, fill=FAINT)
        draw_text(draw, theme, (x0 + 22, y0 + 166),
                  "参数会写入管理器配置；下次「启动游戏」时生效。",
                  kind="ui", size=8.0, fill=FAINT)
    else:
        lines = wrap_text(theme, "\n".join(str(x) for x in modal.get("lines") or []),
                          "ui", 10.2, card_w - 44)
        if len(lines) > 24:
            lines = lines[:23] + ["…"]
        line_y = y0 + 72
        for line in lines:
            draw_text(draw, theme, (x0 + 22, line_y), line, kind="ui", size=10.2,
                      fill=DIM if not danger else (236, 210, 206))
            line_y += 18

    if not busy:
        buttons = list(modal.get("buttons") or [])
        if not buttons:
            buttons = [{"id": "modal:ok", "label": "好", "primary": True}]
        count = len(buttons)
        width = 104.0
        gap = 10.0
        total = count * width + (count - 1) * gap
        bx = x1 - 20 - total
        by = y1 - 46
        for index, button in enumerate(buttons):
            label = str(button.get("label") or "确定")
            action = str(button.get("id") or f"modal:{index}")
            box = (bx + index * (width + gap), by, bx + index * (width + gap)
                   + width, by + 32)
            draw_button(layer, theme, box, label,
                        primary=bool(button.get("primary")),
                        danger=bool(button.get("danger")),
                        hover=view.hover == action, size=9.8)
            regions.append(Region(action, theme.box(*box)))
        modal["default_id"] = next(
            (b.get("id") for b in buttons if b.get("default")),
            buttons[-1].get("id") if buttons else None)

    image.alpha_composite(layer)
    return regions


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------

def _chrome(layer: Image.Image, theme: Theme, view: View) -> list[Region]:
    regions: list[Region] = []
    regions.extend(_draw_header(layer, theme, view))
    regions.extend(_draw_nav(layer, theme, view))
    _draw_footer(layer, theme, view)
    return regions


def render_page(view: View) -> tuple[Image.Image, list[Region]]:
    """渲染整页，返回 (RGB 图片, 可点击区域列表)。"""
    theme = Theme(view.scale)
    image = _base_image(theme.W, theme.H).copy().convert("RGBA")

    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    regions = _chrome(layer, theme, view)

    page = str(view.page or "main")
    if page == "mods":
        regions.extend(_page_mods(image, theme, view))
    elif page == "backups":
        regions.extend(_page_backups(image, theme, view))
    elif page == "settings":
        regions.extend(_page_settings(image, theme, view))
    else:
        page = "main"
        regions.extend(_page_main(image, theme, view))

    # 页面层与 chrome 一起合成（页面里的半透明卡片需要正确叠加）
    base = image.copy()
    base.alpha_composite(layer)

    if view.modal:
        regions.extend(_draw_modal(base, theme, view))
    elif view.busy:
        busy_modal = {
            "kind": "busy",
            "title": "正在处理 …",
            "progress": view.progress,
            "label": view.progress_label,
            "logs": list(view.busy_log),
        }
        regions.extend(_draw_modal(base, theme, view, busy_modal))

    base.alpha_composite(_crt_overlay(theme.W, theme.H))
    return base.convert("RGB"), regions


def render(view: View) -> tuple[Image.Image, list[Region]]:
    """兼容 Wavetale 的入口名。"""
    return render_page(view)


def save_png(view: View, path) -> tuple[int, int]:
    """离屏渲染并保存 PNG（--screenshot 使用）。返回像素尺寸。"""
    image, _regions = render_page(view)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, "PNG", optimize=True)
    return image.size
