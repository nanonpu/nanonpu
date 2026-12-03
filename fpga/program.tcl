# Program the Basys 3 over USB-JTAG with fpga/build/fpga_top.bit (NAN-60).
#
#   vivado -mode batch -source fpga/program.tcl
#
# The core runs straight out of configuration, so open the board's COM port
# (115200 8N1) before running this, or press the centre button afterwards.

set fpga_dir [file dirname [file normalize [info script]]]
set bit [file join $fpga_dir build fpga_top.bit]
if {![file exists $bit]} { error "missing $bit: run fpga/build.tcl first" }

open_hw_manager
connect_hw_server
open_hw_target
set device [lindex [get_hw_devices xc7a35t*] 0]
current_hw_device $device
set_property PROGRAM.FILE $bit $device
program_hw_devices $device
puts "nanonpu: programmed [get_property NAME $device] with $bit"
close_hw_target
disconnect_hw_server
close_hw_manager
