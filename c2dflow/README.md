# c2dflow: Compact-2D F2F 3D flow on cu-adam-flow — SkewedCorners

The 2D and Compact-2D (C2D) runs are ordinary **cu-adam-flow** runs. Everything that differs from a stock ADAM run is applied through ADAM's own **plug files**. The 3D part is an extra stage, `pnr3d/`, written in the same style as ADAM's `pnr/`: a Makefile, numbered scripts, `_pre`/`_post` plugs, snapshots and the same metric table.

> cu-adam-flow is Columbia-internal. `pnr3d/` and the generated run directories are derived from it, so keep this repo (and `runs/`) private.

```
                  cu-adam-flow (unchanged)                          c2dflow
RTL ─ syn ─┬─ 2D run : import ─ floorplan ─ place ─ cts ─ route      plugs: RC scale 1.0
           │                                                   └─ route_post: export
           └─ C2D run: (same netlist) ... ─ route                    plugs: RC scale 0.707
                                             └─ route_post: export ─▶ pnr3d/
   pnr3d: tier ─ lef3d ─ import ─ route ─ whatif
          (Python) (Python) (Innovus, ADAM-style scripts, snapshots, metrics)
   run_compare (WL_3D/WL_C2D vs 0.707) ─ run_f2frc (bond R vs C) ─ run_report (summary.csv)
```

## Layout

```
c2dflow/
├── Makefile             top level: setup, run_2d, run_c2d, run_3d, run_compare, run_f2frc, run_report
├── c2d_config.mk        THE settings file (RC scale/mode, F2F bond, FM, PDK views, paths)
├── scripts/setup_run.sh builds runs/<design>/{2d,c2d} from your ADAM checkouts, installs plugs
├── scripts/use_design.sh  puts ../designs/<NAME> into a cu-adam-flow checkout's input/ (run from that checkout)
├── plugs/
│   ├── c2d_procs.tcl    shared Tcl procs (RC setup, exports, 3D measurements, what-if)
│   └── innovus/         import_pre/post, place_pre, cts_pre, route_pre/post → <run>/input/plugs/innovus/<TOP>.<plug>.tcl
├── pnr3d/               the 3D stage, copied into runs/<design>/c2d/pnr3d
│   ├── Makefile         tier, lef3d, import, route, whatif, metrics  (+ -cont targets)
│   ├── scripts/         1_import.tcl 2_route.tcl 3_whatif.tcl mmmc3d.tcl power_route_3d.tcl
│   └── work/            run_innovus.tcsh, clean_innovus.tcsh (as ADAM)
├── py/                  tierize, fm, defio, make3d_lef, dup_liberty, f2f_spef, f2f_rc, rc_compare, collect
├── tech/rc_asap7.json   RC for the course tech LEF, which has none
└── tests/               selftest.sh (Python, synthetic design), setup_test.sh (setup against ADAM checkouts)
```

A run directory is an ADAM run directory: `runs/<design>/2d` and `runs/<design>/c2d` are copies of your `cu-adam-flow` checkout (without results or `.git`). Each has `input/` copied from your `cu-adam-designs` checkout on the design's branch. ADAM's scripts are never edited.

## Flow template layout (what the team uses)

`scripts/make_bundle.sh <cu-adam-flow> <Flow>` builds a **Flow template**: a cu-adam-flow checkout with this c2dflow folder inside (`Flow/c2dflow`), an empty `input/`, and two scripts on top. Per design:

```bash
cd Flow && ./new_design.sh AES     # ../Flow_AES = Flow + ../Designs/AES in input/
cd ../Flow_AES && ./run_flow.sh setup syn && ./run_flow.sh 2d c2d 3d results
```
Runs land in `Flow_AES/runs/{2d,c2d}`, logs in `Flow_AES/runs/logs`, the table in `Flow_AES/runs/summary.csv`. See `bundle/README.md`.

## Switching designs

Keep each design as an ADAM design folder (`project_setup.tcl`, `RTL/`, `SDC/<top>.sdc`, `SDC/user_timing_derating.tcl`, `metrics/metrics_filter.txt`) under one `designs/` folder next to your cu-adam-flow checkout. Then, from the checkout:

```bash
cd ~/cu-adam-flow
~/c2dflow/scripts/use_design.sh AES          # checks the design, copies ../designs/AES into input/
```

It checks the files `project_setup.tcl` lists, moves the old `input/` and any earlier results aside (`input.<old>.<time>`, `old_runs/`) so nothing is lost and `make` starts from synthesis, fixes Windows line endings, and prints the next commands.

## Run everything with one command

```bash
~/c2dflow/scripts/run_flow.sh AES                  # input, setup, syn, 2d, c2d, 3d, results
~/c2dflow/scripts/run_flow.sh AES input setup syn  # stop after synthesis to check the clock
~/c2dflow/scripts/run_flow.sh AES 2d c2d 3d results
```
`run_flow.sh` finds cu-adam-flow (`$ADAM_FLOW`, else `../cu-adam-flow` next to c2dflow, else `~/cu-adam-flow`) and the design (`$DESIGNS/<DESIGN>`, else `../Designs/<DESIGN>` or `../designs/<DESIGN>` next to c2dflow or cu-adam-flow), sources `set_paths.sh`, runs `use_design.sh`, then the make targets below, checking each stage's outputs and printing the `### C2D` lines and warnings from the Innovus logs. It asks before place & route after showing the synthesis slack (`YES=1` skips the question). Logs: `runs/<design>/logs/`.

## Run

```bash
source ~/cu-adam-flow/set_paths.sh           # tools + PDK_DIGITAL, as for any ADAM run
cd c2dflow
vi c2d_config.mk                             # ADAM_FLOW, ADAM_DESIGN, DESIGN; RC_MODE; F2F_*
make setup                                   # runs/<design>/{2d,c2d}, tech LEF with RC
make run_2d                                  # ADAM run_pnr (syn → route), RC scale 1.0
make run_c2d                                 # ADAM run_pnr, RC scale 0.707, reusing the 2D synthesis
make run_3d                                  # pnr3d: tier, lef3d, import, route (+ whatif)
make run_compare run_f2frc run_report        # results under runs/<design>/
```

Single steps: `make run_3d-tier`, `make run_3d-route`, and so on. Inside a run directory, ADAM's own targets work as usual (`cd runs/salsa20/c2d && make run_pnr-route-cont`, `cd pnr3d && make route-cont`). After editing `c2d_config.mk`, run `make settings` to refresh the plugs and settings in existing run directories. Settings can also be overridden for one call: `make run_c2d RC_SCALE=0.8`.

Without Cadence: `tests/selftest.sh` checks the Python stages, and `tests/setup_test.sh ~/cu-adam-flow ~/cu-adam-designs` checks `make setup` and the `tier`/`lef3d` steps against your real ADAM checkouts.

## What the plugs do (2D and C2D runs)

| Plug | When | What |
|---|---|---|
| `<TOP>.import_pre.tcl` | before ADAM reads the LEFs | `RC_MODE=lef`: replaces the course tech LEF in `gn::LEFLIB` with `runs/<design>/tech/tech_2d_rc.lef` (same LEF, RC filled from `tech/rc_asap7.json`) |
| `<TOP>.import_post.tcl` | after `init_design` | `RC_MODE=lef`: creates `RC_{BEST,TYP,WORST}_LEF` corners (no QRC) and moves ADAM's `dc_min/typ/max` onto them. `RC_MODE=qrc`: keeps ADAM's QRC corners. Either way, every R, C and coupling C is scaled by 1.0 (2D) or `RC_SCALE` (C2D). Writes `pnr/report/c2d_rc_corners.rpt` |
| `<TOP>.{place,cts,route}_pre.tcl` | start of each later step (new Innovus session from the previous database) | checks that `dc_typ` still uses the LEF RC corner and redoes the RC setup if not; prints the corner in the step log |
| `<TOP>.route_post.tcl` | end of route, before ADAM's snapshot | read-only export to `pnr/output/c2d_export/`: `<TOP>.route.{v,def,sdc}`, `conn.txt`, `netlen.txt`, `layer_wl.txt` |

If the design branch already has a plug with the same name, setup keeps it as `<TOP>.<plug>.design.tcl` and the c2dflow plug sources it first.

With `SHARE_SYN=1` (default), the C2D run copies the 2D run's `syn/output` and stamp instead of re-synthesizing, so both runs start from the same netlist (Compact-2D changes only wire RC). Because the netlist and `vars(fp,density)` are the same, ADAM's floorplan gives both runs the same die.

## The 3D stage (`runs/<design>/c2d/pnr3d`)

| Step | What | Matches ADAM in |
|---|---|---|
| `tier` | `tierize.py` on the exported C2D DEF: contraction ×0.707, bin-based FM, per-tier legalization. Fillers/taps/decaps dropped | — |
| `lef3d` | `make3d_lef.py`: stack M1..M7 \| F2F \| M7_T..M1_T with RC and the F2F bond; `dup_liberty.py`: `_T` copies of the SS, TT and FF libraries | — |
| `import` | `1_import.tcl`: 3D LEFs, `mmmc3d.tcl`, the routed C2D netlist, tier-2 swap, `3d.def` (all cells fixed), PG connect, ADAM's power grid on **both** tiers (`PG3D=1`) | global settings, MMMC corners and views (SS/TT/FF + derating), PG nets, power grid |
| `route` | `2_route.tcl`: route on M2..M7 \| M7_T..M2_T, timing, optional sizing (`POST_OPT=1`), SI-aware timing settings, via optimization, DRC repair, final timing, then the 3D measurements | ADAM `5_route.tcl` routing settings, via opt, DRC fix, report names, `snapshot` + `metrics.csv` |
| `whatif` | `3_whatif.tcl`: bond +C / +R / +RC re-timing (no snapshot) | — |

3D outputs are in `pnr3d/output/`: `tier/`, `lef3d/`, `libT/`, and `3d/` (`netlen.txt`, `f2f_nets.txt`, `layer_wl.txt`, `summary.txt`, the routed DEF) and `whatif/`. ADAM-style reports and metrics go to `pnr3d/report/` and `pnr3d/metrics/metrics.csv`, which has the same `route.*` columns as the 2D and C2D runs.

**Where 3D differs from ADAM's route, and why:** the tiers share one footprint, so cells overlap and stay fixed. That rules out ADAM's three post-route optimization rounds (they move, add and delete cells) and its fillers. `run_report` therefore compares power using `postRoute.power.rpt`, which ADAM writes **before** adding fillers and decaps, for all three runs.

## Results

`make run_report` → `runs/<design>/summary.csv` with, for 2D, C2D and 3D: ADAM's `route.*` timing, wirelength, area, density and instances, pre-filler power, and the 3D F2F numbers, each with % against 2D. `make run_compare` → `runs/<design>/compare/` (per-net WL_3D / WL_C2D against 0.707). `make run_f2frc` → `runs/<design>/f2f/` (bond R vs C).

## F2F realities

1. **Bond area.** `F2F_PAD` is the square pad each bond takes on M7 and M7_T. `F2F_PITCH` is the minimum bond pitch. `lef3d` prints how many M7 tracks a pad blocks. `3d/summary.txt` gets the pad area as a % of each tier's M7 and the % of bond sites used. To sweep `F2F_PAD`: `make settings`, delete `pnr3d/make/lef3d`, then `make run_3d`.
2. **Bond R and C.** `F2F_RES` is in the LEF, so extraction includes it. `F2F_CAP` cannot be (LEF has no via capacitance), so `whatif` adds it to the SPEF with `py/f2f_spef.py` and re-times: `whatif/timing_{base,C,R,RC}/`, `whatif/power_*.rpt`. `run_f2frc` adds the per-net Elmore estimate. Check in `pnr3d/work/whatif.log` that the `probe C` cap is above `base`; if not, the SPEF was not used for timing.

## Check on the first run (the Tcl has not been run outside Innovus)

1. `pnr/report/c2d_rc_corners.rpt` in both runs: in `lef` mode every delay corner points to an `*_LEF` corner with no QRC file, and the scale is 1.0 (2D) / 0.707 (C2D). If `create_rc_corner` or `update_delay_corner` failed, the log has `### C2D WARNING` and the run is still on QRC.
2. `pnr/output/c2d_export/` exists after route in both runs, with a non-empty `<TOP>.route.sdc` (it carries the propagated clocks into 3D).
3. `pnr3d/work/import.log`: the tier-2 count matches `tier/tierize.log`, and there is no `### C2D WARNING` for the power grid (tier 2 uses `_T` copies of ADAM's via rules).
4. `pnr3d/work/route.log`: `routing layers ... using M2 .. M2_T`.

## Design decisions to state in the report

* **F2F, two tiers.** Tier-2 metal is mirrored, and the bond is one cut layer `F2F` with a fixed `F2F_VIA`. Its size, pitch and resistance come from `c2d_config.mk`, so state the values you pick.
* **Tier-2 devices are identical to tier 1.** Cells are copied as `<cell>_T` with unchanged timing, as in Shrunk-2D and Compact-2D.
* **Same flow for all three runs.** 2D and C2D are stock ADAM runs, and 3D reuses ADAM's corners, derating, power grid and routing settings. In `RC_MODE=lef` all three extract from the same LEF RC. In `RC_MODE=qrc` 2D and C2D use QRC and 3D cannot, so say so if you report that mode.
* **No post-partition optimization by default.** Placement is frozen because both tiers share one floorplan. `POST_OPT=1` adds sizing only, which is weaker than the paper's step and likely recovers less TNS than the published 91.5%.
* **Partitioning.** Global FM min-cut with a per-bin area balance (`FM_TOL`, default ±5%). Nets with more than 64 pins (clock and similar) are ignored for the cut.
* **Legalization.** A greedy Tetris legalizer in Python instead of a per-tier `refinePlace`. Displacement per cell is in `tier/tiers.csv`.
