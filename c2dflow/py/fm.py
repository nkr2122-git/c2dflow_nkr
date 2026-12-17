"""Bin-based Fiduccia-Mattheyses two-way partitioning (Compact-2D step 4).

Global min-cut over the whole netlist, with an area-balance constraint in
every placement bin, so each bin ends up with ~half its cell area per tier.

Bond budget mode (cap=): instead of ~50/50, a bin may put up to cap[b] cell area
on either tier (a per-tier utilization limit). That keeps the bins fine (cells stay
where C2D placed them) while cutting far fewer nets when bond sites are scarce.
fixed= pins cells to a tier (e.g. an I/O anchor on tier 1, area 0).
"""
import random
from collections import defaultdict


class BinFM:
    def __init__(self, cells, area, bin_of, nets, tol=0.05, seed=1, cap=None, fixed=None):
        """cells: list of ids; area: {id: a}; bin_of: {id: bin}; nets: list of lists of ids.
        cap: {bin: max cell area per tier} (None = ~50/50 balance); fixed: {id: side}."""
        self.cap = cap
        self.fixed = dict(fixed or {})
        self.cells = cells
        self.area = area
        self.bin_of = bin_of
        self.nets = [n for n in nets if len(n) >= 2]
        self.cell_nets = defaultdict(list)
        for ni, n in enumerate(self.nets):
            for c in n:
                self.cell_nets[c].append(ni)
        self.tol = tol
        self.rng = random.Random(seed)
        self.bin_total = defaultdict(float)
        self.bin_max = defaultdict(float)
        for c in cells:
            b = bin_of[c]
            self.bin_total[b] += area[c]
            self.bin_max[b] = max(self.bin_max[b], area[c])
        self.side = {}
        self.bin_area = defaultdict(lambda: [0.0, 0.0])

    # -- initial solution: per bin, largest-first greedy onto the lighter tier
    def init(self):
        by_bin = defaultdict(list)
        for c in self.cells:
            by_bin[self.bin_of[c]].append(c)
        for c, s in self.fixed.items():
            self.side[c] = s
            self.bin_area[self.bin_of[c]][s] += self.area[c]
        for b, cs in by_bin.items():
            cs = [c for c in cs if c not in self.fixed]
            self.rng.shuffle(cs)
            cs.sort(key=lambda c: -self.area[c])
            for c in cs:
                s = 0 if self.bin_area[b][0] <= self.bin_area[b][1] else 1
                self.side[c] = s
                self.bin_area[b][s] += self.area[c]

    def cut(self):
        return sum(1 for n in self.nets if len({self.side[c] for c in n}) == 2)

    def _limit(self, b):
        t = self.bin_total[b]
        bal = 0.5 * t + max(self.tol * t, self.bin_max[b])
        if self.cap is None:
            return bal
        return max(bal, self.cap.get(b, bal))

    def _pass(self):
        nets, side = self.nets, self.side
        cnt = [[0, 0] for _ in nets]
        for ni, n in enumerate(nets):
            for c in n:
                cnt[ni][side[c]] += 1
        gain = {}
        for c in self.cells:
            g, f = 0, side[c]
            for ni in self.cell_nets[c]:
                if cnt[ni][f] == 1:
                    g += 1
                if cnt[ni][1 - f] == 0:
                    g -= 1
            gain[c] = g
        buckets = defaultdict(set)
        for c, g in gain.items():
            if c not in self.fixed:
                buckets[g].add(c)
        locked = set(self.fixed)
        moves, cur, best, best_i = [], 0, 0, 0

        def bump(v, dg):
            buckets[gain[v]].discard(v)
            gain[v] += dg
            buckets[gain[v]].add(v)

        while True:
            pick = None
            for g in sorted((g for g, s in buckets.items() if s), reverse=True):
                for c in buckets[g]:
                    b, t = self.bin_of[c], 1 - side[c]
                    if self.bin_area[b][t] + self.area[c] <= self._limit(b):
                        pick = c
                        break
                if pick is not None:
                    break
            if pick is None:
                break
            c = pick
            f, t = side[c], 1 - side[c]
            g = gain[c]
            buckets[g].discard(c)
            locked.add(c)
            for ni in self.cell_nets[c]:
                n = nets[ni]
                if cnt[ni][t] == 0:
                    for v in n:
                        if v not in locked:
                            bump(v, +1)
                elif cnt[ni][t] == 1:
                    for v in n:
                        if v not in locked and side[v] == t:
                            bump(v, -1)
                cnt[ni][f] -= 1
                cnt[ni][t] += 1
                if cnt[ni][f] == 0:
                    for v in n:
                        if v not in locked:
                            bump(v, -1)
                elif cnt[ni][f] == 1:
                    for v in n:
                        if v not in locked and side[v] == f:
                            bump(v, +1)
            side[c] = t
            b = self.bin_of[c]
            self.bin_area[b][f] -= self.area[c]
            self.bin_area[b][t] += self.area[c]
            cur += g
            moves.append(c)
            if cur > best:
                best, best_i = cur, len(moves)
        # roll back moves after the best prefix
        for c in moves[best_i:]:
            f = side[c]
            side[c] = 1 - f
            b = self.bin_of[c]
            self.bin_area[b][f] -= self.area[c]
            self.bin_area[b][1 - f] += self.area[c]
        return best

    def run(self, max_passes=8, log=print):
        self.init()
        log(f"[fm] initial cut = {self.cut()}")
        for p in range(max_passes):
            g = self._pass()
            log(f"[fm] pass {p + 1}: gain {g}, cut = {self.cut()}")
            if g <= 0:
                break
        return self.side
