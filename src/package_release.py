#!/usr/bin/env python3
"""Build a versioned release package (payload zip) and optionally publish it with gh."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile

from project_paths import (DIST, DIST_DATA, LIST_CSV, MANIFEST,
                           MOD_VERSION, SRC, VERSION_FILE)


def read_version():
    try:
        with open(VERSION_FILE, encoding="utf-8") as f:
            return f.read().strip() or MOD_VERSION
    except OSError:
        return MOD_VERSION


def bump(v):
    parts = v.split(".")
    while len(parts) < 3:
        parts.append("0")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        parts[-1] = "1"
    return ".".join(parts[:3])


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=read_version())
    ap.add_argument("--notes", default="")
    ap.add_argument("--no-release", action="store_true")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--no-bump", action="store_true")
    args = ap.parse_args()
    v = args.version

    print("[0/4] 导出翻译清单 ...", flush=True)
    subprocess.run([sys.executable, str(SRC / "export_list.py")], cwd=SRC, check=True)

    if not args.skip_build:
        print("[1/4] 构建 data.unity3d + manifest ...", flush=True)
        subprocess.run([sys.executable, str(SRC / "build_patch.py")], cwd=SRC, check=True)

    for path in (DIST_DATA, MANIFEST, LIST_CSV):
        if not os.path.exists(path):
            raise SystemExit(f"缺少文件: {path}（先运行 build_patch.py）")

    manifest = json.load(open(MANIFEST, encoding="utf-8"))
    entry = next((f for f in manifest.get("files", []) if f["path"] == "data.unity3d"), {})
    digest = entry.get("sha256") or sha256(DIST_DATA)

    zip_path = os.path.join(DIST, f"FalloutShelter_2.8.0_zh-CN_v{v}.zip")
    print(f"[2/4] 打包 {zip_path}", flush=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
        z.write(MANIFEST, arcname="manifest.json")
        z.write(DIST_DATA, arcname="data.unity3d")
        z.write(LIST_CSV, arcname="翻译清单.csv")
    size = os.path.getsize(zip_path)
    print(f"      {size/1024/1024:.1f} MB  SHA256 {sha256(zip_path)}", flush=True)
    print(f"      data.unity3d SHA256 {digest}", flush=True)

    if not args.no_release:
        print("[3/4] 上传 GitHub Release ...", flush=True)
        notes = args.notes.strip() or (
            f"Fallout Shelter 2.8.0 简体中文汉化 Mod v{v}\n\n"
            f"- 当前汉化包版本：v{v}\n"
            f"- 文本条目：17,182 条\n"
            f"- 字体：SimHei 精简子集（2.8.0 全字符集）\n"
            f"- data.unity3d SHA256：{digest}\n\n"
            "安装：使用内置 Mod 管理器导入并安装 payload。"
        )
        cmd = ["gh", "release", "create", f"v{v}", zip_path,
               "--title", f"Fallout Shelter 2.8.0 简体中文汉化 v{v}",
               "--notes", notes, "--latest"]
        subprocess.run(cmd, cwd=SRC, check=True)
        print(f"[4/4] 已发布 v{v}", flush=True)
        if not args.no_bump:
            nv = bump(v)
            with open(VERSION_FILE, "w", encoding="utf-8") as f:
                f.write(nv + "\n")
            print(f"下次版本号：{nv}", flush=True)
    else:
        print("[3/4] 跳过 GitHub 发布（--no-release）", flush=True)
        print("[4/4] 完成", flush=True)


if __name__ == "__main__":
    main()
