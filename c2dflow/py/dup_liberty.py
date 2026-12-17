#!/usr/bin/env python3
"""Copy Liberty files, renaming every cell to <cell><suffix> (tier-2 cells).

Timing is unchanged: tier-2 devices are assumed identical to tier 1 (as in
Compact-2D / Shrunk-2D). Handles .lib and .lib.gz (a .gz input is written back compressed).

usage: dup_liberty.py --out DIR [--suffix _T] lib1.lib.gz lib2.lib ...
"""
import argparse
import gzip
import os
import re


def opener(p, mode):
    return gzip.open(p, mode + "t") if p.endswith(".gz") else open(p, mode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("libs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--suffix", default="_T")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cell = re.compile(r'(\bcell\s*\(\s*)("?)([\w$]+)("?)(\s*\))')
    lib = re.compile(r'(\blibrary\s*\(\s*)("?)([\w$.]+)("?)(\s*\))')
    for p in a.libs:
        txt = opener(p, "r").read()
        txt, n = cell.subn(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{a.suffix}{m.group(4)}{m.group(5)}", txt)
        txt = lib.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{a.suffix}{m.group(4)}{m.group(5)}", txt, count=1)
        base = os.path.basename(p)
        stem = base[:-3] if base.endswith(".gz") else base
        stem = stem[:-4] if stem.endswith(".lib") else stem
        gz = base.endswith(".gz")
        q = os.path.join(a.out, f"{stem}{a.suffix}.lib" + (".gz" if gz else ""))
        with opener(q, "w") as f:
            f.write(txt)
        print(f"[lib] {base}: {n} cells -> {q}")


if __name__ == "__main__":
    main()
