#####################################################################
# c2dflow pnr3d: ADAM's power grid on both tiers.
# Tier 1 runs cu-adam-flow pnr/scripts/power_route.tcl as is (M1/M2 rails,
# M3..M7 stripes). Tier 2 runs a copy with every layer and via-rule name
# given the _T suffix and the bottom/top layer pairs swapped, because the
# tier-2 stack is upside down in the merged LEF (M2_T sits below M1_T).
# Only routing resources matter here (no IR analysis): the point is that the
# 3D tiers lose the same tracks to power as the 2D design does.
#####################################################################

set adam_pg ../../pnr/scripts/power_route.tcl

c2d::try "tier-1 power grid" { source $adam_pg }

set fh [open $adam_pg r]
set txt [read $fh]
close $fh
# layer names M1..M9 -> M1_T..M9_T (whole words only; via-rule names like M6_M5wide... are not words here)
regsub -all {\mM([1-9])\M} $txt {M\1_T} txt
# via-rule names M6_M5widePWR1p152 -> M6_M5widePWR1p152_T (make3d_lef.py renames tier-2 rules this way)
regsub -all {\m(M[1-9]_M[1-9]\w*)} $txt {\1_T} txt
# bottom/top pairs: in the merged stack, tier-2 "bottom" is the higher-numbered layer,
# so swap the option names (same effect as swapping their values)
set txt [string map {stacked_via_bottom_layer stacked_via_top_layer
                     stacked_via_top_layer    stacked_via_bottom_layer
                     -bottom_layer            -top_layer
                     -top_layer               -bottom_layer} $txt]
set fh [open ../output/power_route_tier2.tcl w]
puts $fh $txt
close $fh
c2d::try "tier-2 power grid" { source ../output/power_route_tier2.tcl }
