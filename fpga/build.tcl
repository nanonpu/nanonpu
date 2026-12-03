# Vivado batch build for the Basys 3: the integrated core in fpga_top (NAN-60).
#
#   vivado -mode batch -source fpga/build.tcl                  (runs hello)
#   vivado -mode batch -source fpga/build.tcl -tclargs <prog>  (another program)
#
# <prog> is a memory image built in WSL first:
#   make -C software/programs           -> software/programs/build/<prog>.hex
# It is baked into the block RAM, so the board runs it straight out of reset.
# Outputs in fpga/build/: fpga_top.bit, timing.rpt, utilization.rpt.

set fpga_dir   [file dirname [file normalize [info script]]]
set repo_dir   [file normalize [file join $fpga_dir ..]]
set rtl_dir    [file join $repo_dir rtl]
set output_dir [file join $fpga_dir build]
file mkdir $output_dir

set program [expr {[llength $argv] > 0 ? [lindex $argv 0] : "hello"}]
set hex [file join $repo_dir software programs build "$program.hex"]
if {![file exists $hex]} {
    error "missing $hex: run 'make -C software/programs' in WSL first"
}

# Package first: every module imports nanonpu_pkg.
set sources {nanonpu_pkg alu regfile decoder control pc_fetch branch_unit
             data_mem uart_tx uart_rx mmio mem_arbiter core seg7 fpga_top}
set files {}
foreach s $sources { lappend files [file join $rtl_dir "$s.sv"] }
lappend files [file join $repo_dir npu rtl npu.sv]
read_verilog -sv $files
read_xdc [file join $fpga_dir constraints.xdc]

synth_design -top fpga_top -part xc7a35tcpg236-1 \
    -generic "MEM_INIT_FILE=\"$hex\""
# Timing-driven directives plus physical optimization: with the NPU in
# (NAN-70/80) the half-cycle fetch -> data-port path missed 25 MHz by
# 0.44 ns on default settings (docs/cpu.md).
opt_design -directive Explore
place_design -directive ExtraTimingOpt
phys_opt_design -directive AggressiveExplore
route_design -directive Explore
phys_opt_design -directive AggressiveExplore

report_utilization    -file [file join $output_dir utilization.rpt]
report_timing_summary -file [file join $output_dir timing.rpt]
write_bitstream -force [file join $output_dir fpga_top.bit]

# The two checks every build must pass: 64 KiB main memory landed in block
# RAM (NAN-85: expect 16 x RAMB36; the 32x32 register file in LUT RAM is
# expected and fine), and timing closed at the 25 MHz CPU clock.
set bram [llength [get_cells -hierarchical -filter {REF_NAME =~ RAMB36*}]]
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
puts "nanonpu: program=$program RAMB36=$bram (expect 16) WNS=${wns}ns (must be >= 0)"
if {$bram < 16} { puts "nanonpu: WARNING main memory did not map to block RAM" }
if {$wns < 0}   { puts "nanonpu: WARNING timing NOT met, see fpga/build/timing.rpt" }
