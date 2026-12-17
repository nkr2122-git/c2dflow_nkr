#!/usr/bin/env python3
"""Compact-2D steps 3-5: placement contraction, bin-based FM tier partitioning,
per-tier legalization. Writes the two-tier 3D placement for Innovus.

Inputs : C2D DEF (defOut -floorplan -netlist), macro LEF(s), C2D Verilog netlist
Outputs: <out>/3d.def       components FIXED, tier-2 cells renamed <macro><suffix>
         <out>/3d.v         netlist with tier-2 cell types renamed
         <out>/tiers.csv    instance,tier,dx_um,dy_um (legalization displacement)
         <out>/tierize.log  summary (cut size, displacement, overflow)
"""
import argparse
import csv
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from defio import Row, read_def, read_macro_sizes, write_def  # noqa: E402
from fm import BinFM  # noqa: E402


def norm(name):
    """Compare instance names across Verilog/DEF escaping conventions."""
    return name.replace("\\", "").strip()


def contract(d, s, grid=1):
    """Scale every cell centre, IO pin and the die by s (Compact-2D: 0.707),
    snapping the die and pins to the manufacturing grid (in DBU)."""
    def snap(v):
        return int(round(v * s / grid)) * grid
    x0, y0, x1, y1 = d.die
    d.die = (snap(x0), snap(y0), snap(x1), snap(y1))
    for p in d.pins.values():
        p.x, p.y = snap(p.x), snap(p.y)


def read_tracks(path):
    """TRACKS of a DEF: {(layer, 'X'|'Y'): (start, step)} (X = vertical tracks, x coordinates)."""
    pat = re.compile(r"TRACKS\s+([XY])\s+(-?\d+)\s+DO\s+\d+\s+STEP\s+(\d+)"
                     r"(?:\s+MASK\s+\d+(?:\s+SAMEMASK)?)?\s+LAYER\s+([^;]+);")
    out = {}
    with open(path) as f:
        txt = f.read()
    for m in pat.finditer(txt):
        for L in m.group(4).split():
            out.setdefault((L, m.group(1)), (int(m.group(2)), int(m.group(3))))
    return out


def snap_pins_to_tracks(d, tracks, log):
    """Contracted I/O pins land between routing tracks; put each on the nearest free
    track of its own layer (along its die edge), as Innovus did in 2D/C2D. Tracks keep
    the C2D start/step: both dies start at 0, so Innovus builds the same pattern."""
    x0, y0, x1, y1 = d.die
    used, moved, dist, skipped = set(), 0, 0, 0
    for p in sorted(d.pins.values(), key=lambda q: (q.layer, q.x, q.y)):
        if p.use in ("POWER", "GROUND") or not p.layer or p.x is None:
            continue
        along_x = p.orient in ("N", "S", "FN", "FS")      # bottom/top edge: pin moves along x
        key = (p.layer, "X" if along_x else "Y")
        if key not in tracks:
            skipped += 1
            continue
        start, step = tracks[key]
        v, lo, hi = (p.x, x0, x1) if along_x else (p.y, y0, y1)
        k0 = round((v - start) / step)
        edge = (p.orient, p.layer)
        k = None
        for dk in range(0, 400):
            for kk in ((k0 - dk, k0 + dk) if dk else (k0,)):
                t = start + kk * step
                if lo + step <= t <= hi - step and (edge, kk) not in used:
                    k = kk
                    break
            if k is not None:
                break
        if k is None:
            skipped += 1
            continue
        used.add((edge, k))
        t = start + k * step
        if t != v:
            moved += 1
            dist += abs(t - v)
            if along_x:
                p.x = t
            else:
                p.y = t
    log(f"[pins] {moved} I/O pins moved onto their layer's routing track "
        f"(avg {dist / max(1, moved) / d.dbu:.3f} um), {skipped} left as they were")


def build_rows(c2d, s, die):
    """Rows for the contracted core: same site/row height, fewer of them."""
    rows = sorted(c2d.rows, key=lambda r: r.y)
    if not rows:
        sys.exit("no ROWs in input DEF")
    rh = rows[1].y - rows[0].y if len(rows) > 1 else None
    site_w = rows[0].sx
    if not rh:
        sys.exit("need >= 2 rows to infer row height")
    x0 = math.ceil(rows[0].x * s / site_w) * site_w
    y0 = math.ceil(rows[0].y * s / rh) * rh
    core_x1 = (rows[0].x + rows[0].nx * site_w) * s
    core_y1 = (rows[-1].y + rh) * s
    nrows = int((min(core_y1, die[3]) - y0) // rh)
    nsites = int((min(core_x1, die[2]) - x0) // site_w)
    orients = [rows[0].orient, rows[1].orient]
    return [Row(f"ROW_{i}", rows[0].site, x0, y0 + i * rh, orients[i % 2], nsites, 1, site_w, 0)
            for i in range(nrows)], rh, site_w


def legalize(cells, rows, rh, site_w, log, method="abacus"):
    if method == "abacus":
        return legalize_abacus(cells, rows, rh, site_w, log)
    return legalize_tetris(cells, rows, rh, site_w, log)


def legalize_abacus(cells, rows, rh, site_w, log):
    """Abacus (Spindler et al., ISPD'08): cells in x order; each is trial-placed in
    nearby rows, where it may push its row's cell clusters, and goes to the row with
    the least displacement. Positions in whole sites. Returns {name: (x, y, orient)}."""
    nrows = len(rows)
    y0 = rows[0].y
    W = [r.nx for r in rows]                 # row width in sites
    used = [0] * nrows                        # occupied sites per row
    clus = [[] for _ in range(nrows)]         # per row: [x, e, q, w, [(name, off), ...]]
    out, overflow = {}, 0

    def trial(ri, tx, wd):
        """Final x (sites) of a new cell of width wd wanting tx, without changing the row."""
        cl = clus[ri]
        if used[ri] + wd > W[ri]:
            return None
        x = min(max(0, round(tx)), W[ri] - wd)
        k = len(cl) - 1
        if k < 0 or cl[k][0] + cl[k][3] <= x:
            return x
        # merge into the last cluster, then collapse backwards (Abacus) on copies
        e, q, w = cl[k][1] + wd, cl[k][2] + wd * (tx - cl[k][3]), cl[k][3] + wd
        off = cl[k][3]
        while True:
            xc = min(max(0, round(q / e)), W[ri] - w)
            if k > 0 and cl[k - 1][0] + cl[k - 1][3] > xc:
                pe, pq, pw = cl[k - 1][1], cl[k - 1][2], cl[k - 1][3]
                q = pq + q - e * pw
                e += pe
                off += pw
                w += pw
                k -= 1
                continue
            return xc + off

    def commit(ri, name, tx, wd):
        cl = clus[ri]
        used[ri] += wd
        x = min(max(0, round(tx)), W[ri] - wd)
        if not cl or cl[-1][0] + cl[-1][3] <= x:
            cl.append([x, wd, wd * tx, wd, [(name, 0)]])
        else:
            c = cl[-1]
            c[4].append((name, c[3]))
            c[1] += wd
            c[2] += wd * (tx - c[3])
            c[3] += wd
        while True:   # collapse
            c = cl[-1]
            c[0] = min(max(0, round(c[2] / c[1])), W[ri] - c[3])
            if len(cl) > 1 and cl[-2][0] + cl[-2][3] > c[0]:
                p_ = cl[-2]
                p_[4].extend((n, o + p_[3]) for n, o in c[4])
                p_[2] += c[2] - c[1] * p_[3]
                p_[1] += c[1]
                p_[3] += c[3]
                cl.pop()
                continue
            break

    for name, cx, cy, w in sorted(cells, key=lambda c: c[1] - c[3] / 2):
        wd = max(1, int(math.ceil(w / site_w - 1e-9)))
        ty = cy - rh / 2
        r0 = min(nrows - 1, max(0, int(round((ty - y0) / rh))))
        best = None
        for d in range(nrows):
            dy = d * rh
            if best is not None and dy - rh > best[0]:
                break
            for ri in ((r0 - d, r0 + d) if d else (r0,)):
                if not 0 <= ri < nrows:
                    continue
                tx = (cx - w / 2 - rows[ri].x) / site_w
                xs = trial(ri, tx, wd)
                if xs is None:
                    continue
                cost = abs(xs - tx) * site_w + abs(rows[ri].y - ty)
                if best is None or cost < best[0]:
                    best = (cost, ri, tx)
        if best is None:
            overflow += 1
            ri = min(range(nrows), key=lambda i: used[i])
            out[name] = (rows[ri].x + used[ri] * site_w, rows[ri].y, rows[ri].orient)
            continue
        _, ri, tx = best
        commit(ri, name, tx, wd)
    for ri, cl in enumerate(clus):
        r = rows[ri]
        for c in cl:
            for n, o in c[4]:
                out[n] = (r.x + (c[0] + o) * site_w, r.y, r.orient)
    if overflow:
        log(f"[legal] WARNING: {overflow} cells did not fit (tier over-full)")
    legalize.overflow = overflow
    return out


def legalize_tetris(cells, rows, rh, site_w, log):
    """Greedy Tetris legalizer: cells sorted by x, each goes to the row (within
    a growing window) that minimises displacement given that row's frontier.
    cells: list of (name, cx, cy, w) with target centre. Returns {name: (x, y, orient)}."""
    nrows = len(rows)
    frontier = [r.x for r in rows]
    x_end = [r.x + r.nx * r.sx for r in rows]
    y0 = rows[0].y
    out, overflow = {}, 0
    for name, cx, cy, w in sorted(cells, key=lambda c: c[1] - c[3] / 2):
        tx = cx - w / 2
        ty_row = (cy - rh / 2 - y0) / rh
        best = None
        win = 4
        while best is None and win <= 2 * nrows:
            lo = max(0, int(ty_row) - win)
            hi = min(nrows - 1, int(ty_row) + win)
            for ri in range(lo, hi + 1):
                x = max(frontier[ri], rows[ri].x + round((tx - rows[ri].x) / site_w) * site_w)
                if x + w > x_end[ri]:
                    continue
                cost = abs(x - tx) + abs(rows[ri].y - (cy - rh / 2))
                if best is None or cost < best[0]:
                    best = (cost, ri, x)
            win *= 2
        if best is None:  # no room anywhere: pile at end of the emptiest row
            overflow += 1
            ri = min(range(nrows), key=lambda i: frontier[i])
            best = (0, ri, frontier[ri])
        _, ri, x = best
        frontier[ri] = x + w
        out[name] = (x, rows[ri].y, rows[ri].orient)
    if overflow:
        log(f"[legal] WARNING: {overflow} cells did not fit (tier over-full)")
    legalize.overflow = overflow
    return out


def rename_netlist(vin, vout, tier2, cells, suffix):
    """Rename cell types of tier-2 instances in a flat structural Verilog netlist."""
    pat = re.compile(r"^(\s*)([A-Za-z_][\w$]*)(\s+)(\\\S+\s|[A-Za-z_][\w$\[\]\.]*)(\s*\()")
    n = 0
    with open(vin) as f, open(vout, "w") as g:
        for line in f:
            m = pat.match(line)
            if m and m.group(2) in cells and norm(m.group(4)) in tier2:
                line = line[: m.start(2)] + m.group(2) + suffix + line[m.end(2):]
                n += 1
            g.write(line)
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--def", dest="defin", required=True)
    ap.add_argument("--lef", nargs="+", required=True, help="macro LEF(s) for cell sizes")
    ap.add_argument("--verilog", help="optional: flat netlist to rewrite with tier-2 cell names")
    ap.add_argument("--conn", help="connectivity dumped from Innovus (net inst inst ...); used when the DEF has no NETS")
    ap.add_argument("--skip-macro", default=r"TAPCELL|DECAP|FILLER",
                    help="regex of physical-only cells to drop (fillers, taps, decaps)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=0.707)
    ap.add_argument("--bins", type=int, default=0, help="bins per side (0 = ~200 cells/bin)")
    ap.add_argument("--tol", type=float, default=0.05, help="per-bin area imbalance tolerance")
    ap.add_argument("--f2f-pitch", type=float, default=0.0,
                    help="bond pitch (um, LEF units). >0: bond sites per tier = (3D die side / pitch)^2, and the "
                         "bin count is lowered until the bonds needed fit in --bond-util of them")
    ap.add_argument("--bond-layer", default="AP",
                    help="bottom layer of the F2F via (the bond-pad layer, or the top metal without one)")
    ap.add_argument("--bond-via", default="F2F_VIA", help="LEF via of one bond")
    ap.add_argument("--no-plan-bonds", action="store_true",
                    help="do not pre-place bonds (leave their positions to the router)")
    ap.add_argument("--legalizer", choices=("abacus", "tetris"), default="abacus",
                    help="per-tier legalizer (abacus: least total displacement)")
    ap.add_argument("--seeds", type=int, default=3, help="FM runs per configuration (best kept)")
    ap.add_argument("--umax", default="0.6,0.7,0.8",
                    help="bond budget: per-tier utilization limits tried with fine bins before coarsening")
    ap.add_argument("--bond-util", type=float, default=0.6,
                    help="share of the bond sites the partition may use (the router needs slack)")
    ap.add_argument("--max-fanout", type=int, default=64, help="ignore larger nets in FM")
    ap.add_argument("--suffix", default="_T")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--mfg-grid", type=float, default=0.004, help="manufacturing grid in um (tech LEF MANUFACTURINGGRID)")
    a = ap.parse_args()
    a.umax_steps = [float(u) for u in a.umax.split(",") if u.strip()]
    os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out, "tierize.log"), "w")

    def log(msg):
        print(msg)
        logf.write(msg + "\n")

    d = read_def(a.defin)
    sizes = read_macro_sizes(a.lef)
    dbu = d.dbu
    skip = re.compile(a.skip_macro)
    phys = [n for n, c in d.comps.items() if skip.search(c.macro)]
    for n in phys:
        del d.comps[n]
    log(f"[in] dropped {len(phys)} physical-only cells (/{a.skip_macro}/)")
    if a.conn:
        byn = {norm(n): n for n in d.comps}
        d.nets, unk = {}, 0
        for line in open(a.conn):
            t = line.split()
            if len(t) < 2:
                continue
            ins = []
            for i in t[1:]:
                k = norm(i.strip("{}"))
                if k in byn:
                    ins.append((byn[k], ""))
                else:
                    unk += 1
            d.nets[t[0]] = ins
        log(f"[in] connectivity from {a.conn}: {len(d.nets)} nets ({unk} pin refs to unknown insts)")
    if not d.nets:
        sys.exit("no nets: the DEF has no NETS section - pass --conn (conn.txt from the route_post plug)")
    missing = {c.macro for c in d.comps.values() if c.macro not in sizes}
    if missing:
        sys.exit(f"macros missing from LEF: {sorted(missing)[:10]}")
    log(f"[in] {len(d.comps)} cells, {len(d.nets)} nets, die {d.die}, dbu {dbu}")

    # ---- 1. contraction (cell centres)
    cen = {}
    for c in d.comps.values():
        w, h = (v * dbu for v in sizes[c.macro])
        if c.orient in ("E", "W", "FE", "FW"):
            w, h = h, w
        cen[c.name] = ((c.x + w / 2) * a.scale, (c.y + h / 2) * a.scale)
    contract(d, a.scale, max(1, round(a.mfg_grid * dbu)))
    tracks = read_tracks(a.defin)
    if tracks:
        snap_pins_to_tracks(d, tracks, log)
    else:
        log("[pins] WARNING: no TRACKS in the input DEF: I/O pins stay where contraction put them")
    rows, rh, site_w = build_rows(d, a.scale, d.die)

    # ---- 2. bin-based FM
    names = list(d.comps)
    area = {n: sizes[d.comps[n].macro][0] * sizes[d.comps[n].macro][1] for n in names}
    nb0 = a.bins or max(1, int(math.sqrt(len(names) / 200)))
    x0, y0, x1, y1 = d.die
    nets, fm_names = [], []
    skipped = 0
    for nn, conns in d.nets.items():
        cs = list({i for i, _ in conns if i != "PIN" and i in d.comps})
        if len(cs) > a.max_fanout:
            skipped += 1
            continue
        nets.append(cs)
        fm_names.append(nn)
    # I/O pins stay on tier 1: a net from a pin to any tier-2 cell needs a bond too
    io_nets = {norm(p.net) for p in d.pins.values() if p.net and p.use not in ("POWER", "GROUND")}
    sites = 0
    if a.f2f_pitch > 0:
        side_um = ((x1 - x0) / dbu, (y1 - y0) / dbu)   # die is already contracted
        sites = int(side_um[0] // a.f2f_pitch) * int(side_um[1] // a.f2f_pitch)
        log(f"[bond] pitch {a.f2f_pitch} um on a {side_um[0]:.1f} x {side_um[1]:.1f} um tier: {sites} sites, "
            f"partition may use {a.bond_util:.0%} = {int(a.bond_util * sites)}")

    # per-tier row area as a share of the die (for bin capacities in budget mode)
    die_um2 = (x1 - x0) * (y1 - y0) / dbu / dbu
    core_frac = (len(rows) * rows[0].nx * site_w * rh / dbu / dbu) / die_um2 if rows else 1.0
    # I/O anchor: a zero-area cell fixed on tier 1 on every net that has an I/O pin,
    # so FM pays for I/O nets that reach tier 2 (each needs a bond)
    IO = "__io_anchor__"
    io_fm_nets = [n + [IO] if norm(nn) in io_nets else n for nn, n in zip(fm_names, nets)]

    def partition(nb, umax=None):
        bw, bh = (x1 - x0) / nb, (y1 - y0) / nb
        bin_of = {n: (min(nb - 1, int((cen[n][0] - x0) // bw)), min(nb - 1, int((cen[n][1] - y0) // bh)))
                  for n in names}
        bin_of[IO] = "io"
        cap = None
        if umax is not None:
            bcap = umax * core_frac * (bw / dbu) * (bh / dbu)
            cap = {b: bcap for b in set(bin_of.values())}
        mode = "50/50 balance" if umax is None else f"per-tier util <= {umax:.0%}"
        log(f"[fm] {nb}x{nb} bins, {mode}, {len(nets)} nets ({skipped} above fanout {a.max_fanout} ignored)")
        ar = dict(area); ar[IO] = 0.0
        sd, cut, io = None, None, None
        for k in range(a.seeds):   # FM is greedy: keep the best of a few seeds
            s1 = BinFM(names + [IO], ar, bin_of, io_fm_nets, tol=a.tol, seed=a.seed + k,
                       cap=cap, fixed={IO: 0}).run(log=lambda m: None)
            s1.pop(IO, None)
            c1 = sum(1 for conns in d.nets.values() if len({s1[i] for i, _ in conns if i in s1}) == 2)
            i1 = sum(1 for nn, conns in d.nets.items()
                     if norm(nn) in io_nets and any(s1.get(i) == 1 for i, _ in conns))
            if sd is None or c1 + i1 < cut + io:
                sd, cut, io = s1, c1, i1
        # fullest bin per tier, as row utilization
        load = {}
        for n in names:
            k = (bin_of[n], sd[n])
            load[k] = load.get(k, 0.0) + area[n]
        peak = max(load.values()) / (core_frac * (bw / dbu) * (bh / dbu)) if load else 0.0
        return sd, cut, io, peak

    # Preference order (best wirelength first): fine bins balanced; fine bins with a
    # looser per-tier utilization limit (fewer cut nets, cells stay local); then
    # coarser bins (cells move further). Stop at the first that fits the bond budget.
    tries = [(nb0, None)]
    if sites:
        tries += [(nb0, u) for u in a.umax_steps]
        nb = nb0
        while nb > 1:
            nb = max(1, nb // 2)
            tries.append((nb, a.umax_steps[-1] if a.umax_steps else None))
    def overflow_of(sd):
        ovf = 0
        for t in (0, 1):
            legalize([(n, cen[n][0], cen[n][1], round(sizes[d.comps[n].macro][0] * dbu))
                      for n in names if sd[n] == t], rows, rh, site_w, lambda m: None, a.legalizer)
            ovf += legalize.overflow
        return ovf

    best, best_any = None, None   # best = fewest bonds among partitions that legalize
    for nb, um in tries:
        side, cut_all, io_cross, peak = partition(nb, um)
        bonds = cut_all + io_cross
        ovf = overflow_of(side)
        log(f"[fm] {nb}x{nb} bins"
            + ("" if um is None else f", util <= {um:.0%}")
            + f": cut {cut_all} + I/O nets to tier 2 {io_cross} = {bonds} bonds"
            + (f" ({100.0 * bonds / sites:.0f}% of {sites} sites)" if sites else "")
            + f", fullest bin-tier {peak:.0%}"
            + (f", {ovf} cells would not legalize (rejected)" if ovf else ""))
        cand = (side, cut_all, io_cross, bonds, nb, um)
        if best_any is None or bonds < best_any[3]:
            best_any = cand
        if ovf:
            continue
        if best is None or bonds < best[3]:
            best = cand
        if not sites or bonds <= a.bond_util * sites:
            best = cand
            break
    if best is None:
        log("[fm] WARNING: no partition legalizes cleanly; using the one with fewest bonds")
        best = best_any
    side, cut_all, io_cross, bonds, nb, um = best
    if sites and bonds > a.bond_util * sites:
        log(f"[bond] WARNING: even {nb}x{nb} bins need {bonds} bonds > {int(a.bond_util * sites)} usable of "
            f"{sites} sites: the pitch is too coarse for this design; routing will likely fail")
    t_area = [sum(area[n] for n in names if side[n] == t) for t in (0, 1)]
    log(f"[fm] chosen {nb}x{nb} bins" + ("" if um is None else f", per-tier util <= {um:.0%}") + f": final cut (all nets) = {cut_all} (+{io_cross} I/O) -> lower bound on 3D vias")
    log(f"[fm] tier area um^2: T1 {t_area[0]:.1f}  T2 {t_area[1]:.1f}")

    # ---- 3. per-tier legalization
    core_area = len(rows) * rows[0].nx * site_w * rh / dbu / dbu
    log(f"[legal] 3D core {core_area:.1f} um^2/tier, util T1 {t_area[0]/core_area:.2f} T2 {t_area[1]/core_area:.2f}")
    disp = {}
    for t in (0, 1):
        cl = []
        for n in names:
            if side[n] != t:
                continue
            cl.append((n, cen[n][0], cen[n][1], round(sizes[d.comps[n].macro][0] * dbu)))
        pl = legalize(cl, rows, rh, site_w, log, a.legalizer)
        tot = 0.0
        for n, (x, y, o) in pl.items():
            c = d.comps[n]
            w = sizes[c.macro][0] * dbu
            dx = (x + w / 2 - cen[n][0]) / dbu
            dy = (y + rh / 2 - cen[n][1]) / dbu
            disp[n] = (dx, dy)
            tot += abs(dx) + abs(dy)
            c.x, c.y, c.orient, c.status = x, y, o, "FIXED"
            if t == 1:
                c.macro = c.macro + a.suffix
        log(f"[legal] tier {t+1}: {len(pl)} cells, avg displacement {tot/max(1,len(pl)):.3f} um")

    # ---- 4. bond planning: one bond per 3D net on the site grid, nearest free site
    # to the net's pins. Written as FIXED F2F vias, so the router cannot overlap
    # bonds or crowd them (it routes each tier to its net's bond).
    routes = {}
    if a.f2f_pitch > 0 and not a.no_plan_bonds:
        P = round(a.f2f_pitch * dbu)
        h = P // 2
        # site centres on the absolute grid (AP tracks: pitch P, offset P/2), inside the die
        i0, i1 = math.ceil((x0 - h) / P + 1e-9), math.floor((x1 - h - P / 2) / P)
        j0, j1 = math.ceil((y0 - h) / P + 1e-9), math.floor((y1 - h - P / 2) / P)
        def base_macro(m):
            return m[:-len(a.suffix)] if a.suffix and m.endswith(a.suffix) else m
        ccen = {n: (d.comps[n].x + sizes[base_macro(d.comps[n].macro)][0] * dbu / 2,
                    d.comps[n].y + rh / 2) for n in names}
        pin_at = {}
        for p in d.pins.values():
            if p.net and p.use not in ("POWER", "GROUND") and p.x is not None:
                pin_at.setdefault(norm(p.net), (p.x, p.y))
        todo = []
        for nn, conns in d.nets.items():
            cs = [i for i, _ in conns if i in side]
            if not cs:
                continue
            tiers = {side[i] for i in cs}
            io = norm(nn) in io_nets and 1 in tiers
            if len(tiers) < 2 and not io:
                continue
            pts = [ccen[i] for i in cs] + ([pin_at[norm(nn)]] if io and norm(nn) in pin_at else [])
            xs, ys = sorted(q[0] for q in pts), sorted(q[1] for q in pts)
            tx, ty = xs[len(xs) // 2], ys[len(ys) // 2]          # Manhattan-optimal point
            todo.append(((xs[-1] - xs[0]) + (ys[-1] - ys[0]), nn, tx, ty, (xs[0], xs[-1], ys[0], ys[-1])))
        todo.sort()   # small nets first: they lose the most from a distant bond
        # cost of a site = extra wire it forces: Manhattan distance from the site to the
        # net's bounding box (0 inside it, where the bond costs no wire), then closeness
        # to the median point as a tie-break
        used, detour, dist = set(), 0.0, 0.0
        nI, nJ = i1 - i0 + 1, j1 - j0 + 1
        for _, nn, tx, ty, (bx0, bx1, by0, by1) in todo:
            gi = min(i1, max(i0, round((tx - h) / P)))
            gj = min(j1, max(j0, round((ty - h) / P)))
            pick, stop = None, None
            for r in range(0, max(nI, nJ) + 1):
                if stop is not None and r > stop:
                    break
                for di in range(-r, r + 1):
                    for dj in range(-r, r + 1):
                        if max(abs(di), abs(dj)) != r:
                            continue
                        i, j = gi + di, gj + dj
                        if not (i0 <= i <= i1 and j0 <= j <= j1) or (i, j) in used:
                            continue
                        sx, sy = h + i * P, h + j * P
                        out_bb = max(0, bx0 - sx, sx - bx1) + max(0, by0 - sy, sy - by1)
                        cand = (out_bb, abs(sx - tx) + abs(sy - ty), i, j)
                        if pick is None or cand < pick:
                            pick = cand
                if pick is not None and stop is None:
                    # a site one ring further out may still sit inside the bounding box
                    stop = r + 1 + int(pick[0] // P)
            if pick is None:
                log(f"[bond] WARNING: no free site left for {nn}: {len(todo) - len(routes)} nets unplanned")
                break
            ob, dd, i, j = pick
            used.add((i, j))
            detour += ob
            dist += dd
            routes[nn] = [(a.bond_layer, h + i * P, h + j * P, a.bond_via)]
        nr = max(1, len(routes))
        log(f"[bond] planned {len(routes)} bonds on {nI * nJ} sites ({100.0 * len(routes) / max(1, nI * nJ):.0f}%): "
            f"avg {detour / nr / dbu:.2f} um outside the net's bounding box (extra wire), "
            f"{dist / nr / dbu:.2f} um from its median point")
        with open(os.path.join(a.out, "bonds.txt"), "w") as f:
            for nn, segs in routes.items():
                f.write(f"{nn} {segs[0][1] / dbu} {segs[0][2] / dbu}\n")

    d.rows = rows
    for p in d.pins.values():
        p.status = "FIXED"
    write_def(d, os.path.join(a.out, "3d.def"), routes=routes)
    tier2 = {norm(n) for n in names if side[n] == 1}
    # tier-2 cell swap for Innovus (works for hierarchical netlists too)
    with open(os.path.join(a.out, "tier2_swap.tcl"), "w") as f:
        f.write("catch {set_db eco_batch_mode true}\n")
        for n in names:
            if side[n] == 1:
                f.write("eco_update_cell -insts {%s} -cells %s\n" % (norm(n), d.comps[n].macro))
        f.write("catch {set_db eco_batch_mode false}\n")
    log(f"[out] tier2_swap.tcl: {len(tier2)} tier-2 cells to swap to *{a.suffix}")
    if a.verilog:
        k = rename_netlist(a.verilog, os.path.join(a.out, "3d.v"), tier2, set(sizes), a.suffix)
        log(f"[out] renamed {k} tier-2 instances in netlist (expected {len(tier2)})")
        if k != len(tier2):
            log("[out] note: count mismatch (hierarchical or escaped names) - use tier2_swap.tcl instead")
    with open(os.path.join(a.out, "tiers.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["inst", "tier", "dx_um", "dy_um"])
        for n in names:
            w.writerow([n, side[n] + 1, f"{disp[n][0]:.4f}", f"{disp[n][1]:.4f}"])
    with open(os.path.join(a.out, "cutnets.txt"), "w") as f:
        for nn, conns in d.nets.items():
            if len({side[i] for i, _ in conns if i in side}) == 2:
                f.write(nn + "\n")


if __name__ == "__main__":
    main()
