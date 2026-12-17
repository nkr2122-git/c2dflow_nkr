# c2dflow: before ADAM reads the LEFs.
# RC_MODE=lef: swap the course tech LEF (no RC values) for the copy with RC
# filled from tech/rc_asap7.json, so LEF-RC extraction has real numbers.
source [file join [file dirname [info script]] .. c2d_settings.tcl]
source [file join [file dirname [info script]] .. c2d_procs.tcl]

if {$::c2d::RC_MODE eq "lef"} {
    set old [lindex $::gn::LEFLIB 0]
    if {![string match "*tech*" [file tail $old]]} {
        puts "### C2D WARNING: first entry of gn::LEFLIB ($old) does not look like the tech LEF"
    }
    set ::gn::LEFLIB [lreplace $::gn::LEFLIB 0 0 $::c2d::TECH_LEF_RC]
    puts "### C2D: RC_MODE lef: tech LEF $old -> $::c2d::TECH_LEF_RC"
    # ADAM sets design_process_node from iv::node right after this plug.
    # At <= 32 nm, pre-route extraction needs a QRC tech file (IMPEXT-6198),
    # which the LEF RC corners deliberately do not have.
    set lefnode 45
    if {[info exists ::c2d::LEF_NODE]} { set lefnode $::c2d::LEF_NODE }
    puts "### C2D: RC_MODE lef: design_process_node $::iv::node -> $lefnode (LEF-based extraction)"
    set ::iv::node $lefnode
}
