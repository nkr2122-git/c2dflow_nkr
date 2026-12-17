#####################################################################
# c2dflow settings: the only file to edit.
# 2D and C2D run through cu-adam-flow unchanged; everything that differs
# from a stock ADAM run is applied by the plug files in plugs/.
# Any value can be overridden on the command line: make run_c2d RC_SCALE=0.8
# Run `make settings` after editing, so existing run directories pick it up.
#####################################################################

# ---- where things are
# name of runs/<DESIGN>/
export DESIGN      ?= salsa20
# a cu-adam-flow checkout (only read, never run in place)
export ADAM_FLOW   ?= $(HOME)/cu-adam-flow
# cu-adam-designs checkout on the design's branch
export ADAM_DESIGN ?= $(ADAM_FLOW)/input
export RUNS        ?= $(CURDIR)/runs/$(DESIGN)
export C2DFLOW     := $(CURDIR)
export PY          ?= python3 -I

# ---- Compact-2D
# wire R and C scale in the C2D run (the 2D run always uses 1.0)
export RC_SCALE  ?= 0.707
# lef: 2D, C2D and 3D all extract from LEF RC (iso-method; QRC cannot do the 3D stack)
# qrc: 2D and C2D keep ADAM's QRC corners (3D is still LEF RC: not iso-method)
export RC_MODE   ?= lef
# process node Innovus is told in LEF-RC runs (2D/C2D with RC_MODE=lef, and always 3D).
# At <= 32 nm Innovus refuses pre-route extraction without a QRC tech file
# (IMPEXT-6198), so LEF RC needs a node above 32. ADAM uses 7.
export LEF_NODE  ?= 45
# post-route capacitance factor for LEF-RC corners. Without a QRC deck Innovus
# extracts routed wires with its "Basic CapTable", not the LEF CPERSQDIST, and on
# the 4x course LEF that gives ~8x the LEF cap (AES 2D: 0.342 vs 0.042 fF/um).
# 0.122 brings post-route caps back to the LEF values that place/CTS used.
# Check: "### C2D: wire cap ... fF/um" in route.log (expect ~0.042 x RC_SCALE).
export LEF_POST_CAP ?= 0.122
# timing views, the same in 2D, C2D and 3D (compare only runs made with the same value):
#   all   = ADAM: setup and hold at SS, TT and FF (slow)
#   ss_ff = setup at SS only; hold at FF + TT (ADAM's CTS builds its clock spec
#           from the TT view, so TT stays active as a hold view)
export VIEWS ?= ss_ff
# RC for the tech LEF layers, which have none
export RC_JSON   ?= $(C2DFLOW)/tech/rc_asap7.json
# 1: C2D reuses the 2D synthesis output, so both start from the same netlist
export SHARE_SYN ?= 1

# ---- 3D (pnr3d stage)
# top routing layer per tier: must match iv::data_top_pin_layername
export TOP_LAYER ?= M7
# 0 = auto (~200 cells/bin)
export FM_BINS   ?= 0
export FM_TOL    ?= 0.05
# 1: sizing-only post-route optimization in 3D (cells stay fixed)
export POST_OPT  ?= 0
# 1: build ADAM's power grid on both tiers, so 3D loses the same routing tracks as 2D
export PG3D      ?= 1

# ---- F2F bond (lengths in drawn 4x units; R and C are real values)
# bond cut (0.5 um real)
export F2F_WIDTH  ?= 2.0
# minimum bond pitch (2 um real, near the 1.8 um demonstrated hybrid bonding that the
# C2D paper cites; the paper itself assumes 1 um). Sets the cut spacing and the number
# of bond sites: (3D die side / pitch)^2 per tier. Must be larger than F2F_PAD.
export F2F_PITCH  ?= 8.0
# REALITY 1: square bond pad of each F2F connection (1 um real, half the pitch as in
# the paper), drawn on the bond-pad layer F2F_PAD_LAYER of both tiers
export F2F_PAD    ?= 4.0
# share of the bond sites the tier partition may use. The FM bin count is lowered
# (bigger bins = fewer cut nets, less wirelength gain) until the bonds fit.
export F2F_UTIL   ?= 0.6
# bond planning: 1 = every 3D net gets one bond on the site grid before routing
# (FIXED F2F via in the 3D DEF) and the router may not add bonds of its own;
# 0 = the router places bonds wherever it likes (they crowd and overlap)
export F2F_PLAN   ?= 1
# dedicated bond-pad layer added above TOP_LAYER on each tier (keeps the PDK via
# TOP_LAYER->next metal, replaces that next metal). Empty = pads on TOP_LAYER itself
# (older model: the pads break TOP_LAYER's width rules and hit its power stripes).
export F2F_PAD_LAYER ?= AP
# REALITY 2: ohm per bond, written into the LEF
export F2F_RES    ?= 0.5
# REALITY 2: fF per bond, added to the SPEF by the whatif step
export F2F_CAP    ?= 0.2
# 1: `make run_3d` also runs the +C / +R / +RC what-if timing
export F2F_WHATIF ?= 1

# ---- PDK views: the same files cu-adam-flow/tech uses (PDK_DIGITAL comes from ADAM's set_paths.sh)
export TECH_LEF  ?= $(PDK_DIGITAL)/techlef_misc/asap7_tech_4x_201209.eecs6693_prod.lef
export CELL_LEFS ?= $(PDK_DIGITAL)/LEF/scaled/asap7sc7p5t_28_R_4x_220121a.lef \
                    $(PDK_DIGITAL)/LEF/scaled/asap7sc7p5t_28_L_4x_220121a.lef \
                    $(PDK_DIGITAL)/LEF/scaled/asap7sc7p5t_28_SL_4x_220121a.lef
export LIBS_ALL  ?= $(wildcard $(PDK_DIGITAL)/LIB/NLDM/*VT_SS*) \
                    $(wildcard $(PDK_DIGITAL)/LIB/NLDM/*VT_TT*) \
                    $(wildcard $(PDK_DIGITAL)/LIB/NLDM/*VT_FF*)
export LIBS_SS   ?= $(wildcard $(PDK_DIGITAL)/LIB/NLDM/*VT_SS*)
