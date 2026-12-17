# c2dflow: after ADAM's init_design (tech/mmmc.tcl is loaded).
# 2D run:  RC scale 1.0.   C2D run: RC scale RC_SCALE (0.707), the Compact-2D step.
# RC_MODE=lef also moves ADAM's three delay corners onto LEF-RC corners.
source [file join [file dirname [info script]] .. c2d_settings.tcl]
source [file join [file dirname [info script]] .. c2d_procs.tcl]

file mkdir $::iv::reportDir
# a failure here must never stop ADAM's import: report it and go on
if {[catch {c2d::set_views} err]} { puts "### C2D WARNING (set_views): $err" }
if {[catch {c2d::setup_rc $::c2d::RC_SCALE $::c2d::RC_MODE $::iv::reportDir/c2d_rc_corners.rpt} err]} {
    puts "### C2D WARNING (setup_rc): $err"
}
