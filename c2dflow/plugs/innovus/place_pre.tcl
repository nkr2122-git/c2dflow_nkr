# c2dflow: start of ADAM's place step. Checks that the RC corners set up in
# import_post (LEF RC, Compact-2D scale) are still in effect after read_db.
source [file join [file dirname [info script]] .. c2d_settings.tcl]
source [file join [file dirname [info script]] .. c2d_procs.tcl]

if {[catch {c2d::ensure_rc place} err]} { puts "### C2D WARNING (ensure_rc place): $err" }
