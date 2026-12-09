#!/usr/bin/env python3
"""刷新 dist/manifest.json（重新计算 gamefiles 的大小与 SHA256）。

用法（仓库根目录）：
  python tools/finalize_manifest.py
  python tools/finalize_manifest.py --dir dist/gamefiles --manifest dist/manifest.json --version 2.0.1

仅使用标准库；可在字体 / 资源后处理之后反复运行。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

DEFAULT_APPID = "588430"
DEFAULT_NAME = "Fallout Shelter 简体中文汉化"
DEFAULT_GAME_VERSION = "2.8.0"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="刷新 Fallout Shelter 汉化 manifest.json")
    ap.add_argument("--dir", default="dist/gamefiles", help="资源文件目录")
    ap.add_argument("--manifest", default="dist/manifest.json", help="manifest 输出路径")
    ap.add_argument("--version", default=None, help="默认沿用旧 manifest 的 version")
    ap.add_argument("--appid", default=DEFAULT_APPID)
    ap.add_argument("--game-version", default=DEFAULT_GAME_VERSION)
    args = ap.parse_args()

    root = Path(args.dir)
    manifest_path = Path(args.manifest)
    if not root.is_dir():
        raise SystemExit(f"[错误] 资源目录不存在：{root}")

    files = []
    for path in sorted(root.iterdir()):
        if not path.is_file():
            continue
        if path.name == manifest_path.name:
            continue
        files.append({"path": path.name, "size": path.stat().st_size, "sha256": sha256(path)})

    if not files:
        raise SystemExit(f"[错误] {root} 中没有可打包的文件")

    old: dict = {}
    if manifest_path.is_file():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except Exception:
            old = {}
    if not isinstance(old, dict):
        old = {}

    manifest = {
        "name": old.get("name") or DEFAULT_NAME,
        "version": args.version or old.get("version") or "2.0.1",
        "game_appid": args.appid,
        "game_version": args.game_version,
        "built_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "description": old.get("description") or "Fallout Shelter 2.8.0 简体中文汉化资源包",
        "files": files,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    print(f"manifest updated: {manifest_path}")
    for f in files:
        print(f"  {f['path']} {f['size']} {f['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
