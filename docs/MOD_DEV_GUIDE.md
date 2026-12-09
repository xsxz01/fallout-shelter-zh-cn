# Fallout Shelter Mod 开发指引

本指引面向想为 Steam 版《辐射：避难所》（AppID `588430`）制作资源型 Mod 的开发者，
说明 Mod 包格式、构建方式、安装行为与排错方法。文中的命令均在仓库根目录执行。

> 适用版本：Fallout Shelter 2.8.0 + Mod 管理器 2.0.1。
> 管理器源码与更简短的包格式说明见 [`mod_manager/README.md`](../mod_manager/README.md)。
> 游戏版本更新时的重新提取、构建与测试流程见 [`UPDATE_GUIDE.md`](UPDATE_GUIDE.md)。

## 1. Mod 的基本形态

Fallout Shelter 的 Mod 是**资源型 Mod**：用修改后的 `data.unity3d` 替换
`FalloutShelter_Data\data.unity3d`，不注入 DLL、不修改 `FalloutShelter.exe`，
也不加载外部程序。

- 安装目标是游戏根目录下的 `FalloutShelter_Data\data.unity3d`。
- 管理器负责备份原文件、逐文件校验、失败回滚和停用恢复。
- 管理器同一时间只启用一个 Mod，因为不同 Mod 都会覆盖同一个 `data.unity3d`。
- 游戏更新或 Steam“验证文件完整性”会还原资源文件，需要重新安装 Mod。

一个典型的游戏目录：

```text
<SteamLibrary>\steamapps\common\Fallout Shelter\
├─ FalloutShelter.exe
└─ FalloutShelter_Data\
   ├─ data.unity3d
   ├─ data.unity3d.en.bak        # 2.8.0 英文原版缓存（构建用，管理器不使用）
   ├─ .chs_install.json          # 安装后生成
   └─ .chs_backup\               # 安装后生成
```

## 2. 前置条件

- Windows 10/11，Steam 正版 Fallout Shelter 2.8.0。
- 游戏至少启动过一次，确保 `FalloutShelter_Data\data.unity3d` 存在。
- 构建资源需要 Python 3.10+ 与 `UnityPy==1.25.3`：

  ```powershell
  python -m pip install -r requirements.txt
  ```

- 安装或测试前请先退出游戏，避免文件被占用。

## 3. Mod 包格式

Mod 包是一个 `.zip` 文件。zip 根目录必须有 `manifest.json`，
资源文件与它**平铺**放在一起，不能多一层目录：

```text
my-mod.zip
├─ manifest.json
└─ data.unity3d
```

> 管理器内部也兼容 `manifest.json` 位于单一子目录的包，
> 但本项目发布与文档统一使用根目录平铺格式。

汉化 payload 与本项目发布的内置 Mod 完全一致：
`installer/install_core.py` 中 `PAYLOAD_FILES = ("data.unity3d",)`，
安装核心只识别这一个资源文件。

### 3.1 `manifest.json` 示例

```json
{
  "name": "Fallout Shelter 简体中文汉化",
  "version": "2.0.1",
  "game_appid": "588430",
  "game_version": "2.8.0",
  "built_at": "2026-12-09T12:00:00+08:00",
  "description": "Fallout Shelter 2.8.0 简体中文汉化资源包",
  "files": [
    {
      "path": "data.unity3d",
      "size": 356515840,
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    }
  ]
}
```

> 示例中的 `size` 与 `sha256` 仅用于展示格式，请以实际文件为准；
> `tools/finalize_manifest.py` 与 `tools/make_payload.py` 会重新计算。

### 3.2 字段说明

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | 建议 | Mod 显示名；缺省时使用 zip 文件名 |
| `version` | 是 | 版本号，不能为空，会显示在管理器和安装记录中 |
| `game_appid` | 建议 | 填写 `"588430"`；填写其他 AppID 会被拒绝导入 |
| `game_version` | 否 | 目标游戏版本，建议填 `"2.8.0"` |
| `built_at` | 否 | ISO 8601 时间，仅用于展示 |
| `description` | 否 | 备注说明 |
| `files` | 是 | 非空数组，列出要安装的文件 |
| `files[].path` | 是 | `FalloutShelter_Data` 根目录下的单个文件名 |
| `files[].size` | 建议 | 文件字节数；提供时会与 zip 内实际大小比对 |
| `files[].sha256` | 是 | 文件内容的 SHA256，64 位十六进制字符串 |

### 3.3 文件与安全限制

管理器与安装核心对 Mod 包做严格限制：

- `path` 只能是 `FalloutShelter_Data` 根目录下的**单个文件名**：
  - 禁止子目录、盘符、`..`、绝对路径；
  - 禁止以点开头的文件名；
  - 禁止 Windows 保留名（`CON`、`NUL`、`COM1` 等）与非法字符。
- 只接受 `data.unity3d`；其他文件名不会安装。
- 不接受可执行文件（`.exe`、`.dll`、`.bat`、`.ps1` 等），
  也不会安装 `manifest.json` 之外的额外文件。
- 管理器对 zip 文件数、`manifest.json` 大小与解压后总大小设有上限：
  最多 128 个文件、`manifest.json` ≤ 2 MB、解压后总计 ≤ 8 GB。
- 解包后逐文件计算 SHA256；与 manifest 不符会中止安装，不会写入游戏目录。
- 一次只启用一个 Mod；安装新 Mod 前需要先停用当前 Mod。

## 4. 构建资源 Mod

### 4.1 完整构建

```powershell
python build_all.py
```

`build_all.py` 依次执行：

```text
src/make_font.py                 生成 SimHei 精简字体
src/build_patch.py               生成 dist/gamefiles/data.unity3d
tools/finalize_manifest.py       刷新 dist/manifest.json 的 size / sha256
tools/make_payload.py            打包 dist/payload.zip
build_mod_manager.ps1            生成 FalloutShelter_Mod_Manager.exe
```

默认输出：

```text
dist/gamefiles/data.unity3d
dist/manifest.json
dist/payload.zip
dist/FalloutShelter_Mod_Manager.exe
```

### 4.2 只运行 bundle 构建

```powershell
python src/make_font.py
python src/build_patch.py
```

`src/build_patch.py` 默认读取游戏目录当前的 `data.unity3d`（2.8.0 英文原版），
并通过 `project_paths.prepare_build_source()` 把这份原版缓存为
`data.unity3d.en.bak`；如果 `en.bak` 仍是 2.7.0 旧备份（14,073 条），
构建会拒绝使用。随后脚本动态定位语言源与 FontManager，写回文本并替换 7 个字体。
输出为 `dist/gamefiles/data.unity3d`。

### 4.3 刷新 manifest

如果在构建后又修改了资源文件，需要重新计算大小和 SHA256：

```powershell
python tools/finalize_manifest.py `
  --dir "dist/gamefiles" `
  --manifest "dist/manifest.json" `
  --version "2.0.1"
```

### 4.4 打包 payload / Mod zip

```powershell
python tools/make_payload.py `
  --gamefiles "dist/gamefiles" `
  --manifest "dist/manifest.json" `
  --out "dist/payload.zip"
```

脚本会逐个校验 manifest 中的 SHA256，并保证 zip 根目录只有
`manifest.json` 与 `data.unity3d`。

也可以用一个不依赖第三方库的 Python 片段自己打包（会重新计算哈希）：

```python
import hashlib
import json
import zipfile
from pathlib import Path

src = Path("dist/gamefiles")
out = Path("dist/my-mod.zip")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


path = src / "data.unity3d"
files = [{
    "path": "data.unity3d",
    "size": path.stat().st_size,
    "sha256": sha256(path),
}]

manifest = {
    "name": "我的 Fallout Shelter Mod",
    "version": "1.0.0",
    "game_appid": "588430",
    "game_version": "2.8.0",
    "built_at": "2026-12-09T12:00:00+08:00",
    "description": "示例 Mod",
    "files": files,
}

with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    archive.write(path, "data.unity3d")

print(out, len(files), "files")
```

PowerShell 查看文件哈希：

```powershell
Get-FileHash .\dist\gamefiles\data.unity3d -Algorithm SHA256
```

如果坚持用 `Compress-Archive`，请先把 `manifest.json` 与 `data.unity3d`
复制到同一个临时目录，再对该目录内容打包，确保 zip 根目录就是 `manifest.json`。

## 5. 导入、测试与恢复

1. 运行 `FalloutShelter_Mod_Manager.exe`，在 **设置** 中确认或选择游戏目录。
2. 进入 **管理 Mod**，点击 **导入 Mod 包**，选择刚生成的 `.zip`。
3. 选中该 Mod，先点 **校验** 确认包内文件 SHA256 正常，再点 **安装**。
4. 通过 Steam 启动游戏，界面即为中文（Fallout Shelter 没有语言切换菜单）。
5. 需要还原时，在 **管理 Mod** 点 **停用**，或到 **备份与恢复** 恢复任一快照。

管理器相关路径：

| 内容 | 位置 |
|---|---|
| 配置 | `%LOCALAPPDATA%\FalloutShelterModManager\config.json` |
| 日志 | `%LOCALAPPDATA%\FalloutShelterModManager\logs\manager.log` |
| 导入的 Mod 包 | `%LOCALAPPDATA%\FalloutShelterModManager\mods\*.zip` |
| 便携 Mod（可选） | exe 同级的 `mods\*.zip` |
| 安装记录 | `FalloutShelter_Data\.chs_install.json` |
| 备份 | `FalloutShelter_Data\.chs_backup\<YYYYmmdd-HHMMSS>\` |

推荐开发循环：修改资源 → 重新构建 → 打包 → 导入 → 校验 → 安装 →
启动验证 → 停用。每次重新打包时提升 `version`，便于在管理器和安装记录中区分。

## 6. 安装、卸载与备份行为

管理器复用 `installer/install_core.py` 的安装核心，流程如下：

1. 校验游戏目录，读取并解析 zip 中的 `manifest.json`。
2. 解包到临时目录，逐文件校验 SHA256；大小或哈希与 manifest 不符会中止。
3. 把将被覆盖的原文件备份到
   `FalloutShelter_Data\.chs_backup\<YYYYmmdd-HHMMSS>\`，
   并写入 `backup_manifest.json`。
4. 先把新文件复制为临时文件，复制后再次校验 SHA256，再原子替换目标文件。
5. 原子写入 `FalloutShelter_Data\.chs_install.json` 安装记录。
6. 任一步失败：用备份还原已替换文件、删除本次新建的文件与安装记录，
   然后把错误交给界面。

备份目录结构：

```text
FalloutShelter_Data\
├─ .chs_backup\
│  └─ 20261209-120000\
│     ├─ backup_manifest.json
│     └─ data.unity3d            # 安装前的原文件
└─ .chs_install.json
```

- `backup_manifest.json` 记录创建时间、游戏目录、备份类型，
  以及每个文件是否原本存在、备份前的 SHA256。
- `.chs_install.json` 记录 Mod 名称、版本、安装时间、备份目录，
  以及每个文件的 `sha256_before` / `sha256_after`。
- 停用按安装记录恢复原文件，并删除 Mod 新建的文件；是否保留备份由管理器设置决定。
- 从“备份与恢复”恢复旧快照前，管理器会先创建一份 `*-safety` 安全备份；
  恢复会清除当前安装记录，如仍需 Mod 请重新安装。

## 7. 常见问题

### SHA256 不匹配

- 确认打包后没有再移动、重命名或用文本编辑器修改资源文件。
- 重新运行 `tools/finalize_manifest.py` 或 `tools/make_payload.py`，
  让 manifest 与 zip 内实际文件一致。
- zip 传输损坏时重新下载或重新打包；不要手工改 manifest 里的哈希。
- 二进制文件必须按二进制方式复制，不能经过会改变换行符的工具。

### `size` 与 manifest 不符

`size` 是字节数。若手动填写，请使用 `path.stat().st_size` 或
`Get-Item <文件> | Select-Object Length` 获取；不确定时可以省略 `size`，
管理器只校验 SHA256。

### 游戏更新后 Mod 失效

Steam 更新或“验证游戏文件完整性”会把 `FalloutShelter_Data` 恢复为原版。
重新在管理器中安装即可；旧备份仍可用于对比或恢复，但不要把它当作永久存档。

### 文件被占用 / 安装失败

游戏、Steam 或杀毒软件可能锁住 `data.unity3d`。先完全退出游戏，
必要时关闭占用文件的程序后重试。管理器会自动回滚，不会留下半安装状态。

### 杀毒软件误报

`FalloutShelter_Mod_Manager.exe` 是 PyInstaller 单文件程序，可能被误报。
请从官方 Release 下载并核对 SHA256，再把文件加入杀毒软件白名单；
不要为了安装 Mod 关闭实时防护或下载来源不明的“补丁”。

### 导入时提示 AppID 不符

`game_appid` 必须是 `"588430"`。如果写成了其他游戏，管理器会拒绝导入。

### 提示“已有启用的 Mod”

同一时间只能启用一个 Mod。先停用当前 Mod（管理器会恢复原版），再安装新的；
不要在游戏运行中强行覆盖文件。

### 安装后仍是英文

确认安装的是 2.8.0 汉化 Mod，并且安装后重启游戏；检查管理器首页是否显示
“已安装”以及 `data.unity3d` 的 SHA256 是否与 manifest 一致。
若游戏刚更新过，请重新安装。

### 备份不能删除

当前启用 Mod 正在使用的备份会被保护。先停用 Mod，或在“备份与恢复”中
确认该快照不再被引用后再删除。

## 8. 安全与分发

- **不要分发未授权的游戏资源。** 只打包你拥有权利或已获得授权的内容；
  整份游戏资源、破解文件、绕过校验的程序都不应放进 Mod。
- 不要打包或要求用户运行 `.exe`、`.dll`、脚本等可执行内容；
  资源型 Mod 只需要 `data.unity3d` 与 `manifest.json`。
- 分发前核对 SHA256，附上版本号与适用游戏版本；提醒用户从官方渠道下载管理器。
- 遵守游戏 EULA、Steam 订阅协议以及所使用字体的许可证
  （本项目字体由本机 SimHei 生成，版权归中易 / 微软，仅用于个人汉化）。

## 9. 相关文档

- [`mod_manager/README.md`](../mod_manager/README.md)：管理器页面、构建与测试
- [`docs/TECH_NOTES.md`](TECH_NOTES.md)：2.8.0 资源修改与字体实现细节
- [`docs/安装说明.txt`](安装说明.txt)：面向玩家的安装 / 停用步骤
- [`README.md`](../README.md)：项目总览与构建入口
