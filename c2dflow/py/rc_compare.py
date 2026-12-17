#!/usr/bin/env python3
"""Commit 2: how good is Compact-2D's single 0.707 RC-scaling factor?

Joins per-net wirelength dumped from the C2D design and from the final routed
3D design (netlen.txt from the route_post plug and pnr3d), and reports, per net and per bucket, the ratio
    r = WL_3D / WL_C2D
Compact-2D assumes r = 0.707 for every net. Buckets: C2D length, fanout,
and whether the net crosses tiers (from tierize cutnets.txt).

usage: rc_compare.py --c2d c2d_netlen.txt --d3 3d_netlen.txt --cut cutnets.txt --out DIR [--tag LDPC]
netlen format: "<net> <fanout> <length_um>" per line
"""
import argparse
import csv
import os
import statistics as st


def load(p):
    d = {}
    for line in open(p):
        t = line.split()
        if len(t) >= 3:
            d[t[0].replace("\\", "")] = (int(t[1]), float(t[2]))
    return d


def bucket_len(L):
    for i, lim in enumerate((2, 5, 10, 20, 50, 100)):
        if L < lim:
            return (i, f"<{lim}um")
    return (6, ">=100um")


def bucket_fo(fo):
    return (0, "1") if fo <= 1 else (1, "2-3") if fo <= 3 else (2, "4-8") if fo <= 8 else (3, ">8")


def summarise(rows, key, scale):
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    out = []
    for k, rs in sorted(groups.items()):
        ratios = [r["ratio"] for r in rs]
        c2d = sum(r["wl_c2d"] for r in rs)
        d3 = sum(r["wl_3d"] for r in rs)
        out.append({
            "bucket": k[1], "nets": len(rs),
            "median_ratio": round(st.median(ratios), 4),
            "p10": round(sorted(ratios)[len(ratios) // 10], 4),
            "p90": round(sorted(ratios)[min(len(ratios) - 1, 9 * len(ratios) // 10)], 4),
            "aggregate_ratio": round(d3 / c2d, 4) if c2d else None,
            "err_vs_scale_pct": round(100 * (d3 - scale * c2d) / (scale * c2d), 2) if c2d else None,
        })
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--c2d", required=True)
    ap.add_argument("--d3", required=True)
    ap.add_argument("--cut")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=0.707)
    ap.add_argument("--tag", default="design")
    ap.add_argument("--min-len", type=float, default=0.5, help="skip nets shorter than this in C2D (um)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    c2d, d3 = load(a.c2d), load(a.d3)
    cut = {x.strip().replace("\\", "") for x in open(a.cut)} if a.cut else set()
    rows = []
    for n, (fo, L) in c2d.items():
        if n not in d3 or L < a.min_len:
            continue
        rows.append({"net": n, "fanout": fo, "wl_c2d": L, "wl_3d": d3[n][1],
                     "ratio": d3[n][1] / L, "crosses_tier": n in cut})
    if not rows:
        raise SystemExit("no common nets - check net-name escaping")
    with open(os.path.join(a.out, f"{a.tag}_pernet.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    tot_c, tot_3 = sum(r["wl_c2d"] for r in rows), sum(r["wl_3d"] for r in rows)
    print(f"[{a.tag}] {len(rows)} nets matched. total WL C2D {tot_c:.0f} um, 3D {tot_3:.0f} um, "
          f"ratio {tot_3/tot_c:.4f} (assumed {a.scale}), error {100*(tot_3-a.scale*tot_c)/(a.scale*tot_c):+.2f}%")
    for name, key in (("length", lambda r: bucket_len(r["wl_c2d"])),
                      ("fanout", lambda r: bucket_fo(r["fanout"])),
                      ("crossing", lambda r: (1, "3D net") if r["crosses_tier"] else (0, "2D net"))):
        s = summarise(rows, key, a.scale)
        with open(os.path.join(a.out, f"{a.tag}_by_{name}.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(s[0]))
            w.writeheader()
            w.writerows(s)
        print(f"  by {name}:")
        for r in s:
            print(f"    {r['bucket']:>8}  n={r['nets']:6d}  median r={r['median_ratio']:.3f}  "
                  f"agg r={r['aggregate_ratio']:.3f}  err={r['err_vs_scale_pct']:+.1f}%")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        ax[0].scatter([r["wl_c2d"] for r in rows], [r["wl_3d"] for r in rows], s=2, alpha=0.3)
        m = max(r["wl_c2d"] for r in rows)
        ax[0].plot([0, m], [0, a.scale * m], "r--", label=f"assumed x{a.scale}")
        ax[0].set_xscale("log"); ax[0].set_yscale("log")
        ax[0].set_xlabel("C2D wirelength (um)"); ax[0].set_ylabel("3D routed wirelength (um)")
        ax[0].legend()
        ax[1].hist([min(3, r["ratio"]) for r in rows], bins=60)
        ax[1].axvline(a.scale, color="r", ls="--")
        ax[1].set_xlabel("WL_3D / WL_C2D per net"); ax[1].set_ylabel("nets")
        fig.suptitle(f"{a.tag}: RC-scaling assumption check")
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, f"{a.tag}_rc_scaling.png"), dpi=150)
    except ImportError:
        pass


if __name__ == "__main__":
    main()
