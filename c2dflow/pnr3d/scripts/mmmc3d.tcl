#####################################################################
# c2dflow pnr3d: MMMC for the merged two-tier design.
# Same corners, names and views as cu-adam-flow tech/mmmc.tcl, with the
# tier-2 (<cell>_T) Liberty copies added to every library set.
# RC corners have no QRC tech file: the merged 14-layer stack is extracted
# from the RC values written into tech_3d.lef (scale 1.0: wires have real 3D lengths).
#####################################################################

set libT $::c2d::OUT3D/libT

# Post-route, Innovus uses its basic cap table (not the LEF cap) without QRC:
# LEF_POST_CAP brings it back to the LEF values, as in the 2D/C2D runs.
set pc 1.0
if {[info exists ::c2d::LEF_POST_CAP]} { set pc $::c2d::LEF_POST_CAP }
puts "### C2D: 3D RC corners: post-route cap factor $pc"
foreach rc {RC_BEST RC_TYP RC_WORST} {
    if {[catch {create_rc_corner -name $rc -post_route_cap $pc -post_route_cross_cap $pc \
                    -post_route_clock_cap $pc -post_route_clock_cross_cap $pc} err]} {
        puts "### C2D WARNING: create_rc_corner $rc with clock factors: $err"
        create_rc_corner -name $rc -post_route_cap $pc -post_route_cross_cap $pc
    }
}

## TYP TIMING: VDD 0.70 PROC TT TEMP 25
create_library_set -name libs_typ -timing [concat [glob $PDK_DIGITAL/LIB/NLDM/*VT_TT*] [glob $libT/*VT_TT*]]
## MIN TIMING: VDD 0.77 PROC FF TEMP 0
create_library_set -name libs_min -timing [concat [glob $PDK_DIGITAL/LIB/NLDM/*VT_FF*] [glob $libT/*VT_FF*]]
## MAX TIMING: VDD 0.63 PROC SS TEMP 100
create_library_set -name libs_max -timing [concat [glob $PDK_DIGITAL/LIB/NLDM/*VT_SS*] [glob $libT/*VT_SS*]]

create_opcond -name oc_typ -process 1 -voltage 0.70 -temperature  25
create_opcond -name oc_min -process 1 -voltage 0.77 -temperature  0
create_opcond -name oc_max -process 1 -voltage 0.63 -temperature  100

create_timing_condition -name tc_typ -library_sets libs_typ -opcond oc_typ
create_timing_condition -name tc_min -library_sets libs_min -opcond oc_min
create_timing_condition -name tc_max -library_sets libs_max -opcond oc_max

# constraints of the routed C2D design (propagated clocks included)
create_constraint_mode -name mode_normal -sdc_files $::c2d::SDC3D

create_delay_corner -name dc_typ -timing_condition tc_typ -rc_corner {RC_TYP}
create_delay_corner -name dc_min -timing_condition tc_min -rc_corner {RC_BEST}
create_delay_corner -name dc_max -timing_condition tc_max -rc_corner {RC_WORST}

create_analysis_view -name av_normal_typ -constraint_mode {mode_normal} -delay_corner {dc_typ}
create_analysis_view -name av_normal_min -constraint_mode {mode_normal} -delay_corner {dc_min}
create_analysis_view -name av_normal_max -constraint_mode {mode_normal} -delay_corner {dc_max}

set_analysis_view \
    -setup { av_normal_max av_normal_typ av_normal_min } \
    -hold  { av_normal_min av_normal_typ av_normal_max }
# VIEWS from c2d_config.mk, as in the 2D/C2D runs
c2d::set_views
# the C2D design must have been made with the same views
set c2dviews all
catch {
    set fh [open $::c2d::EXPORT_DIR/info.txt r]
    foreach line [split [read $fh] "\n"] { if {[lindex $line 0] eq "views"} { set c2dviews [lindex $line 1] } }
    close $fh
}
set v3 all; if {[info exists ::c2d::VIEWS]} { set v3 $::c2d::VIEWS }
if {$c2dviews ne $v3} {
    puts "### C2D WARNING: 3D uses VIEWS $v3 but the C2D design was made with VIEWS $c2dviews: results are not comparable; rerun C2D or set VIEWS=$c2dviews"
}
