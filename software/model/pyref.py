"""RV32I reference model (software interpreter) — see docs/interface_spec.md §10.

TODO(week 1): implement enough of RV32I to run small hand-written test
programs and log every register write, so RTL simulation output can be
diffed against this trace.
"""

from dataclasses import dataclass, field


@dataclass
class CpuState:
    regs: list[int] = field(default_factory=lambda: [0] * 32)
    pc: int = 0
    memory: bytearray = field(default_factory=lambda: bytearray(64 * 1024))

    def write_reg(self, rd: int, value: int) -> None:
        if rd == 0:
            return
        self.regs[rd] = value & 0xFFFFFFFF


def run(program: bytes, max_steps: int = 10_000) -> list[tuple[int, int, int]]:
    """Run `program` starting at pc=0; return a (pc, rd, value) trace of register writes.

    TODO: fetch/decode/execute loop over RV32I. Currently a stub.
    """
    state = CpuState()
    state.memory[: len(program)] = program
    trace: list[tuple[int, int, int]] = []

    # TODO: replace with a real fetch-decode-execute loop.
    return trace


if __name__ == "__main__":
    # TODO: load a small test program and print the trace.
    pass
