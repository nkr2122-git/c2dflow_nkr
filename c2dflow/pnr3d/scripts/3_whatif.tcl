#####################################################################
# c2dflow pnr3d: 3_whatif.tcl  (F2F reality 2: bond R vs bond C)
# Re-times the routed 3D design with the bond C, the bond R, or both added to
# the SPEF (py/f2f_spef.py). Reads route.db; writes output/whatif/ only and
# takes no snapshot, so the route metrics stay those of the base design.
#####################################################################

global env
global vars

set step     "whatif"
set prev_db  "route.db"

if {[get_db designs] == ""} {
    source ../../input/project_setup.tcl
    source ../../code/tcl/adam_flow_procs.tcl
    source ../../input/plugs/c2d_settings.tcl
    source ../../input/plugs/c2d_procs.tcl
    set_asap7_units
    set iv::metricsDir ../metrics
    set iv::PLUG_DIR3D ../../input/plugs/innovus3d
    read_db ../output/dbs/$prev_db
}
source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_pre.tcl

set_db timing_analysis_type ocv
set_db timing_analysis_cppr both
c2d::whatif $::c2d::OUT3D/whatif $::c2d::OUT3D/3d/f2f_nets.txt

source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_post.tcl
exec echo date > $env(VPATH)/$step
exit
