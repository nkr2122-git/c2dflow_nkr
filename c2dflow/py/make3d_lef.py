#!/usr/bin/env python3
"""Build the merged face-to-face (F2F) two-tier LEF for 3D routing in Innovus.

Stack (bottom -> top):  M1 .. Mtop -Vtop- AP | F2F bond cut | AP_T -Vtop_T- Mtop_T .. M1_T
Tier-2 metal is mirrored, so tier-2 cells see M1_T as their local metal.
AP (--pad-layer) is a dedicated bond-pad layer above Mtop, as in hybrid bonding: it
takes the place of the next PDK metal (M8 for Mtop=M7), keeps the PDK's Vtop cut and
its via definitions (so the Mtop side stays legal), and has simple rules of its own
(no width table), so the square bond pads are legal shapes. --pad-layer "" puts the
pads on Mtop itself (the older model).

Outputs:
  <out>/tech_3d.lef     merged technology LEF (layers, vias, viarules, sites)
  <out>/cells_T.lef     every macro duplicated as <name>_T with layers renamed

Area reality: F2F_VIA draws a square bond pad of --f2f-pad on AP and AP_T (or on
Mtop/Mtop_T without a pad layer), and the F2F cut layer's SPACING enforces --f2f-pitch,
so the number of bond sites is (die side / pitch)^2 per tier. Writes <out>/f2f.txt for the 3D run.

Routing layers that lack RESISTANCE RPERSQ / CAPACITANCE CPERSQDIST get them
from --rc-json (needed because the 3D design is extracted from LEF RC, as no
QRC tech file exists for the merged stack).
"""
import argparse
import json
import math
import os
import re
import sys

BLOCKS = {"LAYER", "VIA", "VIARULE", "SITE", "MACRO", "NONDEFAULTRULE",
          "PROPERTYDEFINITIONS", "UNITS", "SPACING", "NOISETABLE",
          "CORRECTIONTABLE", "BEGINEXT", "ARRAY", "MAXVIASTACK"}
UNNAMED = {"PROPERTYDEFINITIONS", "UNITS", "SPACING", "NOISETABLE", "CORRECTIONTABLE", "BEGINEXT"}


def parse_lef(path):
    """Split a LEF into ('stmt', text) and (kind, name, text) top-level items."""
    items, lines = [], open(path).read().splitlines(keepends=True)
    i = 0
    while i < len(lines):
        t = lines[i].split()
        if not t or t[0].startswith("#"):
            i += 1
            continue
        if t[0] == "END" and len(t) > 1 and t[1] == "LIBRARY":
            break
        if t[0] in BLOCKS and not (t[0] == "MAXVIASTACK" and t[-1] == ";"):
            kind = t[0]
            name = kind if kind in UNNAMED else t[1]
            buf = [lines[i]]
            i += 1
            while i < len(lines):
                buf.append(lines[i])
                u = lines[i].split()
                if u and u[0] == "END" and len(u) > 1 and u[1] == name:
                    break
                i += 1
            i += 1
            items.append((kind, name, "".join(buf)))
        else:
            # simple statement, possibly multi-line until ';'
            buf = [lines[i]]
            while ";" not in lines[i] and i + 1 < len(lines):
                i += 1
                buf.append(lines[i])
            i += 1
            items.append(("stmt", None, "".join(buf)))
    return items


def layer_type(text):
    m = re.search(r"\bTYPE\s+(\w+)", text)
    return m.group(1) if m else ""


def renamer(names, suffix):
    if not names:
        return lambda s: s
    pat = re.compile(r"(?<![\w])(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")(?![\w])")
    return lambda s: pat.sub(lambda m: m.group(1) + suffix, s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tech", required=True, help="2D technology LEF")
    ap.add_argument("--cells", nargs="+", help="macro LEF(s) to duplicate for tier 2")
    ap.add_argument("--top", help="top routing layer used per tier, e.g. M7")
    ap.add_argument("--out")
    ap.add_argument("--tech2d", help="only write the 2D tech LEF with RC filled from --rc-json to this path "
                                     "(for LEF-RC extraction of the 2D and C2D runs) and stop")
    ap.add_argument("--suffix", default="_T")
    ap.add_argument("--f2f-width", type=float, default=0.2, help="bond cut width (um)")
    ap.add_argument("--f2f-spacing", type=float, default=0.2, help="bond cut spacing (um)")
    ap.add_argument("--f2f-res", type=float, default=0.5, help="bond via resistance (ohm)")
    ap.add_argument("--f2f-enclosure", type=float, default=0.0, help="metal enclosure of bond cut (um)")
    ap.add_argument("--f2f-pad", type=float, default=0.0,
                    help="side of the square bond pad drawn on --top and --top_T (um). This is the metal "
                         "each F2F connection takes out of the top routing layers. 0 = width + 2*enclosure")
    ap.add_argument("--f2f-pitch", type=float, default=0.0,
                    help="minimum bond pitch (um); sets the F2F cut SPACING to pitch - width, "
                         "overriding --f2f-spacing. 0 = use --f2f-spacing")
    ap.add_argument("--f2f-nondefault", action="store_true",
                    help="F2F_VIA without DEFAULT: the router may only use bonds placed beforehand (bond planning)")
    ap.add_argument("--pad-layer", default="AP",
                    help='name of the bond-pad layer added above --top on each tier ("" = pads on --top)')
    ap.add_argument("--rc-json", help='{"M2": {"rpersq": .., "cpersqdist": .., "edgecap": ..}, ...}')
    a = ap.parse_args()
    if not a.tech2d:
        if not (a.cells and a.top and a.out):
            ap.error("--cells, --top and --out are required unless --tech2d is given")
        os.makedirs(a.out, exist_ok=True)
    sfx = a.suffix
    rc = json.load(open(a.rc_json)) if a.rc_json else {}

    items = parse_lef(a.tech)
    layers = [(n, t) for k, n, t in items if k == "LAYER"]
    order = [n for n, _ in layers]
    routing = [n for n, t in layers if layer_type(t) == "ROUTING"]
    if a.tech2d and not a.top:
        a.top = routing[-1]
    if a.top not in routing:
        sys.exit(f"--top {a.top} not a routing layer; routing layers: {routing}")
    first = order.index(routing[0])
    last = order.index(a.top)
    stack = order[first:last + 1]                       # tier-1 BEOL used
    below = [n for n in order[:first]]                  # masterslice etc.
    dropped = set(order[last + 1:])
    ltext = dict(layers)
    # dedicated bond-pad layer: PDK cut above --top + our own AP layer in place of the next metal
    pad_layer, bond_cut, m_next = a.pad_layer, None, None
    if pad_layer and not a.tech2d:
        rest = order[last + 1:]
        cut_above = next((n for n in rest if layer_type(ltext[n]) == "CUT"), None)
        route_above = next((n for n in rest if layer_type(ltext[n]) == "ROUTING"), None)
        if cut_above and route_above and order.index(cut_above) < order.index(route_above):
            bond_cut, m_next = cut_above, route_above
            if pad_layer in order:
                sys.exit(f"--pad-layer {pad_layer} is already a layer of the PDK; pick another name")
        else:
            print(f"[lef] WARNING: no cut + metal above {a.top}: bond pads go on {a.top} itself")
            pad_layer = ""
    ren_next = lambda x: x
    if m_next:
        pat_next = re.compile(r"(?<![\w])%s(?![\w])" % re.escape(m_next))
        ren_next = lambda x: pat_next.sub(pad_layer, x)
        dropped -= {bond_cut, m_next}
        ltext[bond_cut] = ren_next(ltext[bond_cut])
        stack = stack + [bond_cut, pad_layer]
    stack_set = set(stack)
    ren = renamer(stack, sfx)
    print(f"[lef] tier stack: {stack}")
    print(f"[lef] dropped above top: {sorted(dropped)}")

    warned = set()
    scale = float(rc.get("_scale", 1))

    def add_rc(name, text):
        """Give a layer LEF RC if it has none. Values in rc-json are REAL (1x) per-um
        numbers; the LEF geometry may be scaled (_scale, 4 for the course ASAP7):
          R = RPERSQ * L/W        -> RPERSQ = r_per_um * W_real          (ohm/sq)
          C = CPERSQDIST * W * L  -> CPERSQDIST = c_per_um / (scale * W) (pF/um^2, W in drawn um)
        so a wire drawn L um long gets the R and C of a real L/scale um wire."""
        typ = layer_type(text)
        base = name[:-len(sfx)] if name.endswith(sfx) else name
        v = rc.get(base) or (rc.get(m_next) if m_next and base == pad_layer else None)
        add = ""
        if typ == "ROUTING":
            has_r = re.search(r"\bRESISTANCE\s+RPERSQ", text)
            has_c = re.search(r"\bCAPACITANCE\s+CPERSQDIST", text)
            if has_r and has_c:
                return text
            if not v or "r_per_um" not in v:
                if base not in warned:
                    warned.add(base)
                    print(f"[lef] WARNING: {base} has no LEF RC and none in --rc-json; LEF-RC extraction will be wrong")
                return text
            m = re.search(r"\bWIDTH\s+([\d.]+)\s*;", text)
            if not m:
                print(f"[lef] WARNING: {base} has no WIDTH; cannot convert RC")
                return text
            w = float(m.group(1))
            if not has_r:
                add += f"  RESISTANCE RPERSQ {v['r_per_um'] * w / scale:.6g} ;\n"
            if not has_c:
                add += f"  CAPACITANCE CPERSQDIST {v['c_per_um'] * 1e-3 / (scale * w):.6g} ;\n"
        elif typ == "CUT":
            if re.search(r"\bRESISTANCE\s+[\d.]", text) or not v or "r_per_cut" not in v:
                return text
            add += f"  RESISTANCE {v['r_per_cut']} ;\n"
        else:
            return text
        return re.sub(r"(\n\s*END\s+%s\s*$)" % re.escape(name), "\n" + add.rstrip("\n") + r"\1",
                      text.rstrip("\n")) + "\n"

    if a.tech2d:
        # same LEF, every layer that lacks LEF RC gets it from --rc-json
        d = os.path.dirname(a.tech2d)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.tech2d, "w") as f:
            for k, n, t in items:
                f.write((add_rc(n, t) if k == "LAYER" else t).rstrip("\n") + "\n\n")
            f.write("END LIBRARY\n")
        print(f"[lef] wrote {a.tech2d}: 2D tech LEF with RC from {a.rc_json}")
        return

    # header: everything before the first LAYER, in the original order
    # (LEF requires e.g. UNITS before MANUFACTURINGGRID)
    out, header_ids = [], set()
    for idx, (k, n, t) in enumerate(items):
        if k == "LAYER":
            break
        out.append(t)
        header_ids.add(idx)
    tail_stmts = [t for idx, (k, n, t) in enumerate(items) if k == "stmt" and idx not in header_ids]
    # layers: below, tier1, F2F, tier2 mirrored
    w, s = a.f2f_width, a.f2f_spacing
    if a.f2f_pitch > 0:
        if a.f2f_pitch <= w:
            sys.exit(f"--f2f-pitch {a.f2f_pitch} must be larger than --f2f-width {w}")
        s = round(a.f2f_pitch - w, 6)
    # bond pad: snap the half-size to the manufacturing grid
    grid = 0.0
    for t in tail_stmts + [items[i][-1] for i in header_ids]:
        m = re.search(r"\bMANUFACTURINGGRID\s+([\d.]+)", t)
        if m:
            grid = float(m.group(1))
    h = max(a.f2f_pad / 2, w / 2 + a.f2f_enclosure)
    if grid:
        h = math.ceil(round(h / grid, 6)) * grid
    h = round(h, 6)
    q = w / 2
    pad = 2 * h
    pitch = round(w + s, 6)
    pad_top = pad_layer or a.top
    aps = 0
    if pad_layer:
        mdir = re.search(r"\bDIRECTION\s+(\w+)", ltext[a.top])
        apdir = "HORIZONTAL" if (mdir and mdir.group(1) == "VERTICAL") else "VERTICAL"
        mw8 = re.search(r"\bWIDTH\s+([\d.]+)\s*;", ltext[m_next])
        apw = float(mw8.group(1)) if mw8 else w
        if pitch - pad <= 0:
            sys.exit(f"--f2f-pitch {pitch} must be larger than the pad {pad} (pads would touch)")
        # AP metal spacing: the next metal's own spacing (pads are kept a pitch apart by
        # the F2F cut spacing and by bond planning, not by this rule). A pitch-sized
        # spacing here would also apply to Vtop landings and route blockages next to pads.
        ms8 = re.search(r"\bSPACING\s+([\d.]+)\s*;", ltext[m_next])
        aps = round(min(float(ms8.group(1)) if ms8 else 0.1 * pitch, pitch - pad), 6)
        # tracks at the bond pitch, offset half a pitch: AP and AP_T run perpendicular,
        # so their track crossings are exactly the bond-site grid and the router puts
        # bonds on sites (same-direction layers would let bonds land anywhere)
        ltext[pad_layer] = (f"LAYER {pad_layer}\n  TYPE ROUTING ;\n  DIRECTION {apdir} ;\n  PITCH {pitch} ;\n"
                            f"  OFFSET {round(pitch / 2, 6)} ;\n"
                            f"  WIDTH {apw} ;\n  SPACING {aps} ;\nEND {pad_layer}\n")
        print(f"[lef] bond-pad layer {pad_layer} above {a.top} (via {bond_cut}, replaces {m_next}): "
              f"pads {pad:.4g} um, pitch {pitch:.4g} um, spacing {aps:.4g} um")
    for n in below:
        out.append(ltext[n])
    for n in stack:
        out.append(add_rc(n, ltext[n]))
    out.append(f"LAYER F2F\n  TYPE CUT ;\n  SPACING {s} ;\n  WIDTH {w} ;\n  RESISTANCE {a.f2f_res} ;\nEND F2F\n\n")
    for n in reversed(stack):
        t2 = ren(ltext[n])
        if pad_layer and n == pad_layer:
            t2 = re.sub(r"\bDIRECTION\s+(HORIZONTAL|VERTICAL)",
                        lambda m: "DIRECTION " + ("VERTICAL" if m.group(1) == "HORIZONTAL" else "HORIZONTAL"), t2)
        out.append(add_rc(n + sfx, t2))

    # other blocks: copy those that only reference kept layers; duplicate tier-1 ones for tier 2
    # (with a pad layer, blocks on Mtop/Vtop/<next metal> are kept with the next metal renamed to AP)
    all_layers = set(order) | ({pad_layer} if pad_layer else set())
    for idx, (k, n, t) in enumerate(items):
        if idx in header_ids or k in ("stmt", "LAYER", "MACRO"):
            continue
        t = ren_next(t)
        used = {m.group(1) for m in re.finditer(r"\bLAYER\s+(\S+)", t)} & all_layers
        if used & dropped:
            continue
        out.append(t)
        if k in ("VIA", "VIARULE", "NONDEFAULTRULE") and used and used <= stack_set:
            out.append(ren(t).replace(f"{k} {n}", f"{k} {n}{sfx}", 1).replace(f"END {n}", f"END {n}{sfx}"))
    # bond pad on each tier ("area reality")
    top_txt = ltext[pad_top]
    mp = re.search(r"\bPITCH\s+([\d.]+)", top_txt)
    mw = re.search(r"\bWIDTH\s+([\d.]+)\s*;", top_txt)
    ms = re.search(r"\bSPACING\s+([\d.]+)\s*;", top_txt)
    print(f"[lef] F2F bond: cut {w} um, pitch {pitch:.4g} um, pad {pad:.4g} x {pad:.4g} um on "
          f"{pad_top} and {pad_top}{sfx}, R {a.f2f_res} ohm")
    if mp and not pad_layer:
        tp = float(mp.group(1))
        tsp = float(ms.group(1)) if ms else (tp - float(mw.group(1)) if mw else 0.0)
        blocked = math.ceil(round((pad + tsp) / tp, 6))
        print(f"[lef] F2F area: each bond pad blocks ~{blocked} {a.top} tracks (pitch {tp}) on each tier; "
              f"pad covers {100 * pad * pad / (pitch * pitch):.1f}% of one bond-pitch cell")
    with open(os.path.join(a.out, "f2f.txt"), "w") as f:
        f.write(f"f2f_cut_um {w}\nf2f_pitch_um {pitch}\nf2f_pad_um {pad}\nf2f_res_ohm {a.f2f_res}\n"
                f"top_layer {pad_top}\npad_layer_spacing_um {aps if pad_layer else 0}\nmfg_grid_um {grid}\n")
    out.append(
        f"VIA F2F_VIA{'' if a.f2f_nondefault else ' DEFAULT'}\n"
        f"  LAYER {pad_top} ;\n    RECT {-h} {-h} {h} {h} ;\n"
        f"  LAYER F2F ;\n    RECT {-q} {-q} {q} {q} ;\n"
        f"  LAYER {pad_top}{sfx} ;\n    RECT {-h} {-h} {h} {h} ;\n"
        f"END F2F_VIA\n\n")
    out.extend(tail_stmts)
    out.append("END LIBRARY\n")
    with open(os.path.join(a.out, "tech_3d.lef"), "w") as f:
        f.write("\n".join(x.rstrip("\n") + "\n" for x in out))

    # tier-2 cell LEF
    n_mac = 0
    with open(os.path.join(a.out, "cells_T.lef"), "w") as f:
        f.write('VERSION 5.8 ;\nBUSBITCHARS "[]" ;\nDIVIDERCHAR "/" ;\n\n')
        for path in a.cells:
            for k, n, t in parse_lef(path):
                if k != "MACRO":
                    continue
                body = ren(t)
                body = re.sub(r"^(\s*MACRO\s+)%s\b" % re.escape(n), r"\g<1>%s%s" % (n, sfx), body, count=1, flags=re.M)
                body = re.sub(r"(\n\s*END\s+)%s(\s*)$" % re.escape(n), r"\g<1>%s%s\2" % (n, sfx), body.rstrip()) + "\n"
                bad = {m.group(1) for m in re.finditer(r"\bLAYER\s+(\S+)", t)} & dropped
                if bad:
                    print(f"[lef] WARNING: macro {n} uses layers above --top: {bad}")
                f.write(body + "\n")
                n_mac += 1
        f.write("END LIBRARY\n")
    print(f"[lef] wrote tech_3d.lef ({2*len([x for x in stack if x in routing or x == pad_layer])} routing layers) "
          f"and cells_T.lef ({n_mac} macros)")


if __name__ == "__main__":
    main()
