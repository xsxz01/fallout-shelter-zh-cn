#!/usr/bin/env python3
"""Fallout Shelter 2.8.0 简体中文汉化 Mod 一键构建。

在仓库根目录运行：

    python build_all.py

依次执行：

    1. src/make_font.py           生成 SimHei 精简字体
    2. src/build_patch.py         生成 dist/gamefiles/data.unity3d
    3. tools/finalize_manifest.py 刷新 dist/manifest.json 的大小与 SHA256
    4. tools/make_payload.py      打包 dist/payload.zip
    5. build_mod_manager.ps1      生成 FalloutShelter_Mod_Manager.exe

日常构建不需要重新机翻；需要补齐缺失词条时加 ``--translate``。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
GAMEFILES = DIST / "gamefiles"
GAMEFILE = GAMEFILES / "data.unity3d"
MANIFEST = DIST / "manifest.json"
PAYLOAD = DIST / "payload.zip"
MANAGER_PS1 = ROOT / "build_mod_manager.ps1"

MOD_VERSION = "2.0.1"
GAME_VERSION = "2.8.0"
DEFAULT_GAME = Path(
    os.environ.get(
        "FS_GAME_DIR",
        r"D:/Program Files (x86)/Steam/steamapps/common/Fallout Shelter",
    )
)


class BuildError(RuntimeError):
    """构建流程中的可预期错误，直接打印给用户。"""


def log(text: str = "") -> None:
    print(text, flush=True)


def run(step: str, cmd: list[object], env: dict[str, str] | None = None) -> None:
    """运行一个构建步骤；失败时抛出带步骤名的 BuildError。"""
    argv = [str(part) for part in cmd]
    log("")
    log(f"==> {step}")
    log("$ " + subprocess.list2cmdline(argv))
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), env=env)
    except FileNotFoundError as exc:
        raise BuildError(
            f"{step}：找不到可执行文件 {argv[0]!r}。"
            "请确认 Python / PowerShell 7（pwsh）已安装并加入 PATH。"
        ) from exc
    except OSError as exc:
        raise BuildError(f"{step}：无法启动 {argv[0]!r}：{exc}") from exc
    if proc.returncode != 0:
        raise BuildError(
            f"{step} 失败（退出码 {proc.returncode}）。"
            "请查看上方输出定位具体原因；修复后重新运行 python build_all.py。"
        )


def supports_flag(script: Path, flag: str) -> bool:
    """检查脚本源码是否声明了某个命令行参数。

    只读源码、不执行脚本：旧版 ``src/build_patch.py`` 没有 argparse，
    运行 ``--help`` 会直接开始构建，因此这里不做探测式调用。
    """
    try:
        text = script.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return flag in text


def require_file(path: Path, hint: str) -> None:
    if not path.is_file():
        raise BuildError(f"缺少 {path.relative_to(ROOT)}。{hint}")


def find_pwsh() -> str:
    exe = shutil.which("pwsh")
    if not exe:
        raise BuildError(
            "未找到 PowerShell 7（pwsh）。构建 Mod 管理器需要 pwsh，"
            "请从 https://aka.ms/powershell 安装后重新运行。"
        )
    return exe


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def summarize(paths: list[Path]) -> None:
    log("")
    log("构建完成：")
    for path in paths:
        if path.is_file():
            log(f"  {path.relative_to(ROOT)}  ({human_size(path.stat().st_size)})")
        else:
            log(f"  {path.relative_to(ROOT)}  (未生成)")


def build(args: argparse.Namespace) -> int:
    py = sys.executable
    game = Path(args.game).expanduser()
    env = dict(os.environ)
    env["FS_GAME_DIR"] = str(game)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    if not game.is_dir():
        raise BuildError(
            f"游戏目录不存在：{game}\n"
            "请用 --game 指定包含 FalloutShelter.exe 的目录，"
            "或设置环境变量 FS_GAME_DIR。"
        )

    if args.skip_payload and not args.skip_manager:
        raise BuildError(
            "--skip-payload 会跳过 dist/payload.zip，而 Mod 管理器需要把 payload 内嵌进 exe。"
            "请同时加 --skip-manager，或去掉 --skip-payload。"
        )

    pwsh = None
    if not args.skip_manager:
        require_file(
            MANAGER_PS1,
            "缺少 build_mod_manager.ps1，无法构建 Mod 管理器。",
        )
        pwsh = find_pwsh()

    log(f"项目目录：{ROOT}")
    log(f"游戏目录：{game}")
    log(f"Mod 版本：{MOD_VERSION}（目标游戏 {GAME_VERSION}）")

    if args.skip_installer:
        log("")
        log("[提示] 旧 Win32 安装器已移除，--skip-installer 现在不做任何事（仅为兼容保留）。")

    if args.translate:
        log("")
        log("[提示] --translate 会重新提取原版词条并机翻缺失项，可能耗时较长。")
        run("提取原版词条（src/extract_source.py）", [py, "src/extract_source.py"], env)
        run("机器翻译（src/translate.py）", [py, "src/translate.py"], env)
        retry = ROOT / "src" / "retry_missing.py"
        if retry.is_file():
            run("补漏翻译（src/retry_missing.py）", [py, retry], env)

    # 1. 字体必须在补丁之前生成：build_patch 会读取 resources/fonts/simhei_fixed.ttf。
    run("生成 SimHei 精简字体（src/make_font.py）", [py, "src/make_font.py"], env)

    # 2. 读取 2.8.0 原版 bundle，写回词条并替换字体，输出 dist/gamefiles/data.unity3d。
    patch_cmd: list[object] = [py, "src/build_patch.py"]
    if supports_flag(ROOT / "src" / "build_patch.py", "--game"):
        patch_cmd += ["--game", str(game)]
    run("构建汉化 bundle（src/build_patch.py）", patch_cmd, env)
    require_file(
        GAMEFILE,
        "build_patch.py 应输出 dist/gamefiles/data.unity3d；请检查构建日志。",
    )

    # 3. 刷新 manifest 中的 size / sha256。
    run(
        "刷新 manifest（tools/finalize_manifest.py）",
        [
            py,
            "tools/finalize_manifest.py",
            "--dir",
            str(GAMEFILES),
            "--manifest",
            str(MANIFEST),
            "--version",
            MOD_VERSION,
        ],
        env,
    )
    require_file(MANIFEST, "finalize_manifest.py 应生成 dist/manifest.json。")

    # 4. 打包 payload.zip（根目录只有 manifest.json 与 data.unity3d）。
    if args.skip_payload:
        log("")
        log("[跳过] 打包 payload（--skip-payload）")
    else:
        run(
            "打包 payload（tools/make_payload.py）",
            [
                py,
                "tools/make_payload.py",
                "--gamefiles",
                str(GAMEFILES),
                "--manifest",
                str(MANIFEST),
                "--out",
                str(PAYLOAD),
            ],
            env,
        )
        require_file(PAYLOAD, "make_payload.py 应生成 dist/payload.zip。")

    # 5. 构建单文件 Mod 管理器（内嵌 payload）。
    if args.skip_manager:
        log("")
        log("[跳过] 构建 Mod 管理器（--skip-manager）")
    else:
        run(
            "构建 Mod 管理器（build_mod_manager.ps1）",
            [pwsh, "-NoProfile", "-File", str(MANAGER_PS1)],
            env,
        )

    outputs = [GAMEFILE, MANIFEST]
    if not args.skip_payload:
        outputs.append(PAYLOAD)
    if not args.skip_manager:
        outputs.append(DIST / "FalloutShelter_Mod_Manager.exe")
    summarize(outputs)
    log("")
    log("下一步：运行 dist/FalloutShelter_Mod_Manager.exe，在“管理 Mod”中安装内置汉化。")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="build_all.py",
        description=(
            "构建 Fallout Shelter 2.8.0 简体中文汉化 Mod、payload 与 Mod 管理器。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python build_all.py                     # 完整构建\n"
            "  python build_all.py --skip-manager      # 只生成 bundle / manifest / payload\n"
            "  python build_all.py --translate         # 先补翻译再构建（耗时较长）\n"
            "  python build_all.py --game \"D:/Games/Fallout Shelter\"\n"
        ),
    )
    ap.add_argument(
        "--game",
        default=str(DEFAULT_GAME),
        help=f"游戏根目录（含 FalloutShelter.exe），默认 {DEFAULT_GAME}",
    )
    ap.add_argument(
        "--translate",
        action="store_true",
        help="构建前重新提取原版词条并运行 src/translate.py / src/retry_missing.py（耗时较长）",
    )
    ap.add_argument(
        "--skip-manager",
        action="store_true",
        help="跳过 build_mod_manager.ps1（不生成 FalloutShelter_Mod_Manager.exe）",
    )
    ap.add_argument(
        "--skip-payload",
        action="store_true",
        help="跳过 tools/make_payload.py（需与 --skip-manager 一起使用）",
    )
    ap.add_argument(
        "--skip-installer",
        action="store_true",
        help="已废弃：旧 Win32 安装器已移除，此开关仅为兼容保留",
    )
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return build(args)
    except BuildError as exc:
        log("")
        log(f"[构建失败] {exc}")
        return 1
    except KeyboardInterrupt:
        log("")
        log("[已取消] 用户中断构建。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
