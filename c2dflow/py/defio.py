"""Minimal DEF / LEF readers and a DEF writer, enough for the Compact-2D flow.

Handles what Innovus writes with `defOut -floorplan -netlist`: UNITS, DIEAREA,
ROW, COMPONENTS, PINS, NETS. Routing, SPECIALNETS, VIAS etc. are ignored.
"""
import re


# ----------------------------------------------------------------------------- LEF
def read_macro_sizes(lef_paths):
    """Return {macro: (width_um, height_um)} from one or more macro LEFs."""
    sizes = {}
    for p in lef_paths:
        cur = None
        with open(p) as f:
            for line in f:
                t = line.split()
                if not t:
                    continue
                if t[0] == "MACRO" and len(t) > 1:
                    cur = t[1]
                elif cur and t[0] == "SIZE":
                    sizes[cur] = (float(t[1]), float(t[3]))
                elif cur and t[0] == "END" and len(t) > 1 and t[1] == cur:
                    cur = None
    return sizes


# ----------------------------------------------------------------------------- DEF
# Plain classes (no dataclasses) so this runs on the EE machines' Python 3.6.
class Comp:
    def __init__(self, name, macro, x=0, y=0, orient="N", status="PLACED"):
        self.name, self.macro, self.x, self.y = name, macro, x, y
        self.orient, self.status = orient, status


class Pin:
    def __init__(self, name, net, direction="", use="", layer="", rect=(),
                 x=0, y=0, orient="N", status="PLACED"):
        self.name, self.net, self.direction, self.use = name, net, direction, use
        self.layer, self.rect, self.x, self.y = layer, rect, x, y
        self.orient, self.status = orient, status


class Row:
    def __init__(self, name, site, x, y, orient, nx, ny, sx, sy):
        self.name, self.site, self.x, self.y, self.orient = name, site, x, y, orient
        self.nx, self.ny, self.sx, self.sy = nx, ny, sx, sy


class Design:
    def __init__(self):
        self.name = ""
        self.dbu = 1000
        self.die = (0, 0, 0, 0)
        self.rows = []
        self.comps = {}
        self.pins = {}
        self.nets = {}  # net -> list of (inst|'PIN', pin)


def _statements(text):
    text = text.replace(";", " ; ")
    toks = text.split()
    cur = []
    for t in toks:
        if t == ";":
            if cur:
                yield cur
            cur = []
        else:
            cur.append(t)
    if cur:
        yield cur


def read_def(path):
    d = Design()
    with open(path) as f:
        text = f.read()
    # drop comments
    text = re.sub(r"(?m)^\s*#.*$", "", text)

    def section(name):
        m = re.search(r"(?ms)^\s*%s\s+\d+\s*;(.*?)^\s*END\s+%s\b" % (name, name), text)
        return m.group(1) if m else ""

    m = re.search(r"(?m)^\s*DESIGN\s+(\S+)", text)
    d.name = m.group(1) if m else "top"
    m = re.search(r"UNITS\s+DISTANCE\s+MICRONS\s+(\d+)", text)
    d.dbu = int(m.group(1)) if m else 1000
    m = re.search(r"DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", text)
    if m:
        d.die = tuple(int(v) for v in m.groups())
    for m in re.finditer(
        r"(?m)^\s*ROW\s+(\S+)\s+(\S+)\s+(-?\d+)\s+(-?\d+)\s+(\S+)\s+DO\s+(\d+)\s+BY\s+(\d+)"
        r"(?:\s+STEP\s+(\d+)\s+(\d+))?",
        text,
    ):
        g = m.groups()
        d.rows.append(Row(g[0], g[1], int(g[2]), int(g[3]), g[4], int(g[5]), int(g[6]),
                          int(g[7] or 0), int(g[8] or 0)))

    for st in _statements(section("COMPONENTS")):
        if st[0] != "-":
            continue
        c = Comp(st[1], st[2])
        for i, t in enumerate(st):
            if t in ("PLACED", "FIXED", "COVER") and i + 4 < len(st):
                c.status, c.x, c.y, c.orient = t, int(st[i + 2]), int(st[i + 3]), st[i + 5]
        d.comps[c.name] = c

    for st in _statements(section("PINS")):
        if st[0] != "-":
            continue
        p = Pin(st[1], "")
        i = 2
        while i < len(st):
            t = st[i]
            if t == "NET":
                p.net = st[i + 1]
            elif t == "DIRECTION":
                p.direction = st[i + 1]
            elif t == "USE":
                p.use = st[i + 1]
            elif t == "LAYER" and not p.layer:
                p.layer = st[i + 1]
                j = i + 2
                if st[j] == "MASK":
                    j += 2
                p.rect = (int(st[j + 1]), int(st[j + 2]), int(st[j + 5]), int(st[j + 6]))
            elif t in ("PLACED", "FIXED", "COVER") and p.status == "PLACED" and not p.x:
                p.status, p.x, p.y, p.orient = t, int(st[i + 2]), int(st[i + 3]), st[i + 5]
            i += 1
        d.pins[p.name] = p

    for st in _statements(section("NETS")):
        if st[0] != "-":
            continue
        name = st[1]
        conns = []
        i = 2
        while i < len(st) and st[i] != "+":
            if st[i] == "(":
                conns.append((st[i + 1], st[i + 2]))
                i += 4
            else:
                i += 1
        d.nets[name] = conns
    return d


def write_def(d, path, sizes=None, with_nets=False, routes=None):
    """routes: {net: [(layer, x, y, via), ...]} written as FIXED via-only wiring
    (DEF allows a NETS entry without connections; the reader adds it to the existing net)."""
    with open(path, "w") as f:
        w = f.write
        w('VERSION 5.8 ;\nDIVIDERCHAR "/" ;\nBUSBITCHARS "[]" ;\n')
        w(f"DESIGN {d.name} ;\nUNITS DISTANCE MICRONS {d.dbu} ;\n\n")
        x0, y0, x1, y1 = d.die
        w(f"DIEAREA ( {x0} {y0} ) ( {x1} {y1} ) ;\n\n")
        for r in d.rows:
            w(f"ROW {r.name} {r.site} {r.x} {r.y} {r.orient} DO {r.nx} BY {r.ny} STEP {r.sx} {r.sy} ;\n")
        w(f"\nCOMPONENTS {len(d.comps)} ;\n")
        for c in d.comps.values():
            w(f"- {c.name} {c.macro} + {c.status} ( {c.x} {c.y} ) {c.orient} ;\n")
        w("END COMPONENTS\n\n")
        w(f"PINS {len(d.pins)} ;\n")
        for p in d.pins.values():
            s = f"- {p.name} + NET {p.net}"
            if p.direction:
                s += f" + DIRECTION {p.direction}"
            if p.use:
                s += f" + USE {p.use}"
            if p.layer:
                a, b, c_, e = p.rect
                s += f"\n  + LAYER {p.layer} ( {a} {b} ) ( {c_} {e} )"
                s += f"\n  + {p.status} ( {p.x} {p.y} ) {p.orient}"
            w(s + " ;\n")
        w("END PINS\n\n")
        if with_nets:
            w(f"NETS {len(d.nets)} ;\n")
            for n, conns in d.nets.items():
                w(f"- {n} " + " ".join(f"( {a} {b} )" for a, b in conns) + " ;\n")
            w("END NETS\n\n")
        elif routes:
            w(f"NETS {len(routes)} ;\n")
            for n, segs in routes.items():
                body = "\n    NEW ".join(f"{L} ( {x} {y} ) {v}" for L, x, y, v in segs)
                w(f"- {n}\n  + FIXED {body} ;\n")
            w("END NETS\n\n")
        w("END DESIGN\n")
