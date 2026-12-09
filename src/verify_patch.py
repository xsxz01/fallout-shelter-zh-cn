#!/usr/bin/env python3
"""Read back a generated bundle and verify localization, fonts and manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

import project_paths as P
import unity_loc

CJK = re.compile(r"[\u4e00-\u9fff]")
TOKEN = re.compile(r"\[\[|\]\]|[\[【]{1,2}[A-Z]+\d+[\]】]{1,2}")


def sha256_file(path, chunk_size=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default=str(P.DIST_DATA))
    ap.add_argument("--manifest", default=str(P.MANIFEST))
    args = ap.parse_args(argv)

    path = P.Path(args.path)
    problems = []
    if not path.exists():
        raise SystemExit(f"bundle not found: {path}")

    print(f"bundle      : {path}")
    print(f"size        : {path.stat().st_size}")
    digest = sha256_file(path)
    print(f"sha256      : {digest}")

    env = unity_loc.load_env(path, P.GAME_DIR)
    asset, obj, node, data = unity_loc.load_language(env)
    terms = data["mTerms"]
    langs = data["mLanguages"]
    print(f"path_id     : {obj.path_id}")
    print(f"terms       : {len(terms)}")
    print(f"language[0] : {langs[0]}")

    if len(terms) != P.EXPECTED_TERMS:
        problems.append(f"term count {len(terms)} != {P.EXPECTED_TERMS}")
    if langs[0].get("Name") != "English":
        problems.append(f"mLanguages[0].Name = {langs[0].get('Name')!r}")
    if langs[0].get("Code") != "En-Us":
        problems.append(f"mLanguages[0].Code = {langs[0].get('Code')!r}")

    zh = sum(1 for t in terms if CJK.search(t["Languages"][0] or ""))
    latin = sum(1 for t in terms
                if not CJK.search(t["Languages"][0] or "")
                and re.search(r"[A-Za-z]", t["Languages"][0] or ""))
    print(f"cjk terms   : {zh} ({zh * 100 / max(len(terms), 1):.1f}%)")
    print(f"english-only: {latin}")
    if zh < len(terms) * 0.85:
        problems.append(f"only {zh} of {len(terms)} terms are Chinese")

    leftovers = [t for t in terms if TOKEN.search(t["Languages"][0] or "")]
    print(f"leftover tokens: {len(leftovers)}")
    if leftovers:
        problems.append(f"{len(leftovers)} leftover translation tokens")
        for t in leftovers[:5]:
            print("  TOK", t["Term"], repr(t["Languages"][0][:80]))

    # Overrides must be applied verbatim.
    overrides = json.load(open(P.OVERRIDES, encoding="utf-8"))
    by_key = {t["Term"]: t for t in terms}
    bad_ov = 0
    missing_terms = []
    for key, value in overrides.items():
        term = by_key.get(key)
        if term is None:
            missing_terms.append(key)
            continue
        if term["Languages"][0] != value:
            bad_ov += 1
            if bad_ov <= 5:
                print("  OV", key, repr(term["Languages"][0][:60]), "!=", repr(value[:60]))
    print(f"overrides   : {len(overrides)} (mismatch {bad_ov}, missing term {len(missing_terms)})")
    if bad_ov:
        problems.append(f"{bad_ov} override mismatches")
    if missing_terms:
        print("  missing override keys:", missing_terms[:10])

    # Fonts
    fonts = []
    for fobj in unity_loc.find_fonts(env):
        f = fobj.read()
        fonts.append((fobj.path_id, f.m_Name, len(f.m_FontData), bytes(f.m_FontData[:4])))
    print(f"fonts       : {[(p, n, size) for p, n, size, _ in fonts]}")
    for pid, name, size, sig in fonts:
        if sig != b"\x00\x01\x00\x00":
            problems.append(f"font {name} ({pid}) is not TrueType")
        if size < 1_000_000:
            problems.append(f"font {name} ({pid}) too small: {size}")

    # FontManager custom fonts cleared?
    for fm in unity_loc.find_font_managers(asset):
        fdata, _ = unity_loc.read_monobehaviour(fm, asset)
        left = sum(len(fl.get("m_customFonts") or []) for fl in fdata.get("m_fontsLists") or [])
        print(f"fontmanager : {fm.path_id} custom_fonts={left}")
        if left:
            problems.append(f"FontManager {fm.path_id} still has {left} custom fonts")

    # Manifest agreement
    if P.Path(args.manifest).exists():
        manifest = json.load(open(args.manifest, encoding="utf-8"))
        entry = next((f for f in manifest.get("files", []) if f["path"] == "data.unity3d"), None)
        print("manifest    :", json.dumps(manifest, ensure_ascii=False, indent=1)[:600])
        if not entry:
            problems.append("manifest has no data.unity3d entry")
        else:
            if entry["sha256"] != digest:
                problems.append("manifest sha256 mismatch")
            if entry["size"] != path.stat().st_size:
                problems.append("manifest size mismatch")
            if manifest.get("game_version") != P.GAME_VERSION:
                problems.append(f"manifest game_version {manifest.get('game_version')!r}")
            if manifest.get("version") != P.MOD_VERSION:
                problems.append(f"manifest version {manifest.get('version')!r}")

    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  -", p)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
