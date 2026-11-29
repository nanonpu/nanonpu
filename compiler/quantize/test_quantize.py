"""Tests for quantize.py — see docs/jira.md NAN-72, docs/prd.md FR-13, §8.3."""

import json

import numpy as np
import pytest
import torch

import quantize as q
from model import HIDDEN_DIM, INPUT_DIM, NUM_CLASSES


def test_quantize_tensor_symmetric_is_zero_point_zero_and_in_range():
    t = torch.tensor([-2.0, -1.0, 0.0, 1.0, 2.0])
    q_arr, scale = q.quantize_tensor_symmetric(t)
    assert q_arr.dtype == np.int8
    assert q_arr.min() >= -127
    assert q_arr.max() <= 127
    # Symmetric: the most negative and most positive inputs map to -127/127.
    assert q_arr[0] == -127  # -2.0, the max-abs value
    assert q_arr[-1] == 127  # 2.0


def test_quantize_tensor_symmetric_all_zero_does_not_divide_by_zero():
    t = torch.zeros(4)
    q_arr, scale = q.quantize_tensor_symmetric(t)
    assert scale == 1.0
    assert (q_arr == 0).all()


def test_quantize_bias_round_trips_within_half_scale():
    bias = torch.tensor([0.2066, -0.2735, 0.4630])
    scale = 1e-5
    q_bias = q.quantize_bias(bias, scale)
    assert q_bias.dtype == np.int32
    dequant = q_bias.astype(np.float64) * scale
    assert np.allclose(dequant, bias.numpy(), atol=scale / 2 + 1e-9)


def test_quantized_forward_matches_float_reference_closely():
    """Hand-built single-layer-equivalent sanity check: quantizing a small
    known matmul+bias+relu+matmul+bias and comparing against the
    unquantized float computation."""
    torch.manual_seed(1)
    w1 = torch.randn(HIDDEN_DIM, INPUT_DIM) * 0.1
    b1 = torch.randn(HIDDEN_DIM) * 0.05
    w2 = torch.randn(NUM_CLASSES, HIDDEN_DIM) * 0.1
    b2 = torch.randn(NUM_CLASSES) * 0.05

    images = torch.rand(20, INPUT_DIM)  # in [0, 1], like MNIST pixels

    # Float reference.
    hidden_f = torch.relu(images @ w1.t() + b1)
    logits_f = (hidden_f @ w2.t() + b2).numpy()

    # Quantize exactly as quantize.py does.
    w1_q, w1_scale = q.quantize_tensor_symmetric(w1.t().contiguous())
    w2_q, w2_scale = q.quantize_tensor_symmetric(w2.t().contiguous())
    input_scale = q.calibrate_activation_scale(images)
    hidden_scale = q.calibrate_activation_scale(hidden_f)
    scale_b1 = input_scale * w1_scale
    scale_b2 = hidden_scale * w2_scale
    b1_q = q.quantize_bias(b1, scale_b1)
    b2_q = q.quantize_bias(b2, scale_b2)

    logits_q_int = q.quantized_forward(
        images.numpy(), w1_q, b1_q, scale_b1, w2_q, b2_q, scale_b2, input_scale, hidden_scale
    )
    logits_q = logits_q_int.astype(np.float64) * scale_b2

    # Argmax should agree on (almost) every sample for well-separated logits.
    assert (logits_q.argmax(axis=1) == logits_f.argmax(axis=1)).mean() >= 0.9
    # And the dequantized values should be in the right ballpark.
    assert np.abs(logits_q - logits_f).mean() < 0.5


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    """Run the real export once per test session (loads the committed-
    workflow checkpoint if present, else trains fresh) and return its
    export directory + metadata."""
    out_dir = tmp_path_factory.mktemp("export")
    orig_export_dir = q.EXPORT_DIR
    q.EXPORT_DIR = out_dir
    try:
        q.main()
    finally:
        q.EXPORT_DIR = orig_export_dir
    with open(out_dir / "metadata.json") as f:
        metadata = json.load(f)
    return out_dir, metadata


def test_export_produces_expected_files(exported):
    out_dir, _ = exported
    for name in (
        "fc1_weight_int8.bin",
        "fc1_bias_int32.bin",
        "fc2_weight_int8.bin",
        "fc2_bias_int32.bin",
        "metadata.json",
    ):
        assert (out_dir / name).exists(), f"missing {name}"


def test_export_blob_sizes_and_dtypes_match_metadata(exported):
    out_dir, metadata = exported
    for name, info in metadata["tensors"].items():
        if not name.endswith(".bin"):
            continue
        data = np.fromfile(out_dir / name, dtype=info["dtype"])
        assert list(data.shape) == info["shape"] or data.size == np.prod(info["shape"]), (
            f"{name}: on-disk size {data.size} doesn't match metadata shape {info['shape']}"
        )


def test_metadata_every_tensor_has_scale_and_zero_point(exported):
    """§8.3: 'per-tensor scale + zero-point for every weight and activation
    tensor.'"""
    _, metadata = exported
    for name, info in metadata["tensors"].items():
        assert "scale" in info, f"{name} missing scale"
        assert "zero_point" in info, f"{name} missing zero_point"
        assert info["zero_point"] == 0  # this project's symmetric scheme


def test_metadata_op_graph_marks_npu_vs_cpu(exported):
    """§8.3: 'op graph order, and which ops are NPU-offloaded vs. CPU-only.'"""
    _, metadata = exported
    offloads = {entry["offload"] for entry in metadata["op_graph"]}
    assert offloads == {"npu", "cpu"}
    npu_ops = [e["op"] for e in metadata["op_graph"] if e["offload"] == "npu"]
    assert npu_ops == ["matmul", "matmul"]


def test_quantized_accuracy_does_not_regress_past_documented_floor(exported):
    """NFR-06: quantized accuracy must not regress below a documented
    floor relative to the float32 baseline. 2 percentage points is the
    floor for this per-tensor symmetric scheme on this tiny model --
    measured delta is usually under 0.1pp (BASELINE.md)."""
    _, metadata = exported
    delta = metadata["quantized_test_accuracy"] - metadata["float32_test_accuracy"]
    assert delta > -0.02, f"quantized accuracy regressed by {-delta:.4f}, exceeding the 2pp floor"
