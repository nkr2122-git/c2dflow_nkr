#####################################################################
# c2dflow: Compact-2D F2F 3D flow on top of cu-adam-flow.
#
#   source $ADAM_FLOW/set_paths.sh        (tools + PDK_DIGITAL, as for any ADAM run)
#   make setup        runs/<DESIGN>/2d and runs/<DESIGN>/c2d (+ tech LEF with RC)
#   make run_2d       ADAM run_pnr, RC scale 1.0
#   make run_c2d      ADAM run_pnr, RC scale RC_SCALE (same synthesis as 2D)
#   make run_3d       pnr3d: tier, lef3d, import, route (+ whatif)
#   make run_compare run_f2frc run_report
#   make all          everything above, in order
#   make run_3d-<step>   one pnr3d step: tier lef3d import route whatif
#   make settings     re-apply c2d_config.mk to existing run dirs
#
# Inside a run dir the usual ADAM targets still work, e.g.
#   cd runs/salsa20/c2d && make run_pnr-route-cont
#####################################################################
SHELL := /bin/bash
.SHELLFLAGS := -eo pipefail -c
include c2d_config.mk

R2  := $(RUNS)/2d
RC2 := $(RUNS)/c2d
P3  := $(RC2)/pnr3d
TS   = $(shell date +%Y%m%d_%H%M%S)

.PHONY: all check setup settings tech run_2d run_c2d run_3d run_compare run_f2frc run_report clean

all: run_2d run_c2d run_3d run_compare run_f2frc run_report

check:
	@[[ -n "$(PDK_DIGITAL)" ]] || { echo "PDK_DIGITAL not set: source \$$ADAM_FLOW/set_paths.sh first"; exit 1; }
	@[[ -f "$(TECH_LEF)" ]] || { echo "TECH_LEF not found: $(TECH_LEF)"; exit 1; }
	@[[ -n "$(strip $(LIBS_ALL))" ]] || { echo "no Liberty files under $(PDK_DIGITAL)/LIB/NLDM"; exit 1; }

tech: check $(RUNS)/tech/tech_2d_rc.lef
$(RUNS)/tech/tech_2d_rc.lef: $(RC_JSON)
	mkdir -p $(RUNS)/tech
	$(PY) py/make3d_lef.py --tech $(TECH_LEF) --rc-json $(RC_JSON) --tech2d $@

setup settings: tech
	scripts/setup_run.sh 2d  $(R2)
	scripts/setup_run.sh c2d $(RC2)

run_2d: setup
	cd $(R2) && $(MAKE) run_pnr 2>&1 | tee make_run_pnr.log.$(TS)

run_c2d: setup
	@if [[ "$(SHARE_SYN)" == 1 && ! -f $(RC2)/make/run_syn ]]; then \
	    [[ -f $(R2)/make/run_syn ]] || (cd $(R2) && $(MAKE) run_syn 2>&1 | tee make_run_syn.log.$(TS)); \
	    echo "[c2dflow] C2D reuses the 2D synthesis"; \
	    mkdir -p $(RC2)/syn $(RC2)/metrics $(RC2)/make; \
	    cp -a $(R2)/syn/output $(RC2)/syn/; \
	    [[ ! -d $(R2)/syn/report ]] || cp -a $(R2)/syn/report $(RC2)/syn/; \
	    cp -a $(R2)/metrics/metrics_syn.* $(RC2)/metrics/; \
	    cp -a $(R2)/make/run_syn $(RC2)/make/; \
	fi
	cd $(RC2) && $(MAKE) run_pnr 2>&1 | tee make_run_pnr.log.$(TS)

run_3d: setup
	cd $(P3) && $(MAKE) route 2>&1 | tee make_route.log.$(TS)
	@if [[ "$(F2F_WHATIF)" == 1 ]]; then cd $(P3) && $(MAKE) whatif 2>&1 | tee make_whatif.log.$(TS); fi

run_3d-%: setup
	cd $(P3) && $(MAKE) $* 2>&1 | tee make_$*.log.$(TS)

run_compare:
	$(PY) py/rc_compare.py --c2d $(RC2)/pnr/output/c2d_export/netlen.txt --d3 $(P3)/output/3d/netlen.txt \
	    --cut $(P3)/output/tier/cutnets.txt --out $(RUNS)/compare --scale $(RC_SCALE) --tag $(DESIGN)

run_f2frc:
	$(PY) py/f2f_rc.py --nets $(P3)/output/3d/f2f_nets.txt --libs $(LIBS_SS) --res $(F2F_RES) --cap $(F2F_CAP) \
	    --whatif $(P3)/output/whatif --out $(RUNS)/f2f

run_report:
	$(PY) py/collect.py $(RUNS)

clean:
	@echo "remove $(RUNS) by hand: it holds the Innovus databases"
