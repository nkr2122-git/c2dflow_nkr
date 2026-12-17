#!/usr/bin/env python3
"""Does the F2F bond's R or its C dominate the delay it adds?

Two answers, written to <out>/:

1. Per-net Elmore estimate (f2f_rc_pernet.csv, needs no licence)
   For every net with n F2F vias (f2f_nets.txt from pnr3d/scripts/2_route.tcl):
     dT_C = 0.69 * R_drv * n*C_f2f      the driver has to charge the bond C
     dT_R = 0.69 * n*R_f2f * C_net      the bond R in series with the net's C
   R_drv is the driver cell's effective drive resistance, taken from the slope of
   its NLDM delay table versus load (middle input slew). C_net is the whole net's
   C, so dT_R is an upper bound. C dominates where dT_C / dT_R > 1, i.e. where
     R_drv > R_f2f * C_net / C_f2f      (the crossover drive resistance).

2. Measured what-if timing (f2f_whatif.csv, from the Innovus run)
   pnr3d/scripts/3_whatif.tcl times the same routed design four times: base SPEF, and with
   the bond C, the bond R, or both added by f2f_spef.py. The WNS/TNS/power
   differences against base show which one actually moves timing.

usage: f2f_rc.py --nets <run>/pnr3d/output/3d/f2f_nets.txt --libs a.lib.gz ... --res 0.5 --cap 0.2
                 [--whatif <run>/pnr3d/output/whatif] --out runs/X/f2f
"""
import argparse
import csv
import gzip
import math
import os
import re
import statistics as st

UNITS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15,
         "f": 1.0, "mf": 1e-3, "uf": 1e-6, "nf": 1e-9, "pf": 1e-12, "ff": 1e-15}


def opener(p):
    return gzip.open(p, "rt") if p.endswith(".gz") else open(p)


def floats(s):
    return [float(x) for x in re.findall(r"-?[\d.]+(?:[eE][-+]?\d+)?", s)]


def group_body(txt, start):
    """Text between the '{' at/after start and its matching '}'."""
    i = txt.index("{", start)
    depth = 0
    for j in range(i, len(txt)):
        if txt[j] == "{":
            depth += 1
        elif txt[j] == "}":
            depth -= 1
            if depth == 0:
                return txt[i + 1:j]
    return txt[i + 1:]


def lib_drive_res(path):
    """{cell: effective drive resistance in ohm} from NLDM cell_rise/cell_fall tables."""
    txt = opener(path).read()
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S).replace("\\\n", " ")
    m = re.search(r'time_unit\s*:\s*"?\s*([\d.]+)\s*(\w+)', txt)
    tu = float(m.group(1)) * UNITS[m.group(2).lower()] if m else 1e-9
    m = re.search(r"capacitive_load_unit\s*\(\s*([\d.]+)\s*,\s*(\w+)\s*\)", txt)
    cu = float(m.group(1)) * UNITS[m.group(2).lower()] if m else 1e-12
    templ = {}
    for m in re.finditer(r"lu_table_template\s*\(\s*(\w+)\s*\)", txt):
        b = group_body(txt, m.end())
        v = dict(re.findall(r"(variable_[12])\s*:\s*(\w+)", b))
        idx = {k: floats(x) for k, x in re.findall(r'(index_[12])\s*\(\s*"([^"]*)"', b)}
        templ[m.group(1)] = (v, idx)
    res = {}
    for m in re.finditer(r"\bcell\s*\(\s*\"?([\w$]+)\"?\s*\)", txt):
        body = group_body(txt, m.end())
        rs = []
        for tm in re.finditer(r"\b(cell_rise|cell_fall)\s*\(\s*(\w+)\s*\)", body):
            tb = group_body(body, tm.end())
            v, idx = templ.get(tm.group(2), ({}, {}))
            idx = dict(idx)
            for k, x in re.findall(r'(index_[12])\s*\(\s*"([^"]*)"', tb):
                idx[k] = floats(x)
            vm = re.search(r"values\s*\((.*?)\)\s*;", tb, re.S)
            if not vm:
                continue
            rows = [floats(r) for r in re.findall(r'"([^"]*)"', vm.group(1))]
            if not rows or len(rows[0]) < 2:
                continue
            load_is_2 = v.get("variable_2", "total_output_net_capacitance") == "total_output_net_capacitance"
            if load_is_2:
                loads, delays = idx.get("index_2", []), rows[len(rows) // 2]
            else:
                loads = idx.get("index_1", [])
                col = len(rows[0]) // 2
                delays = [r[col] for r in rows]
            if len(loads) != len(delays) or len(loads) < 2:
                continue
            mx, my = st.mean(loads), st.mean(delays)
            den = sum((x - mx) ** 2 for x in loads)
            if den <= 0:
                continue
            slope = sum((x - mx) * (y - my) for x, y in zip(loads, delays)) / den
            rs.append(slope * tu / cu / 0.69)       # Elmore: t50 = 0.69 R C
        if rs:
            res[m.group(1)] = st.median(rs)
    return res


def parse_timing(d):
    """WNS/TNS (ns) and violating paths from time_design summary files in d."""
    import glob
    txt = " ".join(opener(p).read() for p in glob.glob(os.path.join(d, "*.summary*")))
    out = {}
    for k, pat in (("wns_ns", r"WNS \(ns\):\|\s*(-?[\d.]+)"), ("tns_ns", r"TNS \(ns\):\|\s*(-?[\d.]+)"),
                   ("viol_paths", r"Violating Paths:\|\s*(\d+)")):
        m = re.search(pat, txt)
        out[k] = float(m.group(1)) if m else None
    return out


def parse_power(p):
    if not os.path.exists(p):
        return {}
    txt = open(p).read()
    out = {}
    for k, pat in (("total_mW", r"Total Power:\s*([\d.eE+-]+)"),
                   ("switching_mW", r"Total Switching Power:\s*([\d.eE+-]+)")):
        m = re.search(pat, txt)
        out[k] = float(m.group(1)) if m else None
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nets", required=True)
    ap.add_argument("--libs", nargs="+", required=True)
    ap.add_argument("--res", type=float, required=True, help="bond R per F2F via, ohm")
    ap.add_argument("--cap", type=float, required=True, help="bond C per F2F via, fF")
    ap.add_argument("--net-cap-unit", default="fF", help="unit of the caps in f2f_nets.txt (library cap unit; fF for ASAP7)")
    ap.add_argument("--suffix", default="_T")
    ap.add_argument("--whatif", help="dir holding timing_{base,C,R,RC}/ and power_{base,C,R,RC}.rpt")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rdrv = {}
    for p in a.libs:
        rdrv.update(lib_drive_res(p))
    print(f"[f2f_rc] drive resistance for {len(rdrv)} cells "
          f"(median {st.median(rdrv.values()) / 1e3:.2f} kohm)" if rdrv else "[f2f_rc] WARNING: no NLDM tables found")
    ncu = UNITS[a.net_cap_unit.lower()]
    cf, rf = a.cap * 1e-15, a.res
    rows, nolib = [], set()
    for line in open(a.nets):
        t = line.split()
        if len(t) < 4 or t[0].startswith("#"):
            continue
        net, n, cell = t[0], int(t[1]), t[2]
        base = cell[:-len(a.suffix)] if cell.endswith(a.suffix) else cell
        if base not in rdrv:
            nolib.add(base)
            continue
        try:
            cnet = float(t[3]) * ncu
        except ValueError:
            continue
        if not math.isfinite(cnet):
            continue
        rd = rdrv[base]
        dtc = 0.69 * rd * n * cf
        dtr = 0.69 * n * rf * cnet
        rows.append({"net": net, "n_f2f": n, "driver": cell, "r_drv_ohm": round(rd, 1),
                     "c_net_fF": round(cnet * 1e15, 4), "dT_C_ps": round(dtc * 1e12, 5),
                     "dT_R_ps": round(dtr * 1e12, 6),
                     "C_over_R": round(dtc / dtr, 2) if dtr else None,
                     "crossover_r_drv_ohm": round(rf * cnet / cf, 2) if cf else None})
    if nolib:
        print(f"[f2f_rc] {len(nolib)} driver types not in the Liberty files (ports, macros?): {sorted(nolib)[:5]}")
    if rows:
        with open(os.path.join(a.out, "f2f_rc_pernet.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        ratios = [r["C_over_R"] for r in rows if r["C_over_R"]]
        cdom = sum(1 for x in ratios if x > 1)
        print(f"[f2f_rc] {len(rows)} 3D nets, R_f2f {rf} ohm, C_f2f {a.cap} fF per bond")
        print(f"  median dT_C {st.median(r['dT_C_ps'] for r in rows):.4f} ps, "
              f"median dT_R {st.median(r['dT_R_ps'] for r in rows):.6f} ps (upper bound)")
        print(f"  C dominates on {cdom}/{len(ratios)} nets ({100 * cdom / max(1, len(ratios)):.1f}%), "
              f"median dT_C/dT_R = {st.median(ratios):.0f}x, min {min(ratios):.1f}x")
        print(f"  R would dominate only for drivers stronger than "
              f"{st.median(r['crossover_r_drv_ohm'] for r in rows):.1f} ohm (median net); "
              f"strongest cell in the libraries: {min(rdrv.values()):.0f} ohm")
    if a.whatif:
        res = []
        for v in ("base", "C", "R", "RC"):
            tdir, pw = f"timing_{v}", f"power_{v}.rpt"
            r = {"variant": v}
            r.update(parse_timing(os.path.join(a.whatif, tdir)))
            r.update(parse_power(os.path.join(a.whatif, pw)))
            res.append(r)
        b = res[0]
        for r in res[1:]:
            for k in ("wns_ns", "tns_ns", "total_mW"):
                if r.get(k) is not None and b.get(k) is not None:
                    r["d_" + k] = round(r[k] - b[k], 6)
        keys = list(dict.fromkeys(k for r in res for k in r))
        with open(os.path.join(a.out, "f2f_whatif.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(res)
        print("[f2f_rc] what-if timing on the routed 3D design (delta vs base):")
        for r in res:
            print("   " + "  ".join(f"{k}={r.get(k)}" for k in keys))


if __name__ == "__main__":
    main()
