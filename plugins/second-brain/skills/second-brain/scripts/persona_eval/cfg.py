#!/usr/bin/env python3
"""Print one value from the suite's config (for the shell scripts). usage: cfg.py KEY"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config  # noqa: E402

if __name__ == "__main__":
    key = sys.argv[1]
    if key.endswith("_lines"):                      # one list item per line, for shell loops
        print("\n".join(load_config()[key[:-6]]))
    else:
        v = load_config()[key]
        print(" ".join(v) if isinstance(v, list) else v)
