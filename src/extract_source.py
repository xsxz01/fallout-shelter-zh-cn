#!/usr/bin/env python3
"""Extract the I2 Localization source (mTerms + mLanguages) from the game bundle.

Always reads the pristine English source (``data.unity3d.en.bak`` after
``prepare_build_source()``), writes ``resources/langsource_orig.json`` in the
same shape the editor/export tools expect: the whole LanguageSource dictionary.
"""
from __future__ import annotations

import json
import sys
import time

import project_paths as P
import unity_loc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    src = P.GAME_BACKUP
    explicit_source = False
    for i, arg in enumerate(argv):
        if arg in ("--source", "-s") and i + 1 < len(argv):
            src = P.Path(argv[i + 1])
            explicit_source = True
        elif arg == "--refresh":
            P.prepare_build_source(force_refresh=True)
            explicit_source = True

    if not explicit_source:
        src = P.prepare_build_source()
    elif not src.exists():
        raise SystemExit(f"source bundle not found: {src}")

    t0 = time.time()
    env = unity_loc.load_env(src, P.GAME_DIR)
    asset, obj, node, data = unity_loc.load_language(env)
    terms = data["mTerms"]
    langs = data["mLanguages"]
    print(f"source      : {src}")
    print(f"path_id     : {obj.path_id}")
    print(f"mTerms      : {len(terms)}")
    print(f"mLanguages  : {[l['Name'] for l in langs]}")
    print(f"loaded in   : {round(time.time() - t0, 1)}s")

    out = P.ORIGINAL
    tmp = out.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    tmp.replace(out)
    print(f"wrote       : {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
