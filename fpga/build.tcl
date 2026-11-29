set fpga_dir [file dirname [file normalize [info script]]]
set rtl_dir [file join $fpga_dir .. rtl]
set output_dir [file join $fpga_dir build]
file mkdir $output_dir
read_verilog -sv [list [file join $rtl_dir uart_rx.sv] [file join $rtl_dir uart_tx.sv] [file join $rtl_dir fpga_top.sv]]
read_xdc [file join $fpga_dir constraints.xdc]
synth_design -top fpga_top -part xc7a35tcpg236-1
opt_design
place_design
route_design
report_timing_summary -file [file join $output_dir timing.rpt]
write_bitstream -force [file join $output_dir fpga_top.bit]
