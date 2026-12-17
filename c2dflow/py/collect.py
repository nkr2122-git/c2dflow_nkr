#!/usr/bin/env python3
"""2D vs C2D vs 3D table: <runs>/summary.csv

Sources, all from the ADAM-style run directories:
  metrics.csv            ADAM's filtered metric table (get_metrics.py), route.* columns:
                         <runs>/2d/metrics, <runs>/c2d/metrics, <runs>/c2d/pnr3d/metrics
  postRoute.power.rpt    power BEFORE ADAM adds fillers/decaps (3D has none), so this is
                         the like-for-like power: pnr/report and pnr3d/report
  3d/summary.txt         F2F counts and bond-area numbers from pnr3d

usage: collect.py <runs>
"""
import csv
import gzip
import os
import re
import sys

KEEP = ["route.timing.setup.wns", "route.timing.setup.tns", "route.timing.setup.feps",
        "route.timing.hold.wns", "route.timing.hold.tns",
        "route.route.wirelength", "route.design.area", "route.design.density",
        "route.design.instances", "route.power"]
POWER = (("pwr_total_mW", r"Total Power:\s*([\d.eE+-]+)"),
         ("pwr_internal_mW", r"Total Internal Power:\s*([\d.eE+-]+)"),
         ("pwr_switching_mW", r"Total Switching Power:\s*([\d.eE+-]+)"),
         ("pwr_leakage_mW", r"Total Leakage Power:\s*([\d.eE+-]+)"))


def read_text(p):
    if os.path.exists(p):
        return open(p).read()
    if os.path.exists(p + ".gz"):
        return gzip.open(p + ".gz", "rt").read()
    return ""


def main():
    runs = sys.argv[1]
    dirs = {"2d": (os.path.join(runs, "2d"), "pnr"),
            "c2d": (os.path.join(runs, "c2d"), "pnr"),
            "3d": (os.path.join(runs, "c2d", "pnr3d"), "")}
    rows = []
    for tag, (d, sub) in dirs.items():
        if not os.path.isdir(d):
            continue
        r = {"run": tag}
        m = os.path.join(d, "metrics", "metrics.csv")
        if os.path.exists(m):
            got = next(csv.DictReader(open(m)), {})
            for k in KEEP:
                r[k] = got.get(k, "")
        else:
            print(f"[collect] {tag}: no {m}")
        txt = read_text(os.path.join(d, sub, "report", "postRoute.power.rpt"))
        for k, pat in POWER:
            mm = re.search(pat, txt)
            r[k] = mm.group(1) if mm else ""
        s = os.path.join(d, "output", "3d", "summary.txt")
        if os.path.exists(s):
            for line in open(s):
                t = line.split()
                if len(t) == 2:
                    r["3d." + t[0]] = t[1]
        rows.append(r)
    if not rows:
        sys.exit("no runs found under " + runs)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(os.path.join(runs, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    base = next((r for r in rows if r["run"] == "2d"), None)
    for r in rows:
        print(f"== {r['run']}")
        for k in keys:
            v = r.get(k, "")
            if v == "":
                continue
            note = ""
            if base is not None and r is not base and k in base:
                try:
                    note = f"   ({100 * (float(v) / float(base[k]) - 1):+.1f}% vs 2D)"
                except (ValueError, ZeroDivisionError):
                    pass
            print(f"   {k:34s} {v}{note}")
    print(f"[collect] wrote {os.path.join(runs, 'summary.csv')}")


if __name__ == "__main__":
    main()
