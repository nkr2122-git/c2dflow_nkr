#####################################################################
# c2dflow pnr3d: 2_route.tcl
# Same structure and routing settings as cu-adam-flow pnr/scripts/5_route.tcl,
# on the merged stack. Differences, all forced by the fixed, overlapping tiers:
#   - routing range mirrored per tier (M2..M7 | F2F | M7_T..M2_T)
#   - no post-route optimization rounds (POST_OPT=1: sizing only)
#   - no fillers/decaps/taps (compare power with ADAM's pre-filler
#     report/postRoute.power.rpt, which this step also writes)
# Then the 3D measurements: netlen, F2F nets, layer wirelength, bond area.
#####################################################################

# common step startup
global env
global vars

set step     "route"
set prev_db  "import.db"
set next_tcl "3_whatif.tcl"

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

enable_metrics -on
push_snapshot_stack
source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_pre.tcl

set out3d $::c2d::OUT3D/3d
file mkdir $out3d

###############################################################################
# ROUTING SETTINGS (as ADAM 5_route.tcl, 3D layer range)
###############################################################################
lassign [c2d::routing_range] bot top
set_interactive_constraint_modes [ all_constraint_modes -active ]
if {![c2d::try "design layers" { set_db design_bottom_routing_layer $bot ; set_db design_top_routing_layer $top }]} {
    c2d::try "route layers" { set_db route_design_bottom_routing_layer $bot ; set_db route_design_top_routing_layer $top }
}
set_db route_design_detail_post_route_wire_widen_rule NA
set_db route_design_with_timing_driven false
set_db route_design_with_si_driven false
set_db route_design_detail_on_grid_only None
set_db route_design_strict_honor_route_rule true
set_db route_design_detail_use_multi_cut_via_effort high
set_db route_design_concurrent_minimize_via_count_effort high
set_db route_design_detail_fix_antenna false
set_db route_design_detail_search_and_repair true
set_db route_design_detail_end_iteration 20
set_db route_design_antenna_diode_insertion false
set_db route_design_diode_insertion_for_clock_nets false

set_route_attributes -skip_routing true -nets $iv::PWR_name
set_route_attributes -skip_routing true -nets $iv::GND_name

###############################################################################
# GLOBAL & DETAILED ROUTING
###############################################################################
route_design -global_detail
c2d::try "connectivity" { check_connectivity -out_file $iv::reportDir/route.connectivity.rpt }

###############################################################################
# TIMING ANALYSIS
###############################################################################
set_db timing_analysis_type ocv
set_db timing_analysis_cppr both
time_design       -post_route -path_report -drv_report -report_prefix pre_opt -report_dir $iv::reportDir/${step}.time_design.rpt -timing_debug_report
time_design -hold -post_route -path_report             -report_prefix pre_opt -report_dir $iv::reportDir/${step}.time_design.rpt -timing_debug_report

###############################################################################
# OPTIONAL SIZING-ONLY OPTIMIZATION (cells cannot move, be added or removed)
###############################################################################
if {$::c2d::POST_OPT} {
    set_db opt_post_route_allow_overlap true
    set_db opt_area_recovery false
    set_db opt_remove_redundant_insts false
    set_db opt_move_insts false
    set_db opt_add_insts false
    set_db opt_delete_insts false
    set_db opt_setup_target_slack $iv::setup_target_slack
    set_db opt_leakage_to_dynamic_ratio 1.0
    set before [dict create]
    foreach i [get_db insts] { dict set before [get_db $i .name] [string match *_T [get_db $i .base_cell.name]] }
    c2d::try "opt setup (sizing)" { opt_design -post_route -setup }
    # sizing may pick a cell from the other tier's library: count and report
    set moved 0
    foreach i [get_db insts] {
        set n [get_db $i .name]
        if {[dict exists $before $n] && [dict get $before $n] != [string match *_T [get_db $i .base_cell.name]]} { incr moved }
    }
    puts "### C2D 3D: sizing changed the tier of $moved instances (must be 0)"
}

###############################################################################
# SI-AWARE TIMING SETTINGS (as ADAM's Tempus-engine block, without its opt rounds)
###############################################################################
if {$iv::TEMPUS_ENGINE} {
    eval_legacy {
        setDelayCalMode -engine aae
        setDelayCalMode -siaware true
        setDelayCalMode -equivalent_waveform_model_propagation true
        setDelayCalMode -equivalent_waveform_model_type ecsm
        setSIMode -separate_delta_delay_on_data true
        setSIMode -delta_delay_annotation_mode lumpedOnNet
        setSIMode -delta_delay_threshold 1e-12
        setSIMode -use_si_slew_for_delay true
        setSIMode -enable_glitch_propagation true
        setSIMode -report_si_slew_max_transition true
        set_global timing_enable_si_cppr true
        set_global timing_cppr_transition_sense same_transition_expanded
        set_global timing_case_analysis_for_icg_propagation always
        set_global timing_remove_clock_reconvergence_pessimism true
        set_global timing_report_unconstrained_paths true
        setSIMode -enable_double_clocking_check true
        setSIMode -enable_glitch_report true
        setSIMode -enable_delay_report true
        set_global timing_cppr_threshold_ps 0
        setDelayCalMode -siAware true -engine aae -mode opt_signoff
    }
}

###############################################################################
# VIA OPTIMIZATION and DRC FIX (as ADAM)
###############################################################################
set_db route_design_detail_post_route_swap_via multiCut
set_db route_design_detail_use_multi_cut_via_effort high
set_db route_design_reserve_space_for_multi_cut false
set_db route_design_with_via_in_pin false
route_design -via_opt

delete_drc_markers
check_drc -out_file $iv::reportDir/route.verifyGeometry.rpt -limit 100000
delete_routes_with_violations
route_eco
delete_drc_markers
check_drc -out_file $iv::reportDir/route.verifyGeometry_eco.rpt -limit 100000

###############################################################################
# POWER (same report ADAM writes before its fillers)
###############################################################################
set_db power_handle_glitch true
report_power -out_file $iv::reportDir/postRoute.power.rpt
report_power -insts * -out_file $iv::reportDir/postRoute.power_instances.rpt
report_route -summary

###############################################################################
# TIMING REPORT (as ADAM)
###############################################################################
time_design       -post_route -report_prefix route_final -report_dir $iv::reportDir/${step}.time_design.rpt -timing_debug_report -num_paths 1000
time_design -hold -post_route -report_prefix route_final -report_dir $iv::reportDir/${step}.time_design.rpt -timing_debug_report -num_paths 1000
check_timing -verbose

delete_drc_markers
set_db check_drc_disable_rules out_of_die
check_drc -out_file $iv::reportDir/route.verifyGeometry_route_final.rpt

###############################################################################
# 3D MEASUREMENTS
###############################################################################
set nf2f [c2d::dump_nets $out3d/netlen.txt $out3d/f2f_nets.txt]
set wl 0.0
foreach l [get_db nets .wires.length] { set wl [expr {$wl + $l}] }
set fp [open $out3d/summary.txt w]
puts $fp "wirelength_um $wl\nf2f_vias $nf2f\ninsts [llength [get_db insts]]"
close $fp
puts "### C2D 3D RESULT: wirelength $wl um, F2F vias $nf2f, insts [llength [get_db insts]]"
c2d::try "layer wirelength" { c2d::dump_layer_wl $out3d/layer_wl.txt }
c2d::try "F2F area" { c2d::f2f_area $nf2f $::c2d::OUT3D/lef3d/f2f.txt $out3d/summary.txt }
c2d::try "routed def" { write_def $out3d/$TOPCELL.3d_routed.def }

source_plug -plug_file $iv::PLUG_DIR3D/$TOPCELL.${step}_post.tcl
snapshot -name $step -dbs_dir $iv::OutDir/dbs -metrics_dir $iv::metricsDir

exec echo date > $env(VPATH)/$step

if {[info exists env(STOP_STEP)] && [string match *cont $env(STOP_STEP)]} {
    if {$env(STOP_STEP) == "${step}-cont"} {exit}
    if {$::c2d::F2F_WHATIF} { source ../scripts/$next_tcl }
    exit
} else {
    exit
}
