# Synthesize and implement a top level (default: the PFB channelizer) and write
# utilization and timing reports to build/vivado/<top>/<part>/.
#
#   vivado -mode batch -source scripts/vivado_synth.tcl                       (Artix-7)
#   vivado -mode batch -source scripts/vivado_synth.tcl -tclargs xck26-sfvc784-2LV-c  (Kria K26)
#
# Out-of-context run: no pin constraints needed. Clock target 100 MHz (10 ns),
# override with a second argument, e.g. -tclargs xck26-sfvc784-2LV-c 4.0
# Third argument: top level, e.g. -tclargs xc7a35tcpg236-1 10.0 drone_detector

set part   [expr {[llength $argv] > 0 ? [lindex $argv 0] : "xc7a35tcpg236-1"}]
set period [expr {[llength $argv] > 1 ? [lindex $argv 1] : 10.0}]
set top    [expr {[llength $argv] > 2 ? [lindex $argv 2] : "pfb_channelizer"}]
set out    build/vivado/$top/$part
file mkdir $out

# $readmemh paths must be absolute: Vivado resolves relative ones from its run folder.
set mem [file normalize rtl/mem]

read_verilog -sv [concat rtl/detector_pkg.sv [lsearch -all -inline -not [glob rtl/*.sv] *_pkg.sv]]

# Clock constraint read before synthesis so synthesis is timing-driven too
set fh [open $out/clock.xdc w]
puts $fh "create_clock -name clk -period $period \[get_ports clk\]"
close $fh
read_xdc -mode out_of_context $out/clock.xdc

synth_design -top $top -part $part -mode out_of_context \
             -generic "MEM_DIR=\"$mem\""
report_utilization -file $out/utilization_synth.rpt

opt_design
place_design
route_design
report_utilization    -file $out/utilization.rpt
report_timing_summary -file $out/timing_summary.rpt -max_paths 5
# Worst path into each distinct endpoint, so paths other than the single slowest show up
report_timing -max_paths 40 -nworst 1 -unique_pins -sort_by group -file $out/timing_paths.rpt
report_utilization -hierarchical -file $out/utilization_by_module.rpt

puts "\nReports written to $out/"
set fh [open $out/utilization.rpt r]
foreach line [split [read $fh] "\n"] {
  if {[regexp {LUTs|Registers|DSPs|Block RAM Tile|RAMB} $line]} { puts $line }
}
close $fh
# Max clock: scale the worst path's delay by period/requirement, which also
# handles half-cycle (rising-to-falling edge) paths.
set p   [get_timing_paths -max_paths 1 -nworst 1 -setup]
set wns [get_property SLACK $p]
set req [get_property REQUIREMENT $p]
set need [expr {($req - $wns) * $period / $req}]
set fmax [expr {1000.0 / $need}]
puts [format "Worst setup slack %.3f ns on a %.1f ns path -> estimated max clock %.1f MHz" $wns $req $fmax]
set fh [open $out/fmax.txt w]
puts $fh [format "vivado %s\npart %s\nperiod_ns %.3f\nwns_ns %.3f\nfmax_mhz %.1f" [version -short] $part $period $wns $fmax]
close $fh
