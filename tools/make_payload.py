"""把 dist/gamefiles + dist/manifest.json 打包成单文件 payload（zip）。

Fallout Shelter 2.8.0 的 payload 只有一个资源文件：

    manifest.json
    data.unity3d

用法（仓库根目录）：
  真实数据：python tools/make_payload.py \
                --gamefiles dist/gamefiles \
                --manifest dist/manifest.json \
                --out dist/payload.zip
  测试数据：python tools/make_payload.py --test --out .build/manager_test/payload.zip

脚本会校验 manifest 中 data.unity3d 的 size / SHA256，写完后回读校验，
避免产出坏 payload。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

PAYLOAD_FILES = (
    "data.unity3d",
)
APP_ID = "588430"
GAME_VERSION = "2.8.0"
FIXED_DATE = (2026, 1, 1, 0, 0, 0)
TEST_SIZE = 2 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk_size)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def _write_member(zf: zipfile.ZipFile, name: str, data: bytes | None = None,
                  source: Path | None = None) -> None:
    info = zipfile.ZipInfo(name, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    with zf.open(info, "w") as dst:
        if data is not None:
            dst.write(data)
        elif source is not None:
            with open(source, "rb") as src:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        else:  # pragma: no cover - 调用方保证二者之一
            raise ValueError("data 与 source 不能同时为空")


def _manifest_bytes(manifest: dict) -> bytes:
    return (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def build_test_payload(out_path: Path, version: str = "0.0.0-test") -> dict:
    """生成 2 MB 的假 data.unity3d，用于管理器 / 安装核心自检。"""
    blob = bytearray()
    seed = hashlib.sha256(b"fallout.shelter.test.data.unity3d").digest()
    counter = 0
    while len(blob) < TEST_SIZE:
        blob.extend(hashlib.sha256(seed + counter.to_bytes(4, "little")).digest())
        counter += 1
    data = bytes(blob[:TEST_SIZE])

    name = PAYLOAD_FILES[0]
    manifest = {
        "name": "Fallout Shelter 简体中文汉化（测试数据）",
        "version": version,
        "game_appid": APP_ID,
        "game_version": GAME_VERSION,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "description": "Fallout Shelter 2.8.0 简体中文汉化测试资源包",
        "files": [
            {"path": name, "size": len(data), "sha256": sha256_bytes(data)},
        ],
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".building")
    with zipfile.ZipFile(tmp, "w") as zf:
        _write_member(zf, "manifest.json", data=_manifest_bytes(manifest))
        _write_member(zf, name, data=data)
    os.replace(tmp, out_path)
    _verify_payload(out_path, manifest)
    return manifest


def build_real_payload(gamefiles: Path, manifest_path: Path, out_path: Path) -> dict:
    if not manifest_path.is_file():
        raise SystemExit(f"[错误] 找不到 {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise SystemExit(f"[错误] manifest.json 解析失败：{exc}")

    if not isinstance(manifest, dict):
        raise SystemExit("[错误] manifest.json 应为 JSON 对象")
    version = str(manifest.get("version") or "").strip()
    if not version:
        raise SystemExit("[错误] manifest.json 缺少 version")
    app_id = str(manifest.get("game_appid") or "").strip()
    if app_id and app_id != APP_ID:
        raise SystemExit(f"[错误] manifest game_appid={app_id}，期望 {APP_ID}")

    raw_files = manifest.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise SystemExit("[错误] manifest.json 中 files 为空，请先运行构建脚本")

    if not gamefiles.is_dir():
        raise SystemExit(f"[错误] 资源目录不存在：{gamefiles}")

    entries: list[tuple[str, Path, str]] = []
    for item in raw_files:
        if not isinstance(item, dict):
            raise SystemExit(f"[错误] manifest 文件条目无效：{item!r}")
        name = str(item.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name:
            raise SystemExit(f"[错误] manifest 文件条目缺少 path：{item!r}")
        if name not in PAYLOAD_FILES:
            print(f"[跳过] manifest 中的未知文件：{name}")
            continue
        source = gamefiles / name
        if not source.is_file():
            raise SystemExit(f"[错误] {gamefiles} 中缺少 {name}，请先重新构建资源")
        expected = str(item.get("sha256") or "").strip().lower()
        if len(expected) != 64:
            raise SystemExit(f"[错误] manifest 中 {name} 的 sha256 无效")
        try:
            expected_size = int(item.get("size") or 0)
        except (TypeError, ValueError) as exc:
            raise SystemExit(f"[错误] manifest 中 {name} 的 size 无效") from exc
        actual_size = source.stat().st_size
        if expected_size and expected_size != actual_size:
            raise SystemExit(
                f"[错误] {name} 大小与 manifest 不一致：\n"
                f"        manifest: {expected_size}\n"
                f"        实际文件: {actual_size}\n"
                "        请重新运行 tools/finalize_manifest.py"
            )
        actual = sha256_file(source)
        if actual != expected:
            raise SystemExit(
                f"[错误] {name} SHA256 与 manifest 不一致：\n"
                f"        manifest: {expected}\n"
                f"        实际文件: {actual}\n"
                "        请重新运行 tools/finalize_manifest.py"
            )
        entries.append((name, source, expected))

    if not entries:
        raise SystemExit("[错误] manifest 中没有可打包的文件")

    order = {name: i for i, name in enumerate(PAYLOAD_FILES)}
    entries.sort(key=lambda item: order[item[0]])

    # payload 内只保留受支持的文件条目（路径归一化为根目录文件名），
    # 避免把额外文件一起分发。
    payload_manifest = dict(manifest)
    payload_manifest["files"] = [
        {"path": name, "size": source.stat().st_size, "sha256": digest}
        for name, source, digest in entries
    ]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".building")
    try:
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as zf:
            _write_member(zf, "manifest.json", data=_manifest_bytes(payload_manifest))
            for name, source, _digest in entries:
                print(f"[打包] {name}  {human_size(source.stat().st_size)}")
                _write_member(zf, name, source=source)
        os.replace(tmp, out_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)

    _verify_payload(out_path, payload_manifest)
    return payload_manifest


def _verify_payload(path: Path, manifest: dict) -> None:
    """回读 payload，校验根目录结构、manifest 与文件大小 / SHA256。"""
    expected = {str(item.get("path")): str(item.get("sha256") or "").lower()
                for item in manifest.get("files") or [] if isinstance(item, dict)}
    with zipfile.ZipFile(path) as zf:
        names = {info.filename for info in zf.infolist() if not info.filename.endswith("/")}
        extra = names - {"manifest.json"} - set(expected)
        if extra:
            raise SystemExit(f"[错误] payload 根目录存在多余文件：{', '.join(sorted(extra))}")
        if "manifest.json" not in names:
            raise SystemExit("[错误] payload 写入后缺少 manifest.json")
        try:
            packed = json.loads(zf.read("manifest.json").decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SystemExit(f"[错误] payload 内 manifest.json 无法解析：{exc}")
        if packed != manifest:
            raise SystemExit("[错误] payload 内 manifest.json 与预期不一致")
        for name, digest in expected.items():
            if name not in names:
                raise SystemExit(f"[错误] payload 写入后缺少 {name}")
            actual = hashlib.sha256()
            size = 0
            with zf.open(name) as f:
                while True:
                    block = f.read(1024 * 1024)
                    if not block:
                        break
                    size += len(block)
                    actual.update(block)
            if actual.hexdigest() != digest:
                raise SystemExit(f"[错误] payload 回读校验失败：{name}")
            try:
                declared = int(next(item.get("size") or 0
                                    for item in manifest.get("files") or []
                                    if isinstance(item, dict)
                                    and str(item.get("path")) == name))
            except (TypeError, ValueError):
                declared = 0
            if declared and declared != size:
                raise SystemExit(f"[错误] payload 中 {name} 大小与 manifest 不符")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="构建 Fallout Shelter CHS payload.zip")
    parser.add_argument("--test", action="store_true", help="生成小型测试 payload（2 MB 假 data.unity3d）")
    parser.add_argument("--gamefiles", default="dist/gamefiles")
    parser.add_argument("--manifest", default="dist/manifest.json")
    parser.add_argument("--out", default="dist/payload.zip")
    args = parser.parse_args(argv)

    out_path = Path(args.out).expanduser()
    if args.test:
        manifest = build_test_payload(out_path)
        print(f"[测试 payload] 版本 {manifest['version']}，文件 {len(manifest['files'])} 个")
    else:
        manifest = build_real_payload(
            Path(args.gamefiles).expanduser(),
            Path(args.manifest).expanduser(),
            out_path,
        )
        print(f"[真实 payload] {manifest.get('name', '')} v{manifest.get('version')}")

    size = out_path.stat().st_size
    print(f"[完成] {out_path}  {human_size(size)}  SHA256 {sha256_file(out_path)}")
    print("[信息] 共 1 个文件：data.unity3d")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
