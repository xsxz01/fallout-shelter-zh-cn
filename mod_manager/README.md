# Fallout Shelter 简体中文汉化 · Mod 管理器

一个无终端窗口的 Mod 管理器：管理内置的《辐射：避难所》简体中文汉化数据包，
也可以导入第三方 `.zip` Mod，并在需要时一键还原原版。

界面采用 Pip-Boy / 避难所终端风格：黑绿单色、CRT 扫描线、噪点、暗角、
圆角暗色面板与荧光绿括角。**所有背景、面板、图标均由 Pillow 程序化生成，
不包含任何游戏美术资源。**

> 管理器版本 **2.0.1**（`mm_core.APP_VERSION`）。内置汉化数据包的版本由
> `dist/payload.zip` 里的 `manifest.json` 决定，界面顶部与状态栏会自动显示。

![概览](../docs/assets/manager-main.png)

![Mod 管理](../docs/assets/manager-mods.png)

![备份与恢复](../docs/assets/manager-backups.png)

![设置](../docs/assets/manager-settings.png)

> 截图由渲染器离屏生成，尺寸 1000×680；实际窗口会按系统 DPI 放大。

## 功能

- 自动检测 Steam 库中的 Fallout Shelter（AppID `588430`），也可手动选择目录
- 管理内置汉化数据包：安装 / 停用 / 校验，安装前自动备份 `data.unity3d`
- 导入第三方 `.zip` Mod，逐文件 SHA256 校验后复制到管理器 Mod 目录
- 备份快照浏览、恢复、删除；恢复前自动再创建一份安全备份
- 启动游戏、打开游戏 / Mod / 备份目录、附加启动参数、查看日志
- 高 DPI 缩放、鼠标悬停高亮、滚轮翻页、方向键焦点、Esc / Enter
- 安装 / 卸载 / 恢复全部在后台线程执行，界面实时显示进度、百分比与日志

## 页面

| 页面 | 内容 |
|---|---|
| 概览 `main` | 终端在线状态、游戏目录、汉化状态、数据包 / 备份摘要；安装 / 停用、校验、启动、打开目录 |
| Mod 管理 `mods` | 内置 / 已导入 / 便携 `mods\*.zip` 列表；状态、版本、文件数、体积；安装 / 停用 / 校验；导入 Mod 包；打开 Mod 目录；分页；Mod 包格式与开发指南入口 |
| 备份与恢复 `backups` | `.chs_backup\<时间戳>\` 快照；恢复 / 删除；当前使用中的备份受保护；打开备份目录 |
| 设置 `settings` | 游戏目录（浏览 / 重新检测）、Mod 包目录、启动参数、停用后是否保留备份、版本与数据包状态、日志、Mod 开发指南、保存并返回 |

所有危险操作（安装、停用、恢复、删除）都会先弹出终端风格确认框；
操作进行中会锁定界面并显示进度，避免把游戏文件留在中间状态。

## 交互

| 操作 | 行为 |
|---|---|
| 鼠标移动 | 区域悬停高亮，指针变为手形 |
| 左键 | 触发按钮 / 行 / 导航 |
| 滚轮 | 在 Mod、备份页翻页 |
| `↑` `↓` `←` `→` | 在可点击区域之间移动焦点 |
| `Enter` | 执行当前焦点；弹窗中执行默认按钮 |
| `Esc` | 关闭弹窗；非概览页返回概览 |
| `F5` | 重新扫描游戏状态、Mod 与备份 |

## 运行

前置：Python 3.11+、Pillow。源码运行（无需打包）：

```powershell
# 开发模式窗口
python mod_manager/main.py

# 指定初始页面 / 游戏目录 / 数据包 / 缩放
python mod_manager/main.py --page mods --game "D:\SteamLibrary\steamapps\common\Fallout Shelter"
python mod_manager/main.py --payload dist\payload.zip --scale 1.25

# 离屏渲染四张文档截图（不打开窗口）
python mod_manager/main.py --screenshot docs/assets

# 无窗口自检（假游戏：安装 / 校验 / 卸载 / 备份恢复 / 导入）
python mod_manager/main.py --selftest selftest.json

python mod_manager/main.py --version
```

发布版可执行文件名为 `FalloutShelter_Mod_Manager.exe`，由仓库根目录的
`build_mod_manager.ps1` 打包（PyInstaller onefile + 内嵌 payload）。构建脚本由
管理器核心维护，本文不重复其参数。

## 游戏运行中保护

`FalloutShelter_Data\data.unity3d` 是游戏启动时读取的唯一资源包。如果在游戏仍在
启动/加载时替换它，Unity 会在读取资源时崩溃。因此管理器在以下操作前会检测
`FalloutShelter.exe` 是否正在运行：

- 安装 / 切换 Mod
- 停用 / 恢复原版
- 从备份快照恢复

检测到游戏运行时直接拒绝操作，并提示先完全退出游戏。首次启动或刚安装后，进入
主菜单可能需要 **30–60 秒**；加载期间请不要停用或恢复，否则会破坏正在读取的文件。

## 路径

| 内容 | 位置 |
|---|---|
| 配置 | `%LOCALAPPDATA%\FalloutShelterModManager\config.json` |
| 日志 | `%LOCALAPPDATA%\FalloutShelterModManager\logs\manager.log` |
| 导入的 Mod 包 | `%LOCALAPPDATA%\FalloutShelterModManager\mods\*.zip` |
| 便携 Mod（可选） | exe 同级的 `mods\*.zip`，存在时自动扫描 |
| 安装记录 | `<游戏>\FalloutShelter_Data\.chs_install.json` |
| 备份 | `<游戏>\FalloutShelter_Data\.chs_backup\<YYYYmmdd-HHMMSS>\` |

测试或多环境隔离时可用环境变量覆盖：
`FS_MM_HOME`（管理器数据目录）、`FS_MM_MODS_DIR`（Mod 目录）、
`FS_MM_PAYLOAD`（payload 路径）。

## Mod 包格式

zip 根目录（或与文件同一层目录）包含 `manifest.json`：

```json
{
  "name": "示例 Mod",
  "version": "1.0.0",
  "game_appid": "588430",
  "game_version": "2.8.0",
  "built_at": "2026-12-09T08:00:00+08:00",
  "description": "可选说明",
  "files": [
    {
      "path": "data.unity3d",
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "size": 484736375
    }
  ]
}
```

约束：

- `path` 只能是 `FalloutShelter_Data` 根目录下的单个文件名；当前游戏只允许
  `data.unity3d`，不支持子目录、盘符、`..`、Windows 保留名或非法字符。
- `sha256` 必须是 64 位十六进制；`size` 为字节数，提供时会与 zip 内实际大小比对。
- `game_appid` 可选；提供时必须是 `588430`，否则拒绝导入。
- zip 内除 `manifest.json` 与清单列出的文件外，多余文件不会安装。
- 同一时间只启用一个 Mod：安装新 Mod 时会先停用并恢复原版。

安装流程（复用 `installer/install_core.py`）：

1. 解包到临时目录，逐文件校验 SHA256；
2. 把将被覆盖的原文件备份到 `.chs_backup\<时间戳>\` 并写入 `backup_manifest.json`；
3. 复制到 `FalloutShelter_Data`，复制后再次校验；
4. 原子写入 `.chs_install.json`；
5. 任一步失败：用备份还原已替换文件、删除新增文件与记录，再把异常交给界面。

## 文件结构

```
mod_manager/
  main.py          # 入口：GUI / --selftest / --screenshot / --version
  mm_ui.py         # Tkinter 窗口、命中区域、键盘焦点、弹窗、后台任务
  mm_render.py     # 纯 Pillow 渲染：背景、面板、四个页面、弹窗、Region
  mm_core.py       # 配置、目录扫描、zip 适配、安装 / 卸载 / 备份 / 恢复 / 启动
  mm_selftest.py   # 无窗口自检（假游戏）
  README.md
installer/
  install_core.py  # 共享安装核心（纯标准库）
  make_icon.py     # 程序化生成 icon.ico
  icon.ico
```

## 渲染与开发说明

界面由 `mm_render.render_page(view)` 一次性绘制成一张 PIL 图片，同时返回
`list[Region]`（可点击矩形 + 鼠标指针）。Tkinter 只做三件事：贴图、按 Region
命中、处理键盘 / 鼠标。因此没有 ttk 控件边框，也能保证深色面板、扫描线和
统一字体。

关键 API：

```python
import mm_render as ui

view = ui.View(page="mods", mods=..., active_key=..., scale=1.25)
image, regions = ui.render_page(view)   # PIL.Image + [Region, ...]
ui.save_png(view, "docs/assets/manager-mods.png")   # 离屏保存
```

- `View` 字段与 Wavetale 版本保持一致：
  `page / game / payload_ready / payload_version / payload_error / mods /
  active_key / mod_page / backups / backup_page / hover / busy / progress /
  progress_label / busy_log / modal / status / keep_backup / launch_args /
  mods_dir / log_path / app_version / scale`。
- `Theme` 负责 DPI 缩放与字体缓存；`Region` 的坐标是设备像素，可直接与
  Tkinter 事件坐标比较。
- 新增页面：在 `mm_render` 写一个 `_page_xxx(image, theme, view)`，返回 Region
  列表，并在 `render_page` 里分发；`mm_ui` 只需处理新增 Region 的 `id`。

视觉实现：

- 调色板：背景 `#0E120E`，面板 `#171D17 / #1F261F`，线 `#3A4A3A`，
  正文 `#D6E0D6`，弱化 `#8C998C`，强调 `#8FE08A / #C8FFC0`，
  警告 `#FFCC66`，危险 `#FF6B5E`。
- 背景：深绿黑渐变、荧光绿柔光、52×42 逻辑像素的暗网格、CRT 扫描线、
  噪点与暗角，全部由 Pillow 生成并缓存。
- 字体：标题 `Bahnschrift SemiCondensed`（SemiBold 实例），等宽
  `Cascadia Mono` / `Consolas`，中文正文 `Microsoft YaHei UI`；
  全部从 `C:\Windows\Fonts` 探测，缺失时回退系统默认字体。
  标题 / 等宽字符串中的中文会自动回退到雅黑，不会出现方块。
- 布局：1000×680 逻辑像素，面板居中（52,28)–(948,652)；顶部 VAULT-TEC
  标识与版本徽标，左侧四项导航与状态摘要，右侧内容区，底部状态栏。
- 图标：`python installer/make_icon.py` 用 Pillow 画出避难所大门，
  输出 16–256 px 多尺寸 `installer/icon.ico`。

## 已知限制

1. 同一时间只能启用一个 Mod；Mod 文件只支持 `data.unity3d`。
2. 游戏运行中安装会因文件占用失败；管理器会自动回滚，建议先退出游戏。
3. Steam「验证游戏文件完整性」或游戏更新会覆盖 Mod，需要重新安装。
4. 每份备份约等于一个 `data.unity3d`（当前约 460 MB），可在备份页删除旧快照。
5. 无代码签名，PyInstaller 单文件程序可能被杀毒软件误报。
6. 恢复旧备份会清除当前安装记录；如仍需 Mod，请重新安装。

完整的汉化包打包 / 开发说明见仓库
[`docs/MOD_DEV_GUIDE.md`](../docs/MOD_DEV_GUIDE.md)；管理器的「设置」页与
「Mod 管理 → Mod 包格式说明」都提供入口。
