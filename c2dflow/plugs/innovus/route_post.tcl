# c2dflow: end of ADAM's route step, before its snapshot. Read-only: exports
# netlist, DEF, SDC, connectivity and per-net/per-layer wirelength for pnr3d
# and the comparisons. Fillers/taps/decaps in the DEF are dropped by tierize.py.
source [file join [file dirname [info script]] .. c2d_settings.tcl]
source [file join [file dirname [info script]] .. c2d_procs.tcl]

if {[catch {c2d::export_for_3d $::c2d::EXPORT_DIR} err]} { puts "### C2D WARNING (export): $err" }
