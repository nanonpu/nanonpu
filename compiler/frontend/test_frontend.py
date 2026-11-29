"""Tests for the compiler frontend — see docs/jira.md NAN-73."""

import json
import pathlib

import numpy as np
import pytest

from frontend import FrontendError, parse
from ir import ARGMAX, BIAS_ADD, CPU, MATMUL, NPU, RELU

# Anchored to this file's location, not pytest's invocation cwd.
REAL_EXPORT_DIR = pathlib.Path(__file__).parent / ".." / "quantize" / "export"


def write_export(tmp_path, metadata: dict, blobs: dict[str, np.ndarray]):
    for name, arr in blobs.items():
        arr.tofile(tmp_path / name)
    with open(tmp_path / "metadata.json", "w") as f:
        json.dump(metadata, f)
    return tmp_path


def minimal_valid_export(tmp_path):
    """A tiny but complete, self-consistent export: matmul -> bias_add ->
    relu -> matmul -> bias_add -> argmax, matching the demo model's shape."""
    w1 = np.array([[1, 2], [3, 4]], dtype=np.int8)  # [in=2, out=2]
    b1 = np.array([10, 20], dtype=np.int32)
    w2 = np.array([[5], [6]], dtype=np.int8)  # [in=2, out=1]
    b2 = np.array([1], dtype=np.int32)

    metadata = {
        "op_graph": [
            {"op": "matmul", "name": "fc1", "offload": "npu", "input": "input", "weight": "w1.bin"},
            {"op": "bias_add", "name": "fc1_bias", "offload": "cpu", "bias": "b1.bin"},
            {"op": "relu", "name": "fc1_relu", "offload": "cpu"},
            {"op": "matmul", "name": "fc2", "offload": "npu", "input": "hidden", "weight": "w2.bin"},
            {"op": "bias_add", "name": "fc2_bias", "offload": "cpu", "bias": "b2.bin"},
            {"op": "argmax", "name": "predicted_digit", "offload": "cpu"},
        ],
        "tensors": {
            "input": {"shape": [2], "dtype": "int8", "scale": 0.1, "zero_point": 0},
            "w1.bin": {"shape": [2, 2], "dtype": "int8", "scale": 0.1, "zero_point": 0},
            "b1.bin": {"shape": [2], "dtype": "int32", "scale": 0.01, "zero_point": 0},
            "hidden": {"shape": [2], "dtype": "int8", "scale": 0.2, "zero_point": 0},
            "w2.bin": {"shape": [2, 1], "dtype": "int8", "scale": 0.1, "zero_point": 0},
            "b2.bin": {"shape": [1], "dtype": "int32", "scale": 0.02, "zero_point": 0},
        },
    }
    return write_export(tmp_path, metadata, {"w1.bin": w1, "b1.bin": b1, "w2.bin": w2, "b2.bin": b2})


# ---------------------------------------------------------------------------
# Against the real, committed NAN-72 export
# ---------------------------------------------------------------------------


def test_parses_real_export():
    module = parse(REAL_EXPORT_DIR)
    kinds = [op.kind for op in module.ops]
    assert kinds == [MATMUL, BIAS_ADD, RELU, MATMUL, BIAS_ADD, ARGMAX]
    offloads = [op.offload for op in module.ops]
    assert offloads == [NPU, CPU, CPU, NPU, CPU, CPU]


def test_real_export_weight_data_matches_on_disk_bytes():
    module = parse(REAL_EXPORT_DIR)
    w1 = module.tensors["fc1_weight_int8.bin"]
    assert w1.data is not None
    assert w1.data.shape == (784, 16)
    assert w1.data.dtype == np.int8
    raw = np.fromfile(REAL_EXPORT_DIR / "fc1_weight_int8.bin", dtype=np.int8)
    assert np.array_equal(w1.data.reshape(-1), raw)


def test_real_export_activation_tensors_have_no_data():
    module = parse(REAL_EXPORT_DIR)
    assert module.tensors["input"].data is None
    assert module.tensors["hidden"].data is None


def test_real_export_matmul_ops_reference_their_declared_input():
    """Regression test for a naming bug this ticket found and fixed in
    quantize.py: op_graph's matmul.input must match an actual key in
    the tensors table, not an undeclared name like "input_q"."""
    module = parse(REAL_EXPORT_DIR)
    matmuls = [op for op in module.ops if op.kind == MATMUL]
    assert matmuls[0].inputs[0] == "input"
    assert matmuls[1].inputs[0] == "hidden"
    for op in matmuls:
        assert op.inputs[0] in module.tensors


# ---------------------------------------------------------------------------
# Synthetic export: the minimal valid shape, and every rejection path
# ---------------------------------------------------------------------------


def test_minimal_valid_export_parses(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    module = parse(export_dir)
    assert len(module.ops) == 6
    assert module.tensors["w1.bin"].data.tolist() == [[1, 2], [3, 4]]


def _load_metadata(tmp_path):
    with open(tmp_path / "metadata.json") as f:
        return json.load(f)


def test_rejects_unrecognized_op_kind(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"].insert(0, {"op": "conv2d", "name": "mystery", "offload": "npu"})
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="unrecognized op kind"):
        parse(export_dir)


def test_rejects_unrecognized_offload(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"][0]["offload"] = "gpu"
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="offload target"):
        parse(export_dir)


def test_rejects_nonzero_zero_point(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["tensors"]["input"]["zero_point"] = 5
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="zero_point"):
        parse(export_dir)


def test_rejects_unknown_dtype(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["tensors"]["input"]["dtype"] = "uint16"
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="dtype"):
        parse(export_dir)


def test_rejects_matmul_missing_weight(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    del metadata["op_graph"][0]["weight"]
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="missing weight"):
        parse(export_dir)


def test_rejects_matmul_weight_not_in_tensors(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"][0]["weight"] = "nonexistent.bin"
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="not in tensors"):
        parse(export_dir)


def test_rejects_matmul_input_mismatched_name(tmp_path):
    """The exact bug this ticket found: op_graph referencing an input
    tensor name the tensors table never declares."""
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"][0]["input"] = "input_q"  # not a key in tensors
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="not in tensors"):
        parse(export_dir)


def test_rejects_bias_add_missing_bias(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    del metadata["op_graph"][1]["bias"]
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="missing bias"):
        parse(export_dir)


def test_rejects_bias_tensor_wrong_dtype(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["tensors"]["b1.bin"]["dtype"] = "int8"
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    # Rewrite the blob so its byte count still matches the (wrong) dtype's
    # declared shape -- otherwise the on-disk-size check fires first and
    # masks the dtype check this test is actually after.
    np.array([10, 20], dtype=np.int8).tofile(export_dir / "b1.bin")
    with pytest.raises(FrontendError, match="must be int32"):
        parse(export_dir)


def test_rejects_weight_tensor_wrong_dtype(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["tensors"]["w1.bin"]["dtype"] = "int32"
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    np.array([[1, 2], [3, 4]], dtype=np.int32).tofile(export_dir / "w1.bin")
    with pytest.raises(FrontendError, match="must be int8"):
        parse(export_dir)


def test_rejects_empty_op_graph(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"] = []
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="empty"):
        parse(export_dir)


def test_rejects_op_graph_not_ending_in_argmax(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["op_graph"].pop()  # drop the trailing argmax
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="argmax"):
        parse(export_dir)


def test_rejects_blob_size_mismatching_declared_shape(tmp_path):
    export_dir = minimal_valid_export(tmp_path)
    metadata = _load_metadata(export_dir)
    metadata["tensors"]["w1.bin"]["shape"] = [2, 99]  # on-disk blob is 2x2
    with open(export_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)
    with pytest.raises(FrontendError, match="doesn't match"):
        parse(export_dir)
