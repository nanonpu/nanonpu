# FPGA pin constraints — placeholder, see docs/interface_spec.md §9.
# Board: Digilent Basys 3 (XC7A35T-1CPG236C), picked in NAN-48. Pin values
# come from Digilent's Basys-3-Master.xdc; filled in by NAN-59 (blink/UART
# echo). clk_ext is the 100 MHz oscillator.

# set_property PACKAGE_PIN <pin> [get_ports clk_ext]
# set_property IOSTANDARD LVCMOS33 [get_ports clk_ext]
# set_property PACKAGE_PIN <pin> [get_ports rst_btn]
# set_property PACKAGE_PIN <pin> [get_ports uart_tx_pin]
# set_property PACKAGE_PIN <pin> [get_ports uart_rx_pin]
# set_property PACKAGE_PIN <pin> [get_ports led]
