#!/bin/tcsh
# c2dflow pnr3d: same launcher as cu-adam-flow pnr/work/run_innovus.tcsh
innovus -stylus -wait 600 -files $1 -log ./$2.log
