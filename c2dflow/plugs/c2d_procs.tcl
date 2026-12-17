#####################################################################
# c2dflow procs, shared by the ADAM plug files (2D/C2D runs) and the
# pnr3d scripts. Copied to <run>/input/plugs/ by scripts/setup_run.sh.
#
# ADAM sources plug files from inside its source_plug proc, so plugs and
# these procs only use fully qualified names (::TOPCELL, ::iv::..., ::c2d::...).
# Every Innovus call that may differ between versions is wrapped in
# c2d::try, which prints "### C2D WARNING" instead of stopping the run.
#####################################################################

namespace eval c2d {}

proc c2d::try {what body} {
    if {[catch {uplevel 1 $body} err]} {
        puts "### C2D WARNING ($what): $err"
        return 0
    }
    return 1
}

proc c2d::signal_nets {} {
    return [get_db nets -if {.is_power==false && .is_ground==false}]
}

# RC corner of a delay corner. Stylus has no plain "rc_corner" attribute on
# delay_corner (it has late_/early_rc_corner); try the known names, never error.
proc c2d::dc_rc {dc} {
    foreach a {late_rc_corner.name rc_corner.name early_rc_corner.name late_rc_corner rc_corner} {
        if {![catch {get_db $dc .$a} v] && $v ne ""} { return $v }
    }
    return ""
}

# ------------------------------------------------------------------ RC setup
# Called from the import_post plug, after ADAM's init_design has read tech/mmmc.tcl.
#   mode lef : new RC corners without the QRC tech file (extraction from LEF RC),
#              swapped into ADAM's three delay corners
#   mode qrc : ADAM's QRC corners, only the scale factors change
# scale is applied to every pre- and post-route R, C and coupling C (Compact-2D).
proc c2d::setup_rc {scale mode rpt} {
    set s $scale
    # post-route cap: LEF mode needs LEF_POST_CAP on top of the scale (Innovus'
    # basic cap table, used post-route without QRC, is ~8x the LEF cap)
    set pc $s
    if {$mode eq "lef"} {
        set k 1.0
        if {[info exists ::c2d::LEF_POST_CAP]} { set k $::c2d::LEF_POST_CAP }
        set pc [expr {$s * $k}]
    }
    set full [list -pre_route_res $s -pre_route_cap $s -pre_route_clock_res $s -pre_route_clock_cap $s \
                   -post_route_res $s -post_route_cap $pc -post_route_cross_cap $pc \
                   -post_route_clock_res $s -post_route_clock_cap $pc -post_route_clock_cross_cap $pc]
    set basic [list -pre_route_res $s -pre_route_cap $s \
                    -post_route_res $s -post_route_cap $pc -post_route_cross_cap $pc]
    puts "### C2D: RC setup: mode $mode, scale $s, post-route cap factor $pc"
    foreach {dc rc} {dc_min RC_BEST dc_typ RC_TYP dc_max RC_WORST} {
        if {$mode eq "lef"} {
            set new ${rc}_LEF
            if {![c2d::try "create_rc_corner $new" { create_rc_corner -name $new {*}$full }]} {
                if {![c2d::try "create_rc_corner $new (basic)" { create_rc_corner -name $new {*}$basic }]} continue
            }
            c2d::try "update_delay_corner $dc" { update_delay_corner -name $dc -rc_corner $new }
        } elseif {$s != 1.0} {
            if {![c2d::try "update_rc_corner $rc" { update_rc_corner -name $rc {*}$full }]} {
                c2d::try "update_rc_corner $rc (basic)" { update_rc_corner -name $rc {*}$basic }
            }
        }
    }
    # probe: which RC corner each delay corner now uses, and its settings
    if {[catch { c2d::rc_report $rpt } err]} { puts "### C2D WARNING (rc report): $err" }
}

# Active timing views (VIEWS in c2d_config.mk). Saved in the database, so
# setting them once at import (2D/C2D) or after read_mmmc (3D) is enough.
proc c2d::set_views {} {
    set v all
    if {[info exists ::c2d::VIEWS]} { set v $::c2d::VIEWS }
    switch -- $v {
        ss_ff {
            set_analysis_view -setup {av_normal_max} -hold {av_normal_min av_normal_typ}
            puts "### C2D: views ss_ff: setup av_normal_max; hold av_normal_min av_normal_typ"
        }
        all { puts "### C2D: views all (ADAM: setup and hold at SS, TT, FF)" }
        default { puts "### C2D WARNING: unknown VIEWS '$v', keeping all views" }
    }
}

# Bond-pad layer (AP/AP_T) usable only at the planned bonds: route blockages cover
# the whole die except a window of pad + margin around each bond, so the router
# can drop Vtop vias onto pads but cannot run wires along AP between pads (pads are
# a pitch apart with pitch - pad spacing: a wire there always violates).
proc c2d::bond_blockages {bondfile f2ffile} {
    array set f {}
    set fh [open $f2ffile r]
    while {[gets $fh l] >= 0} { if {[llength $l] == 2} { set f([lindex $l 0]) [lindex $l 1] } }
    close $fh
    set L $f(top_layer)
    if {[info exists ::c2d::TOP_LAYER] && $L eq $::c2d::TOP_LAYER} {
        puts "### C2D 3D: bonds on $L itself (no pad layer): no bond-layer blockages"
        return 0
    }
    set pad $f(f2f_pad_um); set P $f(f2f_pitch_um)
    # window margin: just above the pad layer's spacing (blockages count as metal),
    # but the windows of neighbouring sites must not merge
    set s 0.0
    if {[info exists f(pad_layer_spacing_um)]} { set s $f(pad_layer_spacing_um) }
    set m [expr {min(max($s + 0.05, 0.25), ($P - $pad) / 2.0 - 0.05)}]
    set hs [expr {$pad / 2.0 + $m}]
    # window edges on the manufacturing grid (bond centres already are)
    if {[info exists f(mfg_grid_um)] && $f(mfg_grid_um) > 0} {
        set g $f(mfg_grid_um)
        set hs [expr {ceil($hs / $g - 1e-9) * $g}]
    }
    set bb [lindex [get_db current_design .bbox] 0]
    if {[llength $bb] != 4} { set bb [lindex [get_db designs .bbox] 0] }
    lassign $bb x0 y0 x1 y1
    array set row {}
    set nb 0
    set fh [open $bondfile r]
    while {[gets $fh l] >= 0} {
        if {[llength $l] < 3} continue
        set y [format %.4f [lindex $l 2]]
        lappend row($y) [lindex $l 1]
        incr nb
    }
    close $fh
    set rects {}
    set prev $y0
    foreach y [lsort -real [array names row]] {
        set lo [expr {$y - $hs}]; set hi [expr {$y + $hs}]
        set lo [format %.4f $lo]; set hi [format %.4f $hi]
        if {$lo > $prev} { lappend rects [list $x0 $prev $x1 $lo] }
        set px $x0
        foreach x [lsort -real $row($y)] {
            set xl [format %.4f [expr {$x - $hs}]]
            if {$xl > $px} { lappend rects [list $px $lo $xl $hi] }
            set px [format %.4f [expr {$x + $hs}]]
        }
        if {$px < $x1} { lappend rects [list $px $lo $x1 $hi] }
        set prev $hi
    }
    if {$prev < $y1} { lappend rects [list $x0 $prev $x1 $y1] }
    create_route_blockage -name c2d_bond_only -layers [list $L ${L}_T] -rects $rects
    puts "### C2D 3D: $L/${L}_T usable only at the $nb bond pads ([llength $rects] blockage rects, window [format %.2f [expr {2 * $hs}]] um)"
    return [llength $rects]
}

proc c2d::rc_report {rpt} {
    set fp [open $rpt w]
    foreach dc [get_db delay_corners] {
        set rcn [c2d::dc_rc $dc]
        puts "### C2D: delay corner [get_db $dc .name] -> rc corner $rcn"
        puts $fp "delay_corner [get_db $dc .name] rc_corner $rcn"
        catch { puts $fp "  late_rc_corner [get_db $dc .late_rc_corner.name] early_rc_corner [get_db $dc .early_rc_corner.name]" }
    }
    foreach rc [get_db rc_corners] {
        puts $fp "\n== rc_corner [get_db $rc .name]"
        catch { foreach {a v} [get_db $rc .*] { puts $fp "  $a $v" } }
    }
    close $fp
    puts "### C2D: RC corner details in $rpt"
}

# Each ADAM step after import starts a new Innovus session from the previous
# database. Check that the RC setup survived; redo it if it did not.
proc c2d::ensure_rc {step} {
    set rcn ""
    catch { set rcn [c2d::dc_rc [get_db delay_corners dc_typ]] }
    puts "### C2D: $step: dc_typ uses rc corner '$rcn' (mode $::c2d::RC_MODE, scale $::c2d::RC_SCALE)"
    if {$::c2d::RC_MODE eq "lef" && ![string match *_LEF $rcn]} {
        puts "### C2D WARNING: $step: LEF RC corners were lost, setting them up again"
        c2d::setup_rc $::c2d::RC_SCALE $::c2d::RC_MODE $::iv::reportDir/c2d_rc_corners.$step.rpt
    }
    if {$::c2d::RC_MODE ne "lef" && $::c2d::RC_SCALE != 1.0} {
        set f ""
        catch { set f [lindex [get_db rc_corners RC_TYP .pre_route_res] 0] }
        puts "### C2D: $step: RC_TYP pre_route_res factor '$f'"
        if {$f eq "" || abs($f - $::c2d::RC_SCALE) > 1e-3} {
            puts "### C2D WARNING: $step: RC scale factors were lost, setting them again"
            c2d::setup_rc $::c2d::RC_SCALE $::c2d::RC_MODE $::iv::reportDir/c2d_rc_corners.$step.rpt
        }
    }
    catch { puts "### C2D: $step: design_process_node [get_db design_process_node]" }
}

# ------------------------------------------------------------------ dumps
# netlen: "net loads length_um total_cap pin_cap" for every signal net.
# f2f:    nets that use F2F vias: "net n_f2f driver_cell total_cap pin_cap".
# Returns the number of F2F vias.
proc c2d::dump_nets {netlen {f2f ""}} {
    set fp [open $netlen w]
    set ff ""
    if {$f2f ne ""} {
        set ff [open $f2f w]
        puts $ff "# net n_f2f driver_cell total_cap pin_cap   (caps in the library cap unit: fF for ASAP7)"
    }
    set nf2f 0
    set sumL 0.0; set sumC 0.0
    foreach n [c2d::signal_nets] {
        set L 0.0
        foreach l [get_db $n .wires.length] { set L [expr {$L + $l}] }
        set ctot [get_db $n .total_capacitance_max_rise]
        set cpin [get_db $n .pin_capacitance_max]
        puts $fp "[get_db $n .name] [get_db $n .num_load_pins] $L $ctot $cpin"
        if {$L > 5 && [string is double -strict $ctot] && [string is double -strict $cpin]} {
            set sumL [expr {$sumL + $L}]; set sumC [expr {$sumC + $ctot - $cpin}]
        }
        if {$ff ne ""} {
            set k 0
            catch { foreach v [get_db $n .vias.via_def.name] { if {$v eq "F2F_VIA"} { incr k } } }
            if {$k > 0} {
                incr nf2f $k
                set drv [lindex [get_db $n .driver_pins.inst.base_cell.name] 0]
                if {$drv eq ""} { set drv PORT }
                puts $ff "[get_db $n .name] $k $drv $ctot $cpin"
            }
        }
    }
    close $fp
    if {$ff ne ""} { close $ff }
    if {$sumL > 0} {
        puts [format "### C2D: wire cap %.4f fF/um (%.0f um routed on nets > 5 um; LEF RC expects ~0.042 x RC_SCALE on the course ASAP7)" \
                  [expr {$sumC / $sumL}] $sumL]
    }
    return $nf2f
}

# routed length per layer
proc c2d::dump_layer_wl {file} {
    array set lwl {}
    foreach ln [get_db nets .wires.layer.name] L [get_db nets .wires.length] {
        if {![info exists lwl($ln)]} { set lwl($ln) 0.0 }
        set lwl($ln) [expr {$lwl($ln) + $L}]
    }
    set fp [open $file w]
    foreach ln [lsort [array names lwl]] { puts $fp "$ln $lwl($ln)" }
    close $fp
}

# "net inst inst ..." for tierize.py --conn
proc c2d::dump_conn {file} {
    set fp [open $file w]
    foreach n [c2d::signal_nets] {
        puts -nonewline $fp [get_db $n .name]
        foreach i [concat [get_db $n .driver_pins.inst.name] [get_db $n .load_pins.inst.name]] {
            puts -nonewline $fp " $i"
        }
        puts $fp ""
    }
    close $fp
}

# ------------------------------------------------------------------ C2D -> 3D hand-off
# Called from the route_post plug (2D and C2D runs). Writes what pnr3d needs and
# what the comparisons read, without changing the design.
proc c2d::export_for_3d {dir} {
    file mkdir $dir
    set top $::TOPCELL
    c2d::try "netlist" { write_netlist $dir/$top.route.v }
    c2d::try "def"     { write_def $dir/$top.route.def }
    if {![c2d::try "sdc" { write_sdc $dir/$top.route.sdc }]} {
        c2d::try "sdc (view)" { write_sdc -view av_normal_max $dir/$top.route.sdc }
    }
    c2d::try "conn"     { c2d::dump_conn $dir/conn.txt }
    c2d::try "netlen"   { c2d::dump_nets $dir/netlen.txt }
    c2d::try "layer wl" { c2d::dump_layer_wl $dir/layer_wl.txt }
    set fp [open $dir/info.txt w]
    puts $fp "mode $::c2d::MODE\nrc_mode $::c2d::RC_MODE\nrc_scale $::c2d::RC_SCALE"
    set v all; if {[info exists ::c2d::VIEWS]} { set v $::c2d::VIEWS }
    puts $fp "views $v"
    catch { puts $fp "die_bbox [get_db current_design .bbox]" }
    close $fp
    puts "### C2D: exported netlist/DEF/SDC/conn/netlen to $dir"
}

# ------------------------------------------------------------------ 3D helpers
# Routing range mirrored on both tiers: tier 1 = bottom..TOP_LAYER, tier 2 = TOP_LAYER_T..bottom_T.
# bottom comes from ADAM's iv::data_bottom_routing_layer (an index into the 2D stack).
proc c2d::routing_range {} {
    set lyr {}
    foreach l [get_db layers] { if {[get_db $l .type] eq "routing"} { lappend lyr [get_db $l .name] } }
    set bot [lindex $lyr [expr {$::iv::data_bottom_routing_layer - 1}]]
    set top "${bot}_T"
    if {[lsearch -exact $lyr $top] < 0} { set top [lindex $lyr end] }
    puts "### C2D 3D: routing layers $lyr; using $bot .. $top"
    return [list $bot $top]
}

# Reality 1: pad area and bond-site use, appended to summary.txt
proc c2d::f2f_area {nf2f f2f_txt summary} {
    array set f2f {f2f_pad_um 0 f2f_pitch_um 0 top_layer ""}
    set fh [open $f2f_txt r]
    foreach line [split [read $fh] "\n"] { if {[llength $line] == 2} { set f2f([lindex $line 0]) [lindex $line 1] } }
    close $fh
    set bb [get_db current_design .bbox]
    if {[llength $bb] == 1} { set bb [lindex $bb 0] }
    set die [expr {([lindex $bb 2] - [lindex $bb 0]) * ([lindex $bb 3] - [lindex $bb 1])}]
    set pad $f2f(f2f_pad_um)
    set pit $f2f(f2f_pitch_um)
    set padA [expr {$nf2f * $pad * $pad}]
    set sites [expr {$pit > 0 ? floor($die / ($pit * $pit)) : 0}]
    set util [expr {$sites > 0 ? 100.0 * $nf2f / $sites : 0}]
    set fp [open $summary a]
    puts $fp "die_area_um2 $die"
    puts $fp "f2f_pad_um $pad"
    puts $fp "f2f_pitch_um $pit"
    puts $fp "f2f_pad_area_um2 $padA"
    puts $fp "f2f_pad_area_pct_of_top_layer [expr {100.0 * $padA / $die}]"
    puts $fp "f2f_sites $sites"
    puts $fp "f2f_site_util_pct $util"
    close $fp
    puts "### C2D 3D F2F AREA: $nf2f bonds x ${pad}um pad = $padA um^2 = [format %.2f [expr {100.0*$padA/$die}]]% of $f2f(top_layer) per tier; bond sites used [format %.1f $util]% of $sites"
}

# Reality 2: re-time the routed 3D design with the bond C, the bond R, or both added to the SPEF.
# Writes <out>/timing_{base,C,R,RC}/ and <out>/power_{base,C,R,RC}.rpt
proc c2d::whatif {out nets_file} {
    file mkdir $out
    set py [file join $::c2d::C2DFLOW py f2f_spef.py]
    set probe [lindex [c2d::signal_nets] 0]
    catch {
        set fh [open $nets_file r]
        set best 0
        foreach line [split [read $fh] "\n"] {
            if {[string match "#*" $line] || [llength $line] < 2} continue
            if {[lindex $line 1] > $best} { set best [lindex $line 1]; set probe [get_db nets [lindex $line 0]] }
        }
        close $fh
    }
    c2d::try "time base" { time_design -post_route -report_dir $out/timing_base -report_prefix base }
    c2d::try "power base" { report_power -out_file $out/power_base.rpt }
    set c_base "?"
    catch { set c_base [get_db $probe .total_capacitance_max_rise] }
    puts "### C2D 3D: probe [get_db $probe .name] base cap $c_base"
    set wrote [c2d::try "write base spef" { write_parasitics -spef_file $out/3d_base.spef }]
    if {!$wrote} { set wrote [c2d::try "rcOut base spef" { eval_legacy "rcOut -spef $out/3d_base.spef" }] }
    if {!$wrote} return
    foreach v {C R RC} {
        if {![c2d::try "spef $v" {
            puts [exec {*}$::c2d::PY $py --spef $out/3d_base.spef --nets $nets_file \
                      --mode $v --cap $::c2d::F2F_CAP --res $::c2d::F2F_RES --out $out/3d_$v.spef 2>@1]
        }]} continue
        if {![c2d::try "read spef $v" { read_parasitics -spef_files $out/3d_$v.spef }]} {
            c2d::try "spefIn $v" { eval_legacy "spefIn $out/3d_$v.spef" }
        }
        if {![c2d::try "time $v" { time_design -post_route -report_only -report_dir $out/timing_$v -report_prefix $v }]} {
            puts "### C2D WARNING: time_design -report_only failed; plain time_design may re-extract and drop the SPEF (see probe)"
            c2d::try "time $v (no -report_only)" { time_design -post_route -report_dir $out/timing_$v -report_prefix $v }
        }
        c2d::try "power $v" { report_power -out_file $out/power_$v.rpt }
        # for C and RC the probe cap must be above base, else the SPEF was not used for timing
        c2d::try "probe $v" { puts "### C2D 3D: probe $v [get_db $probe .name] cap [get_db $probe .total_capacitance_max_rise] (base $c_base)" }
    }
    if {![c2d::try "restore base spef" { read_parasitics -spef_files $out/3d_base.spef }]} {
        c2d::try "restore base spefIn" { eval_legacy "spefIn $out/3d_base.spef" }
    }
}
