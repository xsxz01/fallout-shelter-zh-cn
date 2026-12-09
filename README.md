# Fallout Shelter 2.8.0 简体中文汉化 Mod

[![Latest release](https://img.shields.io/github/v/release/xsxz01/fallout-shelter-zh-cn)](https://github.com/xsxz01/fallout-shelter-zh-cn/releases/latest)

《辐射：避难所》（Fallout Shelter）Steam 版（AppID `588430`）没有官方简体中文，也没有语言切换菜单。本项目以**纯资源替换**的方式，把 2.8.0 的全部界面、任务、对话、物品与教程文本替换为简体中文，并内置支持中文显示的 SimHei 字体，不修改游戏可执行文件。

> **日常使用只需要 [`FalloutShelter_Mod_Manager.exe`](#1-mod-管理器)。** 管理器内置「Fallout Shelter 简体中文汉化」Mod，下载后打开、安装即可；旧版单文件安装器已移除。

> 仅用于你合法拥有的游戏副本。游戏文本、字体与资源版权归 Bethesda Softworks / ZeniMax 所有。
> 本仓库的代码以 MIT 协议发布；游戏资源与第三方字体不适用 MIT。

## 快速开始

1. 退出游戏。
2. 从 [Releases](https://github.com/xsxz01/fallout-shelter-zh-cn/releases) 下载 `FalloutShelter_Mod_Manager.exe`。
3. 打开管理器，确认它自动找到游戏目录（找不到时手动选择包含 `FalloutShelter.exe` 的目录）。
4. 进入 **管理 Mod**，选中内置的「Fallout Shelter 简体中文汉化」，点击 **安装**。
5. 通过 Steam 正常启动游戏，界面即为中文——游戏内不需要、也没有语言切换选项。

> **首次启动可能需要 30–60 秒。** 管理器会检测 `FalloutShelter.exe` 是否正在运行；
> 游戏运行或加载期间，安装 / 停用 / 恢复都会被拒绝。请先完全退出游戏再操作。

需要还原时，在 **管理 Mod** 点击 **停用**，或到 **备份与恢复** 恢复任一快照。

![Mod 管理器](docs/assets/manager-main.png)

## 汉化内容与数据量

| 项目 | 数量 |
|---|---:|
| 2.8.0 本地化词条总数 | **17,182** |
| 其中 2.8.0 新增词条 | **3,109** |
| 2.7.0 词条总数（对比） | 14,073 |
| 内嵌 Font 资源替换 | 7 个 |

- 语言槽沿用第 0 项 `English`，17,182 条词条中 17,116 条已写回简体中文；其余为纯符号、空串或无需翻译的原文。因此中文/英文 Steam 客户端都会直接显示中文。
- 7 个内嵌 `Font` 资源全部替换为 **SimHei 精简子集**（GB2312 常用字、拉丁字母、数字、标点与基础西里尔字母）。
- 安装时清空 `FontManager.m_fontsLists[*].m_customFonts`，避免仅含 ASCII 的位图字体导致中文显示为空。
- 教程中的 `{BUILD}`、`{HAMMER ICON}` 等高亮文本按语境翻译，真正的格式占位符 `{0}`、`{1}` 与按键标记 `[A]`、`[RT]` 保持不变。
- 只修改一个文件：`FalloutShelter_Data\data.unity3d`；其余语言列与打包资源保持原样。

## 主要组件

### 1. Mod 管理器

`FalloutShelter_Mod_Manager.exe`，日常使用的唯一入口。单文件窗口程序，无需安装 Python 或其他运行库。

- 自动检测 Steam 库中的 Fallout Shelter，也可手动选择游戏目录
- 内置「Fallout Shelter 简体中文汉化」Mod，打开即可安装
- 导入外部 `.zip` Mod，安装前逐文件校验 SHA256
- 安装前自动备份原文件，失败自动回滚
- 浏览、恢复、删除 `.chs_backup` 备份快照
- 直接启动游戏、打开游戏目录、查看安装状态与日志
- Fallout Pip-Boy 风格界面：单色荧光绿、黑绿底、CRT 扫描线，全部由 Pillow 程序化绘制

![管理 Mod](docs/assets/manager-mods.png)

### 2. 内置汉化 Mod

管理器内嵌完整的汉化数据包（`payload.zip`），安装后即完成文本与字体替换。

- 覆盖 2.8.0 的 17,182 条词条，包含 2.8.0 新增的 3,109 条
- 替换 7 个内嵌字体，中文可正常渲染
- 只替换 `FalloutShelter_Data\data.unity3d` 一个文件
- 安装前备份原文件，可随时停用恢复英文

### 3. 翻译编辑器

仓库内附 Tkinter 可视化编辑器，只依赖 Python 标准库，方便继续人工微调机翻。

- 读取 `resources/langsource_orig.json`、`resources/translations_cache.json` 与 `config/overrides.json`
- 支持搜索、筛选、逐条修改、恢复机翻、导出清单
- 人工覆盖写入 `config/overrides.json`，优先级最高
- 修改后点“保存修改”，再点“构建补丁”即可重新生成汉化 bundle

启动方式：双击 `scripts/启动编辑器.bat`，或运行 `python src/localization_gui.py`。

### 4. 数据与构建

- `src/`：字体生成、bundle 写回、机翻、校验、编辑器等 Python 工具
- `tools/`：manifest 刷新、payload 打包、最终校验
- `installer/install_core.py`：管理器与安装流程共用的纯标准库安装核心
- `mod_manager/`：Mod 管理器源码（核心逻辑、界面、渲染、自检）
- `dist/`：`gamefiles/data.unity3d`、`manifest.json`、`payload.zip`、管理器 exe

## 安装与卸载

### 使用 Mod 管理器（推荐）

1. 退出游戏，运行 `FalloutShelter_Mod_Manager.exe`。
2. 在 **设置** 中确认或手动选择游戏目录。
3. 进入 **管理 Mod**，选中内置汉化，点击 **安装**。
4. 安装完成后通过 Steam 启动游戏，无需任何语言设置。
5. 需要还原时点击 **停用 / 恢复原版**；也可以在 **备份与恢复** 中恢复旧快照。

管理器会把被覆盖的文件备份到 `FalloutShelter_Data\.chs_backup\<YYYYmmdd-HHMMSS>\`，并写入安装记录 `FalloutShelter_Data\.chs_install.json`。

- 备份目录内的 `backup_manifest.json` 记录备份时间、游戏目录与每个原文件的 SHA256。
- 安装记录记录 Mod 名称、版本、安装时间、备份目录，以及安装前后的文件哈希。
- 游戏更新或 Steam“验证文件完整性”会还原 `data.unity3d`，重新在管理器中安装即可。
- 同一时间只启用一个 Mod；已安装其他 Mod 时需先停用。

面向玩家的纯文本步骤见 [`docs/安装说明.txt`](docs/安装说明.txt)。

## Mod 开发

Fallout Shelter 的 Mod 是**资源型 Mod**：用修改后的 `data.unity3d` 替换 `FalloutShelter_Data\data.unity3d`，不注入 DLL，也不修改可执行文件。

一个合法的 Mod 包是根目录含 `manifest.json` 的 `.zip`，资源文件与它平铺：

```text
my-mod.zip
├─ manifest.json
└─ data.unity3d
```

`manifest.json` 的 `files[]` 列出每个文件的 `path`、`size` 与 `sha256`；`game_appid` 必须是 `"588430"`。管理器导入后会重新校验，安装前自动备份，失败自动回滚。

- 字段说明、包结构、安装记录与安全限制：见 [Mod 开发指引](docs/MOD_DEV_GUIDE.md)
- 用 `tools/finalize_manifest.py` 刷新哈希，用 `tools/make_payload.py` 打包
- 用管理器“导入 Mod 包 → 校验 → 安装”完成测试

## 技术方案简述

- Unity `6000.0.58f2`，`data.unity3d` 是 Unity Bundle，内部 serialized file 为 `resources.assets`
- I2 Localization 语言源是 `resources.assets` 中的 MonoBehaviour（2.8.0 为 `path_id = 20967`），字段 `mTerms` / `mLanguages`
- FontManager（`path_id = 20977, 20978`）的 `m_customFonts` 在安装时清空
- 语言槽 0 名称保持 `English`，只替换 `Languages[0]` 的文本，避免改动语言列表结构
- 构建使用流式 bundle 写入器，把数 GB 的未压缩数据放在临时文件，避免 UnityPy 默认 `save()` 的内存峰值
- 翻译优先级：`overrides.json`（人工） > `SHORT_MAP`（术语） > `translations_cache.json`（机翻） > 英文原文

更详细的逆向结论见 [`docs/TECH_NOTES.md`](docs/TECH_NOTES.md)。
游戏版本更新时的适配流程与踩坑清单见 [`docs/UPDATE_GUIDE.md`](docs/UPDATE_GUIDE.md)。

## 构建

环境要求：Windows、Python 3.10+（当前使用 3.14 64-bit）、已安装 Steam 版 Fallout Shelter 2.8.0。

```powershell
python -m pip install -r requirements.txt
python build_all.py
```

也可以使用 [uv](https://docs.astral.sh/uv/)：

```powershell
uv sync
uv run python build_all.py
```

`build_all.py` 依次完成：

1. `python src/make_font.py` — 从 `C:\Windows\Fonts\simhei.ttf` 生成精简字体
2. `python src/build_patch.py` — 从 2.8.0 英文原版构建（首次运行时缓存为 `data.unity3d.en.bak`），写回词条、替换字体，输出 `dist/gamefiles/data.unity3d`
3. `python tools/finalize_manifest.py --dir dist/gamefiles --manifest dist/manifest.json --version 2.0.1`
4. `python tools/make_payload.py --gamefiles dist/gamefiles --manifest dist/manifest.json --out dist/payload.zip`
5. `pwsh -NoProfile -File build_mod_manager.ps1` — 生成 `dist/FalloutShelter_Mod_Manager.exe`

常用开关：

| 开关 | 说明 |
|---|---|
| `--game PATH` | 指定游戏根目录（含 `FalloutShelter.exe`），默认读取 `FS_GAME_DIR` 或 Steam 默认路径 |
| `--translate` | 构建前运行 `src/extract_source.py`、`src/translate.py` 与 `src/retry_missing.py`，重新提取并补齐翻译（耗时较长） |
| `--skip-manager` | 只生成 bundle / manifest / payload，不构建管理器 exe |
| `--skip-payload` | 跳过 payload 打包，必须与 `--skip-manager` 同时使用 |
| `--skip-installer` | 兼容保留：旧 Win32 安装器已移除，此开关不再有任何效果 |

构建 Mod 管理器还需要 [PyInstaller](https://pyinstaller.org/)（当前约定 6.22.3）：

```powershell
python -m pip install pyinstaller==6.22.3
```

`python build_all.py --help` 可查看全部参数。构建失败时脚本会打印失败步骤并以非零码退出。

## 目录结构

```text
src/                   字体、bundle 写回、机翻、编辑器等 Python 工具
tools/                 manifest 刷新、payload 打包、最终校验
installer/
  install_core.py      纯标准库安装核心（备份 / 校验 / 安装 / 回滚）
mod_manager/           Mod 管理器（核心逻辑、界面、渲染、自检）
resources/             原版词条、机翻缓存、字体字符集、翻译清单
config/                人工覆盖、花括号映射、版本号
scripts/               启动编辑器、安装依赖
dist/                  构建产物（已忽略）
docs/                  安装说明、Mod 开发指引、技术笔记、版本更新指南、视频脚本
changelogs/            按版本归档的更新日志
```

历史版本的更新日志见 [`changelogs/`](changelogs/)。

## 已知限制

1. **机翻为默认文本**：专有名词与语气可能不够理想，可用编辑器人工微调后重新构建。
2. **游戏更新会覆盖**：Steam 更新或“验证文件完整性”会还原 `data.unity3d`，需要重新安装；管理器保留的备份可用于恢复。
3. **图片/贴图中的英文无法替换**：标题 LOGO 等美术资源不经过文本系统。
4. **极少数生僻字可能缺字**：字体为 GB2312 常用字子集，覆盖绝大多数日常用字；玩家自定义名称中的生僻字可能显示为方框。
5. **杀毒软件误报**：管理器为 PyInstaller 单文件程序，部分杀毒软件可能误报，请从官方 Release 下载并核对 SHA256 后加入白名单。
6. **仅支持 Windows 与 Steam 版**：依赖 Steam 库检测与 Windows 文件路径。
7. **一次只启用一个 Mod**：不同 Mod 通常覆盖同一个 `data.unity3d`，管理器会要求先停用当前 Mod。

## 字体与许可

- **代码**：MIT，见 [`LICENSE`](LICENSE)。
- **游戏资源与文本**：版权归 Bethesda Softworks / ZeniMax 所有，仅用于个人汉化研究，不随代码的 MIT 许可分发。
- **中文字体**：构建时从本机 `C:\Windows\Fonts\simhei.ttf`（SimHei，中易 / 微软）生成精简子集。字体文件不单独随仓库分发，使用时请遵守系统字体许可，仅用于个人汉化。

## 反馈

欢迎在 [GitHub Issues](https://github.com/xsxz01/fallout-shelter-zh-cn/issues) 反馈翻译、排版或兼容性问题。提交时请附上：

- 游戏版本（当前目标 2.8.0）与 Steam AppID（`588430`）
- 出问题的界面或对话截图
- 管理器日志（设置页可打开）与安装记录 `.chs_install.json`（如相关）
