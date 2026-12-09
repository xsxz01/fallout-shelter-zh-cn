#!/usr/bin/env python3
"""Build the Simplified Chinese bundle for Fallout Shelter 2.8.0.

Pipeline
--------
1. :func:`project_paths.prepare_build_source` guarantees ``data.unity3d.en.bak``
   holds the pristine English 2.8.0 bundle (refreshed from the live file when
   that file is still English; never read translations out of a patched file).
2. Locate the I2 LanguageSource and FontManager MonoBehaviour dynamically
   (top-level ``mTerms`` / ``m_fontsLists`` fields) instead of hard-coded ids.
3. Write translations: overrides > SHORT_MAP > translations_cache > English.
4. Replace every Font asset with ``resources/fonts/simhei_fixed.ttf`` and clear
   FontManager ``m_customFonts`` so UILabel uses the dynamic font.
5. Stream the bundle to ``build/patch_data.unity3d``, copy it to
   ``dist/gamefiles/data.unity3d`` and write ``dist/manifest.json``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from datetime import datetime

import project_paths as P
import unity_loc
from bundle_writer import save_bundle

LANG_NAME = "English"
LANG_CODE = "En-Us"

AUDIT_TERM_RE = re.compile(r"\[\[|\]\]|[\[【]{1,2}[A-Z]+\d+[\]】]{1,2}")


def load_json(path, default=None):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_short_map():
    try:
        from loc_core import SHORT_MAP
        return SHORT_MAP
    except Exception:
        return {}


def polish(zh):
    """Terminology fixes applied to machine translations."""
    return (zh.replace("传奇", "传说")
              .replace("......", "……")
              .replace("食尸鬼", "尸鬼")
              .replace("死亡爪", "死爪")
              .replace("监工", "监督者")
              .replace("刺激包", "治疗针")
              .replace("RadAways", "消辐宁")
              .replace("StimPacks", "治疗针")
              .replace("StimPack", "治疗针")
              .replace("RadAway", "消辐宁")
              .replace("盔甲", "护甲")
              .replace("Junk", "废料")
              # SimHei has no glyphs for these.
              .replace("•", "·")
              .replace("♪", "~")
              .replace("™", ""))


def sha256_file(path, chunk_size=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def translate_term(key, en, cache, overrides, short_map):
    """Return (text, source_label) for one term; ``source_label`` feeds the report."""
    if key in overrides:
        return overrides[key], "override"
    short = short_map.get(en.strip().upper())
    if short:
        return short, "short_map"
    zh = cache.get(en)
    if zh:
        return polish(zh), "cache"
    if not en.strip():
        return en, "empty"
    if not re.search(r"[A-Za-z]", en):
        return en, "non_english"
    return en, "fallback_en"


def replace_fonts(env, font_data):
    fonts = []
    for obj in unity_loc.find_fonts(env):
        fo = obj.read()
        if not getattr(fo, "m_FontData", None):
            continue
        fo.m_FontData = list(font_data)
        fo.m_FontNames = ["SimHei"]
        fo.m_Ascent = 13.75
        fo.m_Descent = -2.25
        fo.m_LineSpacing = 20.0
        obj.save_typetree(fo)
        fonts.append({"path_id": obj.path_id, "name": fo.m_Name,
                      "bytes": len(font_data)})
    return fonts


def clear_custom_fonts(asset):
    cleared = []
    for obj in unity_loc.find_font_managers(asset):
        data, node = unity_loc.read_monobehaviour(obj, asset)
        lists = data.get("m_fontsLists") or []
        for fl in lists:
            fl["m_customFonts"] = []
        unity_loc.write_monobehaviour(obj, data, node, asset)
        cleared.append({"path_id": obj.path_id, "language_slots": len(lists)})
    return cleared


def build(args):
    t0 = time.time()
    P.prepare_build_source(force_refresh=args.refresh)

    cache = load_json(P.CACHE, {})
    overrides = load_json(P.OVERRIDES, {})
    short_map = load_short_map()

    if not P.FONT_FIXED.exists():
        raise SystemExit(f"font not found: {P.FONT_FIXED}\nrun: python src/make_font.py")
    font_data = P.FONT_FIXED.read_bytes()
    if not font_data.startswith(b"\x00\x01\x00\x00"):
        raise SystemExit(f"{P.FONT_FIXED} is not a TrueType file")

    print(f"[build] source : {P.GAME_BACKUP} ({P.GAME_BACKUP.stat().st_size} bytes)")
    env = unity_loc.load_env(P.GAME_BACKUP, P.GAME_DIR)
    asset, lang_obj, node, data_local = unity_loc.load_language(env)
    terms = data_local["mTerms"]
    print(f"[build] language source path_id={lang_obj.path_id}, terms={len(terms)}")

    counts = {}
    used_overrides = set()
    missing = []
    for term in terms:
        en = term["Languages"][0]
        key = term["Term"]
        text, src = translate_term(key, en, cache, overrides, short_map)
        counts[src] = counts.get(src, 0) + 1
        if src == "override":
            used_overrides.add(key)
        elif src == "fallback_en":
            missing.append({"term": key, "en": en})
            continue
        if src not in ("fallback_en",):
            term["Languages"][0] = text
            if term.get("Flags"):
                term["Flags"][0] = 0

    # Keep the slot name/code; only the text column is Chinese.
    data_local["mLanguages"][0]["Name"] = LANG_NAME
    data_local["mLanguages"][0]["Code"] = LANG_CODE

    unity_loc.write_monobehaviour(lang_obj, data_local, node, asset)
    fonts = replace_fonts(env, font_data)
    font_managers = clear_custom_fonts(asset)
    print(f"[build] fonts replaced: {[f['path_id'] for f in fonts]}")

    save_bundle(env.file, P.PATCH_DATA)
    size = P.PATCH_DATA.stat().st_size
    digest = sha256_file(P.PATCH_DATA)

    # Publish to dist/ without touching the live game install.
    P.DIST_GAMEFILES.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(P.PATCH_DATA, P.DIST_DATA)

    built_at = datetime.now().astimezone().isoformat(timespec="seconds")
    manifest = {
        "name": P.MOD_NAME,
        "version": P.MOD_VERSION,
        "game_appid": P.GAME_APPID,
        "game_version": P.GAME_VERSION,
        "built_at": built_at,
        "description": P.MOD_DESCRIPTION,
        "files": [{
            "path": "data.unity3d",
            "size": size,
            "sha256": digest,
        }],
    }
    P.MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with open(P.MANIFEST, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write("\n")

    report = {
        "game_version": P.GAME_VERSION,
        "mod_version": P.MOD_VERSION,
        "source": str(P.GAME_BACKUP),
        "source_bytes": P.GAME_BACKUP.stat().st_size,
        "language_path_id": lang_obj.path_id,
        "font_manager_path_ids": [fm["path_id"] for fm in font_managers],
        "terms": len(terms),
        "changed": sum(counts.get(k, 0) for k in ("override", "short_map", "cache")),
        "by_source": counts,
        "missing_count": len(missing),
        "missing": missing[:200],
        "fonts": fonts,
        "custom_fonts": "cleared",
        "overrides": len(used_overrides),
        "unused_overrides": sorted(set(overrides) - used_overrides),
        "bundle_bytes": size,
        "bundle_sha256": digest,
        "dist_path": str(P.DIST_DATA),
        "manifest": str(P.MANIFEST),
        "built_at": built_at,
        "seconds": round(time.time() - t0, 1),
    }
    with open(P.BUILD_REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    print(json.dumps({k: v for k, v in report.items()
                      if k not in ("missing", "unused_overrides", "fonts")},
                     ensure_ascii=False, indent=1))
    print(f"[build] missing translations: {len(missing)}")
    for item in missing[:15]:
        print("  MISS", item["term"], repr(item["en"][:100]))
    print(f"[build] done in {report['seconds']}s -> {P.DIST_DATA}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the 2.8.0 zh-CN bundle.")
    ap.add_argument("--refresh", action="store_true",
                    help="force-refresh data.unity3d.en.bak from the live file")
    return build(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
