# Fallout Shelter 2.8.0 简体中文汉化 — 技术笔记

> 本文记录 2.8.0（Steam，AppID `588430`）的实测结论与构建实现。所有结论基于正版客户端，
> 游戏根目录默认：
> `D:\Program Files (x86)\Steam\steamapps\common\Fallout Shelter`

## 1. 概览

| 项 | 值 |
|---|---|
| 游戏版本 | Fallout Shelter 2.8.0（Steam） |
| Unity 版本 | `6000.0.58f2`（2.8.0 未变化） |
| 可执行文件 | `FalloutShelter.exe` |
| 数据目录 | `FalloutShelter_Data` |
| 唯一修改文件 | `FalloutShelter_Data\data.unity3d` |
| 词条总数 | 17,182 |
| 2.7.0 词条总数 | 14,073 |
| 2.8.0 新增词条 | 3,109 |
| 内嵌 Font 替换 | 7 个（`path_id` 1777..1782 与 68） |

游戏没有语言切换菜单，也没有官方简体中文。汉化采用**纯资源替换**：

- 不修改 `FalloutShelter.exe` / `GameAssembly.dll`，不注入 DLL。
- 只替换 `data.unity3d` 中的本地化文本与字体资源。
- 语言槽 0 的名称保持 `English`，但 `Languages[0]` 的绝大多数文本替换为简体中文。
  这样无需改动语言列表结构，中文/英文客户端都会直接显示中文。

> 2.8.0 更新后，游戏目录中的 `data.unity3d` 是新的英文原版。
> 构建脚本会把这份 2.8.0 英文原版缓存为 `data.unity3d.en.bak` 再读取；
> 如果 `en.bak` 仍是 2.7.0 的旧备份（14,073 条），脚本会拒绝使用。
> 因此首次构建前请确保游戏文件是 2.8.0 英文原版（必要时在 Steam 中验证完整性）。

## 2. data.unity3d 与 resources.assets

`data.unity3d` 是一个 Unity Bundle，内部 serialized file 为 `resources.assets`。
文本、`Font` 与 `FontManager` 都在这个 serialized file 中。

读取方式：

```python
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

gen = TypeTreeGenerator("6000.0.58f2")
gen.load_local_game(game_dir)          # 从游戏安装目录读取类型信息
env = UnityPy.load(bundle_path)
env.typetree_generator = gen
assets = env.file.files["resources.assets"]
```

IL2CPP 的 MonoBehaviour 没有随包 TypeTree，必须先
`generate_monobehaviour_node()` 生成节点，再修正对齐后用
`read_value(node, reader, TypeTreeConfig(True, assets, False))` 读取；
写回使用 `write_typetree`。

## 3. 语言源对象（I2 Localization）

2.8.0 中语言源 MonoBehaviour 的 `path_id = 20967`，字段为：

- `mTerms`：`TermData[]`，共 **17,182** 条；每条含 `Term`、`Languages`、`Languages_Touch` 等。
- `mLanguages`：语言定义列表；`mLanguages[0].Name` 保持 `"English"`。

关键变化：2.7.0 的语言源 `path_id` 是 20953，2.8.0 中 20953 已经变成 Sprite。
**不要写死旧 ID**。构建脚本采用动态定位：

1. 遍历 `resources.assets` 的所有 MonoBehaviour；
2. 生成 typetree node；
3. 顶层字段含 `mTerms` 的即语言源；
4. 顶层字段含 `m_fontsLists` 的即 FontManager。

生成节点后需要修正两处 Unity 对齐 / 容器类型问题：

- `m_Enabled`（`UInt8`）后需要 4 字节对齐（`m_MetaFlag |= 0x4000`）。
- 生成器把 `List<T>` / `string[]` 标成元素类型；对非 `char` 的数组节点改回 `vector`。

`mTerms` 的条目数量必须保持 17,182，不能在写回时丢失新增 Term。

### 3.1 2.8.0 新增文本

2.8.0 相对 2.7.0 新增 **3,109** 个 Term。旧 `translations_cache.json` 中约有
**3,031** 条新增英文源串没有对应译文，需要补翻译。其余新增条目多为纯数字、
符号或空串，不需要机翻。

补翻译流程：

```powershell
python src/extract_source.py      # 从 2.8.0 原版重新提取词条（更新版本时）
python src/translate.py           # 批量机翻缺失条目
python src/retry_missing.py       # 补漏并丢弃损坏/含占位符残留的译文
```

## 4. 字体与 FontManager

2.8.0 中的字体相关对象：

| 对象 | path_id | 说明 |
|---|---|---|
| Font | 1777..1782, 68 | 共 7 个内嵌 `Font` 资源 |
| FontManager | 20977, 20978 | 2 个 MonoBehaviour，字段 `m_fontsLists` |

中文字体方案：

1. 从 `C:\Windows\Fonts\simhei.ttf` 生成 SimHei 精简子集，覆盖：
   GB2312 一级+二级汉字、Latin-1、基础西里尔、常用标点、CJK 标点、全角字符，
   以及当前译文实际用到的全部字符。
2. 删除 Unity 6 legacy 字体渲染不兼容的表：
   `vhea`、`vmtx`、`STAT`、`BASE`、`GDEF`、`GPOS`、`GSUB`、`DSIG`、
   `meta`、`LTSH`、`VDMX`、`hdmx`、`cvt `、`fpgm`、`prep`。
3. 子集化时使用 `--no-prune-unicode-ranges`，并把 `OS/2` 的 Unicode / 代码页范围
   修正为包含简体中文。
4. 把 7 个 `Font.m_FontData` 全部替换为生成后的 TTF；字节头应为 `00 01 00 00`。
5. 清空两个 FontManager 中每一项的 `m_customFonts`，避免仅含 ASCII 的位图字体
   覆盖动态字体，导致中文显示为空。

字体文件不随仓库分发，构建机需要本机存在 `C:\Windows\Fonts\simhei.ttf`。

## 5. 写回流程与内存

`src/build_patch.py` 的流程：

1. 读取 `translations_cache.json` 与 `config/overrides.json`；
2. 读取 `resources/fonts/simhei_fixed.ttf`；
3. 通过 `project_paths.prepare_build_source()` 确认构建源：游戏当前
   `data.unity3d` 是 2.8.0 英文原版时，先缓存为 `data.unity3d.en.bak`；
   若 `en.bak` 是 2.7.0 旧备份（14,073 条）则拒绝构建；
4. 动态定位语言源与 FontManager；
5. 按优先级写入 `Languages[0]`，替换 7 个 Font，清空 `m_customFonts`；
6. 用 `src/bundle_writer.py` 的流式写入器输出
   `dist/gamefiles/data.unity3d`。

`bundle_writer.save_bundle()` 把数 GB 的未压缩 Bundle 数据写入临时文件，
再交给压缩 / 写出流程，避免 UnityPy 默认 `save()` 同时在内存中保留
完整文件数据与压缩结果。构建峰值内存与最终 bundle 大小相关，建议预留充足磁盘空间。

## 6. 翻译数据与优先级

| 文件 | 作用 |
|---|---|
| `resources/langsource_orig.json` | 从原版提取的 17,182 条词条 |
| `resources/translations_cache.json` | 机器翻译缓存（以英文源串为 key） |
| `config/overrides.json` | 人工覆盖，优先级最高 |
| `config/brace_map.json` | 花括号高亮文本映射 |
| `resources/翻译清单.csv` | 导出的对照清单 |
| `resources/font_chars.txt` | 字体子集实际保留的字符 |

翻译优先级：

```text
config/overrides.json（人工 UI）
  > SHORT_MAP（术语 / 缩写）
  > translations_cache.json（机翻）
  > 英文原文
```

### 6.1 花括号高亮文本

教程里的 `{BUILD}`、`{HAMMER ICON}` 不是本地化占位符。
`TutorialMessageItem.ConvertMessageColors()` 只把 `{` / `}` 替换成高亮颜色标签，
括号内部仍会原样显示。因此必须翻译括号内的文字：

- `{BUILD}` → `{建造}`
- `{HAMMER ICON}` → `{锤子图标}`
- `{DWELLER'S SPECIAL}` → `{居民的特殊属性}`

真正的格式占位符 `{0}`、`{1}` 和按键标记 `[A]`、`[Y]`、`[RT]` 保持不变。

## 7. 校验

构建完成后建议回读 `dist/gamefiles/data.unity3d` 校验：

- `mTerms` 仍为 17,182 条；
- `mLanguages[0].Name == "English"`，且 `Languages[0]` 绝大多数包含 CJK；
- 两个 FontManager 的 `m_customFonts` 全部为空；
- 7 个 `Font` 的 `m_FontData` 均以 `00 01 00 00` 开头且大小合理；
- bundle 能被 UnityPy 重新加载；
- `dist/manifest.json` 中 `data.unity3d` 的 `size` / `sha256` 与实际文件一致；
- `dist/payload.zip` 根目录只有 `manifest.json` 与 `data.unity3d`，
  且 zip 内 `data.unity3d` 的 SHA256 与 manifest 一致。

## 8. 与 2.7.0 的差异

| 项 | 2.7.0 | 2.8.0 |
|---|---|---|
| 语言源 path_id | 20953 | **20967**（20953 已变成 Sprite） |
| FontManager path_id | 20963, 20964 | **20977, 20978** |
| 词条总数 | 14,073 | **17,182** |
| 新增词条 | — | **3,109** |
| 构建输入 | `data.unity3d.en.bak` | 游戏当前 `data.unity3d`（校验后缓存为 `.en.bak`） |
| 发布形态 | 单文件安装器 + payload | **Mod 管理器 + 内置 Mod payload** |

因此脚本必须动态定位对象，不能沿用 2.7.0 的固定 path_id；
构建前还必须确认 `data.unity3d.en.bak` 是 17,182 条的 2.8.0 英文原版，
不能直接使用 14,073 条的 2.7.0 旧备份，否则会把旧文本写回 2.8.0。

## 9. 参考

- 游戏版本更新适配、测试与发布清单：[`docs/UPDATE_GUIDE.md`](UPDATE_GUIDE.md)
- Mod 包格式与安装行为：[`docs/MOD_DEV_GUIDE.md`](MOD_DEV_GUIDE.md)
- 安装说明：[`docs/安装说明.txt`](安装说明.txt)
- UnityPy `1.25.3`、`fontTools` `4.63.0`
