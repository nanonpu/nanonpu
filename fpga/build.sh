#!/usr/bin/env bash
# Build the Basys 3 bitstream (needs Vivado on PATH). See fpga/build.tcl.
#   bash fpga/build.sh            # bakes software/programs/build/hello.hex
#   bash fpga/build.sh <program>  # another image from software/programs/build/
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# -gt 0 ]]; then
    vivado -mode batch -source build.tcl -tclargs "$1"
else
    vivado -mode batch -source build.tcl
fi
