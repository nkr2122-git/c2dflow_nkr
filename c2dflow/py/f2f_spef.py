#!/usr/bin/env python3
"""Add the F2F bond's own R and/or C to an Innovus SPEF ("what-if" parasitics).

LEF-RC extraction of the merged stack gives each F2F via only its cut RESISTANCE.
A real hybrid bond also has the capacitance of its two pads (and the pad-to-pad
fringe), which no LEF field can carry. This script adds, for every net that uses
n F2F vias (from f2f_nets.txt, written by pnr3d/scripts/2_route.tcl):

  mode C  : a grounded cap of n * --cap fF at the net's driver node
  mode R  : a series resistor of n * --res ohm right after the driver node
  mode RC : both

Both are lumped at the driver, because Innovus SPEF nodes carry no coordinates.
For C this under-counts only R_wire_upstream * C_f2f (small next to R_driver * C_f2f).
For R it is an UPPER bound: the resistor drives the whole net's C instead of only
the part beyond the bond. So "C dominates" in this test is a conservative result.

usage: f2f_spef.py --spef in.spef --nets f2f_nets.txt --mode C --cap 0.2 --res 0.5 --out out.spef
"""
import argparse
import gzip
import re
import sys

UNIT = {"F": 1.0, "PF": 1e-12, "FF": 1e-15, "NF": 1e-9, "UF": 1e-6,
        "OHM": 1.0, "KOHM": 1e3, "MOHM": 1e6}


def opener(p, mode):
    return gzip.open(p, mode + "t") if p.endswith(".gz") else open(p, mode)


def norm(s):
    return s.replace("\\", "")


def load_nets(path):
    """net -> number of F2F vias. Lines: net n_f2f [driver_cell cap pincap]"""
    nets = {}
    for line in open(path):
        t = line.split()
        if not t or t[0].startswith("#") or len(t) < 2:
            continue
        try:
            n = int(t[1])
        except ValueError:
            continue
        if n > 0:
            nets[norm(t[0])] = n
    return nets


def fmt(v):
    return f"{v:.6g}"


def patch_block(block, n, mode, c_add, r_add, uid):
    """block: lines from '*D_NET' to '*END' of one net. Returns (lines, added_c, ok)."""
    net = block[0].split()[1]
    secs = {"*CONN": [], "*CAP": [], "*RES": [], "*INDUC": []}
    order, cur = [], None
    for ln in block[1:]:
        t = ln.split()
        if t and t[0] in secs:
            cur = t[0]
            order.append(cur)
            continue
        if t and t[0] == "*END":
            break
        if cur:
            secs[cur].append(ln)
    drv = None
    for ln in secs["*CONN"]:
        t = ln.split()
        if len(t) >= 3 and ((t[0] == "*I" and t[2] == "O") or (t[0] == "*P" and t[2] in ("I", "B"))):
            drv = t[1]
            break
    if drv is None:
        return block, 0.0, False

    def nxt(lines):
        return 1 + max([int(x.split()[0]) for x in lines if x.split() and x.split()[0].isdigit()] or [0])

    dc = n * c_add if "C" in mode else 0.0
    if dc:
        secs["*CAP"].append(f"{nxt(secs['*CAP'])} {drv} {fmt(dc)}\n")
        if "*CAP" not in order:
            order.insert(1 if "*CONN" in order else 0, "*CAP")
    if "R" in mode and secs["*RES"]:
        newnode = f"{net}:{900000000 + uid}"
        moved = []
        for ln in secs["*RES"]:
            t = ln.split()
            if len(t) >= 4 and drv in (t[1], t[2]):
                t = [newnode if x == drv else x for x in t]
                ln = " ".join(t) + "\n"
            moved.append(ln)
        moved.append(f"{nxt(moved)} {drv} {newnode} {fmt(n * r_add)}\n")
        secs["*RES"] = moved
    head = block[0].split()
    if dc and len(head) >= 3:
        try:
            head[2] = fmt(float(head[2]) + dc)
        except ValueError:
            pass
    out = [" ".join(head) + "\n"]
    for s in order:
        out.append(s + "\n")
        out.extend(secs[s])
    out.append("*END\n")
    return out, dc, True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spef", required=True)
    ap.add_argument("--nets", required=True, help="f2f_nets.txt from pnr3d/scripts/2_route.tcl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=("C", "R", "RC"), default="RC")
    ap.add_argument("--cap", type=float, default=0.2, help="bond capacitance per F2F via, fF")
    ap.add_argument("--res", type=float, default=0.5, help="bond resistance per F2F via, ohm")
    a = ap.parse_args()
    targets = load_nets(a.nets)
    cu, ru = 1e-12, 1.0
    namemap = {}
    in_map = False
    done, failed, c_tot = 0, 0, 0.0
    uid = 0
    with opener(a.spef, "r") as f, opener(a.out, "w") as g:
        block = None
        for ln in f:
            t = ln.split()
            if block is not None:
                block.append(ln)
                if t and t[0] == "*END":
                    name = norm(namemap.get(block[0].split()[1], block[0].split()[1]))
                    if name in targets:
                        uid += 1
                        block, dc, ok = patch_block(block, targets[name], a.mode,
                                                    a.cap * 1e-15 / cu, a.res / ru, uid)
                        done += ok
                        failed += not ok
                        c_tot += dc * cu
                    g.writelines(block)
                    block = None
                continue
            if t:
                if t[0] == "*C_UNIT" and len(t) >= 3:
                    cu = float(t[1]) * UNIT[t[2].upper()]
                elif t[0] == "*R_UNIT" and len(t) >= 3:
                    ru = float(t[1]) * UNIT[t[2].upper()]
                elif t[0] == "*NAME_MAP":
                    in_map = True
                elif t[0] in ("*PORTS", "*D_NET", "*POWER_NETS", "*GROUND_NETS", "*DEFINE"):
                    in_map = False
                elif in_map and len(t) >= 2 and t[0].startswith("*"):
                    namemap[t[0]] = t[1]
                if t[0] == "*D_NET":
                    block = [ln]
                    continue
            g.write(ln)
    missing = len(targets) - done - failed
    print(f"[f2f_spef] mode {a.mode}: patched {done} nets "
          f"({'+%g fF ' % a.cap if 'C' in a.mode else ''}{'+%g ohm ' % a.res if 'R' in a.mode else ''}per bond), added {c_tot * 1e15:.1f} fF in total; "
          f"{failed} without a driver, {missing} not found in SPEF")
    if done == 0:
        sys.exit("no nets patched - check net-name escaping between f2f_nets.txt and the SPEF")


if __name__ == "__main__":
    main()
