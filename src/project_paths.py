#!/usr/bin/env python3
"""Central project paths and build-source policy for the zh-CN toolchain.

Build source policy (2.8.0+)
----------------------------
The game rewrites ``FalloutShelter_Data/data.unity3d`` on every Steam update, so
the "pristine" bundle we localize is kept next to it as ``data.unity3d.en.bak``.

* If the live ``data.unity3d`` is still the untranslated 2.8.0 English source,
  :func:`prepare_build_source` refreshes the ``.en.bak`` copy from it.
* If the live file is already a Chinese patch, the existing ``.en.bak`` is kept
  and used as the source; we never read translations out of the live file, so
  repeated builds cannot stack translations on top of each other.
* The old 2.7.0 backup is tolerated (read-only) only when it is not used for a
  2.8.0 build; :func:`prepare_build_source` refuses to build from it.
"""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CONFIG = ROOT / "config"
RESOURCES = ROOT / "resources"
FONTS = RESOURCES / "fonts"
DOCS = ROOT / "docs"
CHANGELOGS = ROOT / "changelogs"
SCRIPTS = ROOT / "scripts"
BUILD = ROOT / "build"
DIST = ROOT / "dist"

# ---- release metadata -------------------------------------------------------
MOD_NAME = "Fallout Shelter 简体中文汉化"
MOD_VERSION = "2.0.1"
APP_VERSION = "2.0.1"
GAME_VERSION = "2.8.0"
GAME_APPID = "588430"
MOD_DESCRIPTION = f"Fallout Shelter {GAME_VERSION} 简体中文汉化资源包"
UNITY_VERSION = "6000.0.58f2"

# ---- game install -----------------------------------------------------------
GAME_DIR = Path(os.environ.get(
    "FS_GAME_DIR",
    r"D:/Program Files (x86)/Steam/steamapps/common/Fallout Shelter",
))
GAME_DATA_DIR = GAME_DIR / "FalloutShelter_Data"
GAME_DATA = GAME_DATA_DIR / "data.unity3d"
GAME_BACKUP = GAME_DATA_DIR / "data.unity3d.en.bak"

# ---- repository data --------------------------------------------------------
ORIGINAL = RESOURCES / "langsource_orig.json"
CACHE = RESOURCES / "translations_cache.json"
LIST_CSV = RESOURCES / "翻译清单.csv"
FONT_CHARS = RESOURCES / "font_chars.txt"
FONT_FIXED = FONTS / "simhei_fixed.ttf"
FONT_STRIPPED = FONTS / "simhei_stripped.ttf"

OVERRIDES = CONFIG / "overrides.json"
BRACE_MAP = CONFIG / "brace_map.json"
VERSION_FILE = CONFIG / "version.txt"

# ---- build outputs ----------------------------------------------------------
PATCH_DATA = BUILD / "patch_data.unity3d"
BUILD_REPORT = BUILD / "build_report.json"
DIST_GAMEFILES = DIST / "gamefiles"
DIST_DATA = DIST_GAMEFILES / "data.unity3d"
MANIFEST = DIST / "manifest.json"
PAYLOAD = DIST / "payload.zip"

# 2.8.0 English source has 17,182 terms; 2.7.0 had 14,073.
EXPECTED_TERMS = 17182
LEGACY_TERMS = 14073


class BuildSourceError(RuntimeError):
    """Raised when no usable pristine English bundle is available."""


def _inspect_terms(path):
    """Return (is_english_280, term_count) for a bundle, or (False, 0)."""
    import unity_loc  # heavy import kept local

    try:
        env = unity_loc.load_env(path, GAME_DIR)
        return unity_loc.is_english_280(env)
    except Exception:
        return False, 0


def prepare_build_source(force_refresh=False, log=print):
    """Make sure ``GAME_BACKUP`` holds the pristine English 2.8.0 bundle.

    Returns the path to read when building.
    """
    if force_refresh and GAME_DATA.exists():
        shutil.copyfile(GAME_DATA, GAME_BACKUP)
        state, terms = _inspect_terms(GAME_BACKUP)
        log(f"[source] refreshed {GAME_BACKUP.name} from live data.unity3d "
            f"(english280={state}, terms={terms})")
        return GAME_BACKUP

    if GAME_DATA.exists():
        state, terms = _inspect_terms(GAME_DATA)
        if state:
            shutil.copyfile(GAME_DATA, GAME_BACKUP)
            log(f"[source] live data.unity3d is pristine English 2.8.0 "
                f"({terms} terms); refreshed {GAME_BACKUP.name}")
            return GAME_BACKUP
        log(f"[source] live data.unity3d is not the English 2.8.0 source "
            f"(terms={terms}); keeping existing {GAME_BACKUP.name}")

    if not GAME_BACKUP.exists():
        raise BuildSourceError(
            f"no pristine English bundle found. Restore {GAME_DATA} through Steam "
            f"(Verify integrity of game files) so it can be copied to {GAME_BACKUP}."
        )

    state, terms = _inspect_terms(GAME_BACKUP)
    if terms == LEGACY_TERMS:
        raise BuildSourceError(
            f"{GAME_BACKUP} still holds the 2.7.0 source ({terms} terms). "
            "Verify the game files through Steam to restore the 2.8.0 English "
            "data.unity3d, then re-run the build."
        )
    log(f"[source] using {GAME_BACKUP} (english280={state}, terms={terms})")
    return GAME_BACKUP
