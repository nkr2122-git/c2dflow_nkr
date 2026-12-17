#####################################################################
# c2dflow pnr3d: the 3D steps, in the style of cu-adam-flow pnr/Makefile.
# Lives in <run>/c2d/pnr3d (installed by scripts/setup_run.sh) and starts
# from the routed C2D design that the route_post plug exported.
#
#   make tier     contraction + FM partitioning + legalization (Python)
#   make lef3d    merged 3D tech LEF, <cell>_T LEF and Liberty (Python)
#   make import   Innovus: load the two-tier design, power grid on both tiers
#   make route    Innovus: route the merged stack, time, measure (+ metrics)
#   make whatif   Innovus: bond R / C what-if timing
#   make <step>-cont   run from import to <step> in one Innovus session
#####################################################################
SHELL := /bin/bash
.SHELLFLAGS := -eo pipefail -c
RUN_DIR := $(shell pwd)
START_SCRIPT := ../scripts/1_import.tcl
export VPATH = $(RUN_DIR)/make
export STOP_STEP = $@
export TMPDIR = /workdir

include ../c2d_settings.mk

OUT := $(RUN_DIR)/output
.PHONY: metrics clean import-cont route-cont
EXP := $(EXPORT_DIR)

tier:
	mkdir -p $(VPATH) $(OUT)
	$(PY) $(C2DFLOW)/py/tierize.py --def $(EXP)/$(TOPCELL).route.def --conn $(EXP)/conn.txt \
	    --lef $(CELL_LEFS) --out $(OUT)/tier --scale $(RC_SCALE) --bins $(FM_BINS) --tol $(FM_TOL) \
	    --f2f-pitch $(F2F_PITCH) --bond-util $(F2F_UTIL) --bond-layer $(or $(F2F_PAD_LAYER),$(TOP_LAYER)) \
	    $(if $(filter 0,$(F2F_PLAN)),--no-plan-bonds)
	date > $(VPATH)/$@
	@echo "Step: $@ ended at: `date`"

lef3d:
	mkdir -p $(VPATH) $(OUT)
	$(PY) $(C2DFLOW)/py/make3d_lef.py --tech $(TECH_LEF) --cells $(CELL_LEFS) --top $(TOP_LAYER) \
	    --out $(OUT)/lef3d --rc-json $(RC_JSON) --f2f-width $(F2F_WIDTH) --f2f-pitch $(F2F_PITCH) \
	    --f2f-pad $(F2F_PAD) --f2f-res $(F2F_RES) --pad-layer "$(F2F_PAD_LAYER)" \
	    $(if $(filter 0,$(F2F_PLAN))$(filter 0 0.0,$(F2F_PITCH)),,--f2f-nondefault)
	$(PY) $(C2DFLOW)/py/dup_liberty.py --out $(OUT)/libT $(LIBS_ALL)
	date > $(VPATH)/$@
	@echo "Step: $@ ended at: `date`"

import: tier lef3d
	mkdir -p $(VPATH)
	cd ./work && ./run_innovus.tcsh $(START_SCRIPT) $@
	@echo "Step: $@ ended at: `date`"

route: import
	mkdir -p $(VPATH)
	cd ./work && ./run_innovus.tcsh ../scripts/2_route.tcl $@
	$(MAKE) metrics
	@echo "Step: $@ ended at: `date`"

whatif: route
	mkdir -p $(VPATH)
	cd ./work && ./run_innovus.tcsh ../scripts/3_whatif.tcl $@
	@echo "Step: $@ ended at: `date`"

import-cont: tier lef3d
	mkdir -p $(VPATH)
	cd ./work && ./run_innovus.tcsh $(START_SCRIPT) innovus

route-cont: tier lef3d
	mkdir -p $(VPATH)
	cd ./work && ./run_innovus.tcsh $(START_SCRIPT) innovus
	$(MAKE) metrics

# same metric table as ADAM's get_metrics.sh (route.* columns), from pnr3d/metrics
metrics:
	mkdir -p metrics
	cp -f ../metrics/metrics_syn.json metrics/ 2>/dev/null || true
	source "/courses/ee6693/code/python/miniconda3/bin/activate" "adam_env" && \
	python ../code/python/get_metrics.py --root_run_dir . --flow_step route \
	    --metrics_filter ../input/metrics/metrics_filter.txt --remove_units

clean:
	-rm -Rf $(VPATH) $(OUT) report metrics
	-cd ./work && ./clean_innovus.tcsh
	@echo "Step: $@ cleaned pnr3d: `date`"
