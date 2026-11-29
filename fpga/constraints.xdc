# FPGA pin constraints — placeholder, see docs/interface_spec.md §9.
# TODO(week 1): fill in once a board is chosen (check DSP count against
# the planned NPU array size first). Format shown is Xilinx XDC; swap for
# the target toolchain's format (e.g. Lattice .pcf / .lpf) if different.

# set_property PACKAGE_PIN <pin> [get_ports clk_ext]
# set_property IOSTANDARD LVCMOS33 [get_ports clk_ext]
# set_property PACKAGE_PIN <pin> [get_ports rst_btn]
# set_property PACKAGE_PIN <pin> [get_ports uart_tx_pin]
# set_property PACKAGE_PIN <pin> [get_ports uart_rx_pin]
# set_property PACKAGE_PIN <pin> [get_ports led]
