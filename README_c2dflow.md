# Flow: cu-adam-flow + c2dflow (SkewedCorners)

This folder is the **template**: a cu-adam-flow checkout with c2dflow inside (`c2dflow/`)
and an empty `input/`. Do not run designs in it; make a copy per design.

```
c2dflow/                      (your top folder)
├── Designs/AES, LDPC, ...     design sources (project_setup.tcl, RTL/, SDC/, ...)
├── Flow/                      this template
└── Flow_AES/                  made by: cd Flow && ./new_design.sh AES
```

## Per design
```bash
cd Flow && ./new_design.sh AES        # ../Flow_AES = this folder + ../Designs/AES in input/
cd ../Flow_AES
./run_flow.sh setup syn               # synthesis: check the slack it prints
./run_flow.sh 2d c2d 3d results       # 2D, Compact-2D, 3D, then runs/summary.csv
```
If a script says "Permission denied" (files copied through Windows), start it with `bash`:
`bash new_design.sh AES`, `bash run_flow.sh ...`. run_flow.sh fixes the other scripts itself.

## What is where
- cu-adam-flow files (`Makefile`, `syn/`, `pnr/`, `tech/`, `code/`, `set_paths.sh`, ...): unchanged.
- `c2dflow/`: the Compact-2D/3D additions (plugs, pnr3d stage, Python, settings in
  `c2dflow/c2d_config.mk`, details in `c2dflow/README.md`).
- In `Flow_<DESIGN>`: `runs/2d` and `runs/c2d` are ADAM run copies made by `setup`;
  `runs/c2d/pnr3d` is the 3D stage; `runs/summary.csv` the comparison; `runs/logs` all logs.

cu-adam-flow is Columbia-internal: keep this folder private.
