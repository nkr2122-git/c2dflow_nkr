#####################################################################
# c2dflow pnr3d: 1_import.tcl
# Same structure as cu-adam-flow pnr/scripts/1_import.tcl, for the merged
# two-tier design: 3D tech LEF + tier-2 cells, the routed C2D netlist with
# tier-2 instances swapped to <cell>_T, and the tierize.py placement (fixed).
# Runs from <run>/pnr3d/work.
#####################################################################

# common step startup
global env
global vars
source ../../input/project_setup.tcl
source ../../code/tcl/adam_flow_procs.tcl
source ../../input/plugs/c2d_settings.tcl
source ../../input/plugs/c2d_procs.tcl
set_asap7_units

set step     "import"
set next_tcl "2_route.tcl"
# pnr3d keeps its own databases, reports and metrics (ADAM's ../output and ../report
# resolve to pnr3d/output and pnr3d/report from here)
set iv::metricsDir ../metrics
set iv::PLUG_DIR3D ../../input/plugs/innovus3d

enable_metrics -on
push_snapshot_stack
source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_pre.tcl

catch { exec rm cds.lib }
file copy ../../tech/project.lib ./cds.lib
file mkdir $iv::reportDir $iv::metricsDir

################################################################################
# GLOBAL SETTINGS (as ADAM)
################################################################################
# The merged stack has only LEF RC (no QRC deck), and at <= 32 nm Innovus
# refuses pre-route extraction without one (IMPEXT-6198): use LEF_NODE.
set lefnode 45
if {[info exists ::c2d::LEF_NODE]} { set lefnode $::c2d::LEF_NODE }
puts "### C2D: 3D: design_process_node $lefnode (LEF-based extraction)"
set_db design_process_node $lefnode
set_multi_cpu_usage -no_cpu_auto_adjustment true -local_cpu 8 -keep_license true
set_db timing_report_fields {hpin cell delay required arrival edge user_derate transition load}
set_db timing_allow_input_delay_on_clock_source false
set_db write_def_hierarchy_delimiter {/}
set_db delaycal_input_transition_delay {0.1ps}

################################################################################
# INIT DESIGN: merged stack
################################################################################
set lef3d $::c2d::OUT3D/lef3d
if {"M$iv::data_top_routing_layer" ne $::c2d::TOP_LAYER} {
    puts "### C2D WARNING: TOP_LAYER $::c2d::TOP_LAYER in c2d_config.mk but ADAM routes to M$iv::data_top_routing_layer"
}
# ADAM's LEF list with the tech LEF (first entry) replaced by the 3D one, plus tier-2 cells
set lefs [concat $lef3d/tech_3d.lef [lrange $gn::LEFLIB 1 end] $lef3d/cells_T.lef]
puts "### C2D 3D: LEFs $lefs"
set_db init_lef_files $lefs
set_db init_power_nets $iv::PWR_name
set_db init_ground_nets $iv::GND_name

# constraints: the routed C2D design's SDC (propagated clocks); fall back to the synthesis SDC
set sdc_fallback 0
if {![file exists $::c2d::SDC3D] || [file size $::c2d::SDC3D] == 0} {
    puts "### C2D WARNING: $::c2d::SDC3D missing, using ../../syn/output/$TOPCELL.syn.sdc + propagated clocks"
    set ::c2d::SDC3D ../../syn/output/$TOPCELL.syn.sdc
    set sdc_fallback 1
}
read_mmmc ../scripts/mmmc3d.tcl
read_physical -lefs $lefs
read_netlist $::c2d::EXPORT_DIR/$TOPCELL.route.v
init_design
puts "### C2D 3D: layers [get_db layers .name]"

source ../../input/SDC/user_timing_derating.tcl
if {$sdc_fallback} { c2d::try "propagated clocks" { set_propagated_clock [all_clocks] } }

################################################################################
# TIERS: swap tier-2 instances, then the contracted, legalized placement
################################################################################
source $::c2d::OUT3D/tier/tier2_swap.tcl
c2d::try "tier-2 count" {
    puts "### C2D 3D: [llength [lsearch -all -glob [get_db insts .base_cell.name] *_T]] tier-2 insts of [llength [get_db insts]]"
}
read_def $::c2d::OUT3D/tier/3d.def
# planned bonds (FIXED F2F vias from tierize) must all be in the database
set np 0
catch { set fh [open $::c2d::OUT3D/tier/bonds.txt r]; while {[gets $fh l] >= 0} { incr np }; close $fh }
if {$np > 0} {
    set nb 0
    catch { foreach v [get_db nets .vias.via_def.name] { if {$v eq "F2F_VIA"} { incr nb } } }
    puts "### C2D 3D: planned bonds loaded: $nb of $np"
    if {$nb < $np} { puts "### C2D WARNING: only $nb of $np planned bonds loaded from 3d.def (net name mismatch?)" }
    # no wires along the bond-pad layers: they are usable only at the bonds
    c2d::try "bond-layer blockages" { c2d::bond_blockages $::c2d::OUT3D/tier/bonds.txt $::c2d::OUT3D/lef3d/f2f.txt }
}
# tier-1 and tier-2 cells overlap on purpose: nothing may move them
set_db [get_db insts] .place_status fixed

################################################################################
# POWER GROUND CONNECT (as ADAM) + power grid on both tiers
################################################################################
connect_global_net $iv::PWR_name -type pg_pin -pin_base_name $iv::PWR_libname -inst *
connect_global_net $iv::GND_name -type pg_pin -pin_base_name $iv::GND_libname -inst *
connect_global_net $iv::PWR_name -type tiehi
connect_global_net $iv::GND_name -type tielo
if {$::c2d::PG3D} {
    source ../scripts/power_route_3d.tcl
}

source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_post.tcl
snapshot -name $step -dbs_dir $iv::OutDir/dbs -metrics_dir $iv::metricsDir

exec echo date > $env(VPATH)/$step

if {[info exists env(STOP_STEP)] && [string match *cont $env(STOP_STEP)]} {
    if {$env(STOP_STEP) == "${step}-cont"} {exit}
    source ../scripts/$next_tcl
} else {
    exit
}
