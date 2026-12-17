# c2dflow_nkr

Compact-2D (C2D) face-to-face 3D flow for the Columbia ADAM flow (cu-adam-flow:
Genus + Innovus Stylus, ASAP7). Based on Ku, Chang, Lim, *Compact-2D* (ISPD'18).

For one design it runs **2D**, **C2D** (full-size cells, wire R/C scaled by
`RC_SCALE`), then builds the real two-tier **3D** design from the C2D placement
and routes it on a merged 14-layer stack with face-to-face bonds, and writes a
2D / C2D / 3D comparison (`runs/summary.csv`).

**cu-adam-flow is not in this repo** (it is course material). You need access to
the EECS E6693 machines, where it and the ASAP7 kit (`/courses/ee6693/...`) live.

## Set up a Flow template

```bash
mkdir -p ~/EECS6693/c2dflow && cd ~/EECS6693/c2dflow
cp -r <your cu-adam-flow checkout> Flow            # the course ADAM flow
git clone https://github.com/nkr2122-git/c2dflow_nkr.git c2dflow_nkr
cp -r c2dflow_nkr/c2dflow Flow/c2dflow
cp c2dflow_nkr/run_flow.sh c2dflow_nkr/new_design.sh c2dflow_nkr/README_c2dflow.md Flow/
cp c2dflow_nkr/c2d_tools.sh c2dflow_nkr/update_c2dflow.sh .
```

## Run a design

Put the design next to `Flow` as `Designs/<NAME>/` with `project_setup.tcl`,
`RTL/` and `SDC/` (same layout as a cu-adam-designs entry), then:

```bash
cd Flow && bash new_design.sh <NAME>        # makes ../Flow_<NAME>
cd ../Flow_<NAME>
bash run_flow.sh setup syn                  # check the synthesis slack first
nohup bash run_flow.sh 2d c2d 3d results > ~/<name>.out 2>&1 &
bash ../c2d_tools.sh progress Flow_<NAME>   # progress; "report" for results
```

`README_c2dflow.md` (top of a Flow folder) and `c2dflow/README.md` have the details.

## Settings that matter (`c2dflow/c2d_config.mk`, override on the command line)

| Setting | Default | Notes |
|---|---|---|
| `RC_SCALE` | 0.707 | C2D wire R/C scale and 3D footprint shrink (0.707 = half the area) |
| `RC_MODE` / `LEF_NODE` | lef / 45 | LEF-based R/C in all runs (same extractor for 2D, C2D, 3D) |
| `LEF_POST_CAP` | 0.122 | calibrates Innovus' post-route "basic cap table" (8x too high on the 4x ASAP7 LEF) back to the LEF values |
| `VIEWS` | ss_ff | setup at SS, hold at FF+TT (`all` = ADAM's three corners, slower) |
| `F2F_PITCH` / `F2F_PAD` / `F2F_WIDTH` | 8.0 / 4.0 / 2.0 | bond pitch / pad / cut in drawn (4x) um: 2 um real pitch. Paper's 1 um: `4.0 / 2.0 / 1.0` |
| `F2F_PAD_LAYER` | AP | dedicated bond-pad layer above M7 on each tier |
| `F2F_UTIL` | 0.6 | share of bond sites the tier partition may use |
| `F2F_PLAN` | 1 | each 3D net gets one bond on the site grid before routing |
| `POST_OPT` | 0 | 1 = in-place sizing in 3D after routing (use it for timing comparisons) |

Example, 3D at the paper's 1 um bond pitch with sizing:

```bash
POST_OPT=1 F2F_PAD=2.0 F2F_PITCH=4.0 F2F_WIDTH=1.0 nohup bash run_flow.sh 3d results > ~/3d.out 2>&1 &
```

## What the 3D stage does

1. **tier** (`py/tierize.py`): shrinks the C2D placement by `RC_SCALE`, splits cells
   between tiers with a bond-budgeted FM partition (fine bins first, then looser
   per-tier utilization, then coarser bins, until the bonds fit `F2F_UTIL` of the
   sites; I/O pins anchored on tier 1), legalizes each tier (Abacus), snaps I/O
   pins onto routing tracks, and plans one bond per 3D net on the site grid.
2. **lef3d** (`py/make3d_lef.py`): merged LEF `M1..M7, V7, AP | F2F | AP_T, V7_T, M7_T..M1_T`,
   tier-2 cells as `<cell>_T`, bond via `F2F_VIA` (router may only use planned bonds).
3. **import / route** (`pnr3d/`): plain Innovus on the merged stack, AP/AP_T blocked
   except at the bonds, LEF R/C with the same calibration as 2D/C2D.
4. **whatif**: bond R/C what-if (pad capacitance added via SPEF).

## Tips from the AES and LDPC runs

- Small dies have few bond sites: AES (39 um real per tier) does not fit fine-grained
  C2D at a 2 um bond pitch; 1 um works with the bond-budgeted partition.
- Wire-heavy designs (LDPC) need a relaxed clock, or placement/CTS take a day.
- Keep runs consistent: compare only runs made with the same `VIEWS`, clock and
  calibration. `c2d_tools.sh save <name>` keeps a run before the next `make clean`.
- Check your file quota (`quota -s`): the limit is on the number of files.
