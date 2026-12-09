#!/usr/bin/env python3
"""Shared helpers for locating Fallout Shelter localization objects in UnityPy.

The 2.8.0 update moved the I2 LanguageSource MonoBehaviour from path_id 20953 to
20967 (20953 became a Sprite), and the FontManager objects from 20963/20964 to
20977/20978.  Instead of hard-coding ids we walk ``resources.assets`` and match
on the top-level typetree fields, so future updates keep working.
"""
from __future__ import annotations

import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
from UnityPy.helpers.TypeTreeHelper import TypeTreeConfig, read_value, write_typetree
from UnityPy.streams import EndianBinaryWriter

UNITY_VERSION = "6000.0.58f2"
ASSET_NAME = "resources.assets"

LANG_FIELD = "mTerms"
FONT_MANAGER_FIELD = "m_fontsLists"


class LocateError(RuntimeError):
    pass


def make_generator(game_dir):
    gen = TypeTreeGenerator(UNITY_VERSION)
    gen.load_local_game(str(game_dir))
    return gen


def load_env(path, game_dir):
    """Load a bundle and attach a typetree generator built from the game install."""
    env = UnityPy.load(str(path))
    env.typetree_generator = make_generator(game_dir)
    return env


def asset_file(env, name=ASSET_NAME):
    try:
        return env.file.files[name]
    except KeyError as exc:  # pragma: no cover - defensive
        raise LocateError(f"{name} not found in bundle (files: {sorted(env.file.files)[:8]}...)") from exc


def fix_node(node):
    """Repair the generated typetree so it matches the serialized layout.

    * Unity aligns after ``m_Enabled``; the generated tree omits that flag.
    * The generator labels ``List<T>`` / ``string[]`` nodes by element type;
      they must be ``vector``.
    """
    if node.m_Type == "UInt8" and node.m_Name == "m_Enabled":
        node.m_MetaFlag = 0x4000
    arr = [c for c in node.m_Children if c.m_Type == "Array" and c.m_Name == "Array"]
    if arr and arr[0].m_Children[1].m_Type != "char":
        node.m_Type = "vector"
    for child in node.m_Children:
        fix_node(child)


def read_monobehaviour(obj, asset):
    """Decode a MonoBehaviour into a plain dict, returning (data, node)."""
    node = obj.generate_monobehaviour_node()
    fix_node(node)
    obj.reset()
    data = read_value(node, obj.reader, TypeTreeConfig(True, asset, False))
    return data, node


def write_monobehaviour(obj, data, node, asset):
    writer = EndianBinaryWriter(endian="<")
    write_typetree(data, node, writer, asset)
    obj.set_raw_data(writer.bytes)


def find_monobehaviours(asset, field):
    """Return objects whose top-level typetree contains ``field``."""
    found = []
    for obj in asset.objects.values():
        if obj.type.name != "MonoBehaviour":
            continue
        try:
            node = obj.generate_monobehaviour_node()
        except Exception:
            continue
        if any(child.m_Name == field for child in node.m_Children):
            found.append(obj)
    return found


def find_language_source(asset):
    found = find_monobehaviours(asset, LANG_FIELD)
    if not found:
        raise LocateError(f"no MonoBehaviour with a top-level {LANG_FIELD!r} field in {ASSET_NAME}")
    if len(found) > 1:
        raise LocateError(f"multiple language sources found: {[o.path_id for o in found]}")
    return found[0]


def find_font_managers(asset):
    found = find_monobehaviours(asset, FONT_MANAGER_FIELD)
    if not found:
        raise LocateError(f"no MonoBehaviour with a top-level {FONT_MANAGER_FIELD!r} field in {ASSET_NAME}")
    return found


def find_fonts(env):
    return [obj for obj in env.objects if obj.type.name == "Font"]


def load_language(env):
    """Return (asset_file, obj, node, data) for the localization source."""
    asset = asset_file(env)
    obj = find_language_source(asset)
    data, node = read_monobehaviour(obj, asset)
    return asset, obj, node, data


def is_english_280(env, min_terms=16000):
    """True when the bundle still holds the untranslated 2.8.0 English source."""
    asset = asset_file(env)
    try:
        obj = find_language_source(asset)
        data, _ = read_monobehaviour(obj, asset)
    except LocateError:
        return False, 0
    terms = len(data.get("mTerms") or [])
    langs = data.get("mLanguages") or []
    name = (langs[0].get("Name") if langs else "") or ""
    # A translated build keeps Name == "English" too, so terms count is the real
    # signal: the English 2.8.0 source has ~17.2k terms, older/translated data has
    # either 14,073 (2.7.0) or non-English slot-0 text.
    english = True
    for term in (data.get("mTerms") or [])[:50]:
        vals = term.get("Languages") or [""]
        if any("\u4e00" <= ch <= "\u9fff" for ch in (vals[0] or "")):
            english = False
            break
    return (english and name == "English" and terms >= min_terms), terms
