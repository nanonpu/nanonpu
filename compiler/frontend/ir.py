"""The compiler's internal IR — see docs/jira.md NAN-73, docs/prd.md FR-14.

Deliberately minimal: the demo model's op graph is a strict linear chain
(no branches, no loops), so the IR is just an ordered list of ops over a
flat tensor table -- not a general dataflow graph. Widening this into
something more general is exactly the scope creep docs/prd.md §9's top
risk #3 warns against; don't.
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np

# The only op kinds this frontend ever produces (docs/prd.md FR-14: "matmul/
# conv, bias-add, a small fixed set of activations"). Anything else in an
# op_graph entry is a parse error, not a silently-skipped op -- unlike
# pyref.py's runtime "unrecognized = NOP" convention, this is compile-time:
# an op this frontend can't lower is a real error to surface now, not an
# input to silently do nothing with.
MATMUL = "matmul"
BIAS_ADD = "bias_add"
RELU = "relu"
ARGMAX = "argmax"
KNOWN_OPS = frozenset({MATMUL, BIAS_ADD, RELU, ARGMAX})

NPU = "npu"
CPU = "cpu"
KNOWN_OFFLOADS = frozenset({NPU, CPU})

KNOWN_DTYPES = {"int8": np.int8, "int32": np.int32}


@dataclass
class TensorIR:
    name: str
    shape: list[int]
    dtype: str  # "int8" or "int32"
    scale: float
    zero_point: int
    # Weight/bias tensors carry their quantized values (loaded from the
    # export's .bin blobs); activation tensors (input/hidden/output) don't
    # have compile-time data -- codegen allocates storage for those.
    data: Optional[np.ndarray] = None


@dataclass
class OpIR:
    kind: str  # one of KNOWN_OPS
    name: str
    offload: str  # one of KNOWN_OFFLOADS
    inputs: list[str]  # tensor names this op reads
    output: Optional[str]  # tensor name this op writes, if any (argmax has none)
    weight: Optional[str] = None  # matmul only: tensor name of the weight
    bias: Optional[str] = None  # bias_add only: tensor name of the bias


@dataclass
class IRModule:
    ops: list[OpIR]
    tensors: dict[str, TensorIR]
