# Basys 3 pin assignments from Digilent's Basys-3-Master.xdc.
set_property -dict {PACKAGE_PIN W5 IOSTANDARD LVCMOS33} [get_ports clk_ext]
create_clock -name sys_clk -period 10.000 [get_ports clk_ext]
# 25 MHz CPU clock = clk_ext / 4 from fpga_top's divider (NAN-60). The core
# uses both of its edges, so each half-cycle (20 ns) is checked.
create_generated_clock -name clk_cpu -source [get_ports clk_ext] -divide_by 4 \
    [get_pins {clk_div_reg[1]/Q}]
set_property -dict {PACKAGE_PIN U18 IOSTANDARD LVCMOS33} [get_ports rst_btn]
set_property -dict {PACKAGE_PIN B18 IOSTANDARD LVCMOS33} [get_ports uart_rx_pin]
set_property -dict {PACKAGE_PIN A18 IOSTANDARD LVCMOS33} [get_ports uart_tx_pin]

set_property IOSTANDARD LVCMOS33 [get_ports {led[*]}]
set led_pins {U16 E19 U19 V19 W18 U15 U14 V14 V13 V3 W3 U3 P3 N3 P1 L1}
for {set index 0} {$index < [llength $led_pins]} {incr index} {
    set_property PACKAGE_PIN [lindex $led_pins $index] [get_ports [format {led[%d]} $index]]
}

set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CFGBVS VCCO [current_design]
