#!/usr/bin/env python3
"""Export the full translation list (CSV) from langsource_orig + cache + overrides."""
import sys

import loc_core


def main():
    n, counts = loc_core.export_csv()
    print(f"wrote {loc_core.LIST_CSV} rows={n}")
    for src, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {src}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
