# 游戏版本更新适配指南

面向维护者。游戏（Fallout Shelter）每次 Steam 更新后，按本文重新提取、翻译、构建、
测试并发布汉化 Mod。目标是把“更新适配”变成可重复的检查清单，而不是靠记忆。

> 当前基线：Fallout Shelter **2.8.0** / Unity `6000.0.58f2` / AppID `588430`。

## 0. 更新后的第一件事：确认构建源

游戏更新会直接用新版英文 `data.unity3d` 覆盖旧文件；旧版备份可能仍留在
`data.unity3d.en.bak`。**不要直接拿 `.en.bak` 构建**，先确认它到底是不是新版本。

- 读取 `FalloutShelter_Data/2.x.x` 或 `PlayerSettings.bundleVersion` 确认游戏版本。
- 打开 `data.unity3d`，检查语言源 `mTerms` 数量与语言槽 0 是否为英文。
- 只有当**当前 `data.unity3d` 是新版英文原版**时，才把它刷新为 `.en.bak`。
- 如果当前文件已经是中文补丁，保留现有 `.en.bak` 作为源，绝不能从“已汉化文件”再次构建，
  否则会叠加翻译。

`src/project_paths.py` 的 `prepare_build_source()` 已实现这套判断；更新版本时先检查它
的 `EXPECTED_TERMS` / `LEGACY_TERMS` 是否需要跟着改。

## 1. 不要写死 path_id

Unity 每次更新都可能重排对象。2.8.0 的实测变化：

| 对象 | 2.7.0 | 2.8.0 | 识别方式 |
|---|---|---|---|
| I2 LanguageSource | 20953 | **20967** | 顶层字段 `mTerms` |
| FontManager | 20963 / 20964 | **20977 / 20978** | 顶层字段 `m_fontsLists` |
| Font | — | **68, 1777–1782**（共 7 个） | 类型 `Font` |

2.8.0 中旧的 20953 已经变成 Sprite，写死旧 ID 会改错对象。统一使用
`src/unity_loc.py` 的动态定位：遍历 `resources.assets` 的 MonoBehaviour，
生成 typetree node，按顶层字段识别。

## 2. Typetree 读写

- 用 `generate_monobehaviour_node()` 生成节点后，必须修复：
  - `m_Enabled`（`UInt8`）后补齐 4 字节对齐（`m_MetaFlag = 0x4000`）；
  - 生成器把 `List<T>` / `string[]` 标成元素类型；非 `char` 的数组节点改回 `vector`。
- 读回后校验 `reader.Position - byte_start == byte_size`，确认 typetree 覆盖整个对象，
  没有未知尾部数据被丢弃。
- 只改 `Languages[0]`；保留 `Term`、`mLanguages`、`mTerms` 数量、`Flags`、
  `Languages_Touch` 等结构不变。
- 如果新版本给 `TermData` 增加了字段，`write_typetree` 必须能覆盖它；不要用
  “按字符串长度硬改二进制”的方式绕过。

## 3. 字体

- 替换**所有** serialized file 里的全部 `Font` 对象，不只 `resources.assets`。
  2.8.0 的第 7 个字体在 `sharedassets264.assets`（path_id 68）。
- 同步设置 `m_FontNames`、`m_Ascent`、`m_Descent`、`m_LineSpacing`，保留
  `m_DefaultMaterial` 等 PPtr 不变。
- 清空两个 `FontManager` 中每一项的 `m_customFonts`，否则仅含 ASCII 的位图字体会
  覆盖动态字体，中文显示为空。
- 回读确认每个 `m_FontData` 以 `00 01 00 00` 开头、大小合理；但**最终以游戏实际启动为准**。
- 字体子集要覆盖 GB2312 常用字、拉丁、数字、标点、基础西里尔，以及全部译文实际用字。
  SimHei 缺失的符号（如 `♪ • ™`）应在译文侧替换或删除，不要硬塞不存在的字形。

## 4. 翻译与文本校验

- 翻译缓存以**英文源串**为 key；更新时复用旧缓存，只补新增词条。
- 教程里的 `{BUILD}`、`{HAMMER ICON}` 是高亮标记，必须翻译括号内文字；
  真正的格式占位符 `{0}`、`{1}`、按键 `[A]`、`[RT]` 保持不变。
- 发布前做机器校验：
  - 数字占位符（`{0}`、`{1}`、`{0:N0}` 等）多重集合一致；
  - `{}` / `[]` / `<>` 成对，换行数一致；
  - 不含控制字符、非 BMP 字符、孤立代理项、零宽字符；
  - 不引入源文没有的富文本标签。
- `config/overrides.json` 优先级最高；高频 UI、术语、明显误译优先人工覆盖。
- 不要修改 `Term` key 或其他语言列。

## 5. Bundle 写出

- 使用 `src/bundle_writer.py` 流式写出，避免 UnityPy 默认 `save()` 的内存峰值。
- 保留原 bundle 的 `dataflags`、`block_info_flags`、`uses_block_alignment` 与文件顺序。
- UnityPy 能重新加载只是必要条件，**不代表 Unity 一定能加载**；必须做真实启动测试。

## 6. 测试：最容易误判的环节

这是本项目踩过最大的坑：**在游戏仍在启动/加载时替换 `data.unity3d`，会让游戏崩溃，
看起来像“汉化包坏了”**。

- 启动/安装/停用/恢复前，确认所有 `FalloutShelter.exe` 进程已退出。
- 测试脚本不要只看 `subprocess.Popen` 的父进程：游戏可能由 Steam 拉起，父进程先退出。
  应轮询实际的 `FalloutShelter.exe` 进程。
- 以 `DebugLog` 出现 `PersistenceManager.OnLoadComplete` 作为“启动成功”的信号。
- 首次启动或刚安装后，进入主菜单可能需要 **30–60 秒**；加载期间不要恢复原版。
- 恢复原版前先杀掉所有游戏进程，恢复后核对 `data.unity3d` 的 SHA256 是否为原版。
- 至少测试三种包：纯文本、纯字体、完整包；再做一次内置 exe 自检和真实启动。
- 管理器必须保留进程检测：安装 / 切换 / 停用 / 恢复备份前检查
  `FalloutShelter.exe`，运行中直接拒绝。

## 7. 版本、构建与发布

更新版本时同步修改：

- `src/project_paths.py`：`MOD_VERSION`、`APP_VERSION`、`EXPECTED_TERMS`、`GAME_VERSION`
- `mod_manager/mm_core.py`：`APP_VERSION`
- `build_all.py`：`MOD_VERSION`
- `build_mod_manager.ps1`：期望版本号与版本资源
- `config/version.txt`、`pyproject.toml`、`uv.lock`
- `tools/finalize_manifest.py` 的默认版本
- README / docs / changelog / 截图中的版本号

发布前固定流程：

```powershell
python build_all.py
python .plan/verify_integration.py --selftest
# 再用实际游戏启动一次，确认 DebugLog 出现 OnLoadComplete
```

`dist/manifest.json`、`dist/payload.zip`、`dist/FalloutShelter_Mod_Manager.exe`
三者的版本与 `data.unity3d` 的 SHA256 必须一致；Release 说明里给出校验值。

## 8. 一页检查清单

- [ ] 确认游戏版本与 `data.unity3d` 是新版英文原版
- [ ] 刷新 `.en.bak`，确认 `mTerms` 数量正确，不是旧版
- [ ] 动态定位语言源 / FontManager / Font，未写死 path_id
- [ ] typetree 读回覆盖整个对象；`mTerms` 数量与语言槽正确
- [ ] 全部 Font 替换、FontManager `m_customFonts` 清空
- [ ] 新增词条已翻译；占位符 / 括号 / 换行校验通过
- [ ] 流式写出 bundle；manifest / payload / exe 版本一致
- [ ] 纯文本、纯字体、完整包分别启动测试到 `OnLoadComplete`
- [ ] 游戏运行中保护生效：安装 / 停用 / 恢复被拒绝
- [ ] 恢复原版后 SHA256 正确；工作区无残留游戏进程
- [ ] 更新文档、截图、changelog；打 tag 并发布
