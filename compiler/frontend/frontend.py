"""Compiler frontend — see docs/jira.md NAN-73, docs/prd.md FR-14, §8.3.

Parses an exported model directory (compiler/quantize/export/'s
metadata.json + its .bin weight/bias blobs) into the internal IR
(ir.IRModule): the op graph, which ops are NPU- vs. CPU-offloaded, and
every tensor's shape/dtype/scale/zero_point -- the minimal program
structure NAN-74's codegen needs to drive inference. Deliberately narrow:
an op, offload target, dtype, or tensor reference this frontend doesn't
recognize is a parse error, not something it tries to handle generically.
"""

import json
import pathlib

import numpy as np

from ir import ARGMAX, BIAS_ADD, KNOWN_DTYPES, KNOWN_OFFLOADS, KNOWN_OPS, MATMUL, RELU, IRModule, OpIR, TensorIR


class FrontendError(ValueError):
    """The exported model's op graph or metadata doesn't match what this
    frontend knows how to parse."""


def _parse_tensors(export_dir: pathlib.Path, metadata: dict) -> dict[str, TensorIR]:
    tensors: dict[str, TensorIR] = {}
    for name, info in metadata["tensors"].items():
        dtype = info["dtype"]
        if dtype not in KNOWN_DTYPES:
            raise FrontendError(f"tensor {name!r}: unknown dtype {dtype!r}")
        if info["zero_point"] != 0:
            # NAN-74+'s codegen only emits the simple raw-int8-matmul +
            # CPU-side bias-add sequence (quantize.py's docstring); that's
            # only correct for zero_point == 0 everywhere. A nonzero
            # zero-point needs correction terms nothing downstream computes.
            raise FrontendError(
                f"tensor {name!r}: zero_point {info['zero_point']} != 0 "
                "not supported by this frontend's codegen path"
            )

        data = None
        if name.endswith(".bin"):
            data = np.fromfile(export_dir / name, dtype=KNOWN_DTYPES[dtype])
            if list(data.shape) != info["shape"] and data.size != int(np.prod(info["shape"])):
                raise FrontendError(
                    f"tensor {name!r}: on-disk size {data.size} doesn't match "
                    f"metadata shape {info['shape']}"
                )
            data = data.reshape(info["shape"])

        tensors[name] = TensorIR(
            name=name,
            shape=info["shape"],
            dtype=dtype,
            scale=info["scale"],
            zero_point=info["zero_point"],
            data=data,
        )
    return tensors


def _parse_ops(op_graph: list[dict], tensors: dict[str, TensorIR]) -> list[OpIR]:
    ops: list[OpIR] = []
    for entry in op_graph:
        kind = entry["op"]
        if kind not in KNOWN_OPS:
            raise FrontendError(f"op {entry.get('name', '?')!r}: unrecognized op kind {kind!r}")

        offload = entry["offload"]
        if offload not in KNOWN_OFFLOADS:
            raise FrontendError(f"op {entry['name']!r}: unrecognized offload target {offload!r}")

        inputs: list[str] = []
        weight = entry.get("weight")
        bias = entry.get("bias")

        if kind == MATMUL:
            if weight is None:
                raise FrontendError(f"matmul {entry['name']!r}: missing weight")
            if weight not in tensors:
                raise FrontendError(f"matmul {entry['name']!r}: weight {weight!r} not in tensors")
            if tensors[weight].dtype != "int8":
                raise FrontendError(f"matmul {entry['name']!r}: weight must be int8")
            input_name = entry.get("input")
            if input_name is None:
                raise FrontendError(f"matmul {entry['name']!r}: missing input")
            if input_name not in tensors:
                raise FrontendError(f"matmul {entry['name']!r}: input {input_name!r} not in tensors")
            if tensors[input_name].dtype != "int8":
                raise FrontendError(f"matmul {entry['name']!r}: input must be int8")
            inputs.append(input_name)
            inputs.append(weight)
        elif kind == BIAS_ADD:
            if bias is None:
                raise FrontendError(f"bias_add {entry['name']!r}: missing bias")
            if bias not in tensors:
                raise FrontendError(f"bias_add {entry['name']!r}: bias {bias!r} not in tensors")
            if tensors[bias].dtype != "int32":
                raise FrontendError(f"bias_add {entry['name']!r}: bias must be int32")
            inputs.append(bias)
        elif kind == RELU:
            pass  # no extra tensor references
        elif kind == ARGMAX:
            pass

        ops.append(
            OpIR(
                kind=kind,
                name=entry["name"],
                offload=offload,
                inputs=inputs,
                output=entry.get("output"),
                weight=weight,
                bias=bias,
            )
        )

    if not ops:
        raise FrontendError("op graph is empty")
    if ops[-1].kind != ARGMAX:
        raise FrontendError("the last op must be argmax (the predicted-digit output)")

    return ops


def parse(export_dir: pathlib.Path | str) -> IRModule:
    export_dir = pathlib.Path(export_dir)
    with open(export_dir / "metadata.json") as f:
        metadata = json.load(f)

    tensors = _parse_tensors(export_dir, metadata)
    ops = _parse_ops(metadata["op_graph"], tensors)
    return IRModule(ops=ops, tensors=tensors)
