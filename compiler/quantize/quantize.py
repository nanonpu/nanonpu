"""Post-training int8 quantization + export for the demo model — see
docs/jira.md NAN-72, docs/prd.md FR-13 and §8.3.

    python3 compiler/quantize/quantize.py

Loads (or trains, if no checkpoint exists) the float32 DigitClassifier
(NAN-71), quantizes every weight/activation tensor per-tensor to int8,
exports flat binary blobs + a JSON metadata header matching §8.3 into
compiler/quantize/export/, and reports the quantized model's test
accuracy against the float32 baseline (NFR-06).

Quantization scheme (a deliberate design choice, not forced by §8.3):
**symmetric**, zero_point = 0, everywhere -- weights, biases, and
activations alike. interface_spec.md §8's NPU register contract runs a
*raw* int8 x int8 -> int32 accumulation with no zero-point correction
terms ("writes fresh sums ... without applying requantization"); an
asymmetric (nonzero zero-point) scheme would need cross-term corrections
the NPU hardware doesn't do. Symmetric quantization sidesteps that
entirely: int8 x int8 directly equals the true product up to the two
tensors' scales, with no extra terms, which is what makes a bias-add +
ReLU in between matmuls (CPU-side ops) and an NPU-side raw matmul
compose correctly.
"""

import json
import pathlib

import numpy as np
import torch

from model import HIDDEN_DIM, INPUT_DIM, NUM_CLASSES
from train import evaluate, get_mnist_datasets, load_or_train_model

HERE = pathlib.Path(__file__).parent
EXPORT_DIR = HERE / "export"

CALIBRATION_SAMPLES = 1000
INT8_MAX = 127  # symmetric range: [-127, 127], zero_point always 0


def quantize_tensor_symmetric(tensor: torch.Tensor) -> tuple[np.ndarray, float]:
    """Per-tensor symmetric int8 quantization. Returns (int8 array, scale)."""
    max_abs = tensor.abs().max().item()
    scale = max_abs / INT8_MAX if max_abs > 0 else 1.0
    q = torch.clamp(torch.round(tensor / scale), -INT8_MAX, INT8_MAX).to(torch.int8)
    return q.numpy(), scale


def quantize_bias(bias: torch.Tensor, bias_scale: float) -> np.ndarray:
    q = torch.round(bias / bias_scale).to(torch.int32)
    return q.numpy()


def calibrate_activation_scale(values: torch.Tensor) -> float:
    max_abs = values.abs().max().item()
    return max_abs / INT8_MAX if max_abs > 0 else 1.0


def quantized_forward(
    images: np.ndarray,
    w1_q: np.ndarray,
    b1_q: np.ndarray,
    scale_b1: float,
    w2_q: np.ndarray,
    b2_q: np.ndarray,
    scale_b2: float,
    input_scale: float,
    hidden_scale: float,
) -> np.ndarray:
    """int8-in, int8-weights, int32-accumulate forward pass -- the same
    arithmetic the NPU's raw matmul + a CPU bias-add/ReLU/requantize would
    produce. images: float32 [N, 784] in [0, 1] (as torchvision's ToTensor
    gives), quantized as-is (not centered -- MNIST pixels are already
    non-negative, same as the post-ReLU hidden activation, so zero_point=0
    needs no offset folded into the bias; centering would shift the
    matmul's result by a constant the bias doesn't account for). Returns
    int32 logits, [N, 10] (argmax is scale-invariant, so the final
    dequantization is skipped)."""
    x_q = np.clip(np.round(images / input_scale), -INT8_MAX, INT8_MAX).astype(np.int8)

    acc1 = x_q.astype(np.int32) @ w1_q.astype(np.int32) + b1_q  # [N, HIDDEN_DIM]
    hidden_f = acc1.astype(np.float32) * scale_b1
    hidden_f = np.maximum(hidden_f, 0.0)  # ReLU
    hidden_q = np.clip(np.round(hidden_f / hidden_scale), -INT8_MAX, INT8_MAX).astype(np.int8)

    acc2 = hidden_q.astype(np.int32) @ w2_q.astype(np.int32) + b2_q  # [N, NUM_CLASSES]
    return acc2


def main() -> None:
    model = load_or_train_model()
    model.eval()

    train_set, test_set = get_mnist_datasets()
    fp32_accuracy = evaluate(model, test_set)

    # -- Calibration: representative inputs through the float32 model to
    # pick activation scales (not computed on-device, per §8.3). --------
    calib_images = torch.stack([train_set[i][0] for i in range(CALIBRATION_SAMPLES)])
    calib_flat = calib_images.view(CALIBRATION_SAMPLES, -1)
    input_scale = calibrate_activation_scale(calib_flat)
    with torch.no_grad():
        hidden_calib = model.relu(model.fc1(calib_flat))
    hidden_scale = calibrate_activation_scale(hidden_calib)

    # -- Quantize weights/biases. fc1.weight/fc2.weight are stored
    # [out_features, in_features] (PyTorch's nn.Linear convention); the
    # NPU's A(MxK) x B(KxN) = C(MxN) contract wants B as [in, out] for a
    # 1xIN input row vector, so we export the *transpose*. ---------------
    w1_q, w1_scale = quantize_tensor_symmetric(model.fc1.weight.detach().t().contiguous())
    w2_q, w2_scale = quantize_tensor_symmetric(model.fc2.weight.detach().t().contiguous())

    scale_b1 = input_scale * w1_scale
    scale_b2 = hidden_scale * w2_scale
    b1_q = quantize_bias(model.fc1.bias.detach(), scale_b1)
    b2_q = quantize_bias(model.fc2.bias.detach(), scale_b2)

    # -- Quantized-model accuracy (NFR-06): simulate the int8 forward pass
    # over the whole test set and compare to the float32 baseline. -------
    test_images = torch.stack([test_set[i][0] for i in range(len(test_set))]).view(len(test_set), -1).numpy()
    test_labels = np.array([test_set[i][1] for i in range(len(test_set))])
    logits_q = quantized_forward(
        test_images, w1_q, b1_q, scale_b1, w2_q, b2_q, scale_b2, input_scale, hidden_scale
    )
    preds_q = logits_q.argmax(axis=1)
    quantized_accuracy = float((preds_q == test_labels).mean())

    # -- Export: flat binary blobs + JSON metadata (docs/prd.md §8.3). ---
    EXPORT_DIR.mkdir(exist_ok=True)
    w1_q.tofile(EXPORT_DIR / "fc1_weight_int8.bin")
    b1_q.tofile(EXPORT_DIR / "fc1_bias_int32.bin")
    w2_q.tofile(EXPORT_DIR / "fc2_weight_int8.bin")
    b2_q.tofile(EXPORT_DIR / "fc2_bias_int32.bin")

    metadata = {
        "op_graph": [
            {"op": "matmul", "name": "fc1", "offload": "npu",
             "input": "input_q", "weight": "fc1_weight_int8.bin",
             "weight_shape": list(w1_q.shape), "output": "fc1_acc"},
            {"op": "bias_add", "name": "fc1_bias", "offload": "cpu",
             "bias": "fc1_bias_int32.bin", "bias_shape": list(b1_q.shape)},
            {"op": "relu", "name": "fc1_relu", "offload": "cpu"},
            {"op": "matmul", "name": "fc2", "offload": "npu",
             "input": "hidden_q", "weight": "fc2_weight_int8.bin",
             "weight_shape": list(w2_q.shape), "output": "fc2_acc"},
            {"op": "bias_add", "name": "fc2_bias", "offload": "cpu",
             "bias": "fc2_bias_int32.bin", "bias_shape": list(b2_q.shape)},
            {"op": "argmax", "name": "predicted_digit", "offload": "cpu"},
        ],
        "tensors": {
            "input": {
                "shape": [INPUT_DIM],
                "dtype": "int8",
                "scale": input_scale,
                "zero_point": 0,
                "note": "pixel value in [0,1], quantized as-is (non-negative, zero_point=0)",
            },
            "fc1_weight_int8.bin": {
                "shape": [INPUT_DIM, HIDDEN_DIM],
                "dtype": "int8",
                "scale": w1_scale,
                "zero_point": 0,
                "note": "transposed from nn.Linear's [out,in] to [in,out] for the NPU's A*B convention",
            },
            "fc1_bias_int32.bin": {
                "shape": [HIDDEN_DIM],
                "dtype": "int32",
                "scale": scale_b1,
                "zero_point": 0,
                "note": "scale == input.scale * fc1_weight.scale",
            },
            "hidden": {
                "shape": [HIDDEN_DIM],
                "dtype": "int8",
                "scale": hidden_scale,
                "zero_point": 0,
                "note": "post-ReLU activation, requantized from the fc1 dequantized output",
            },
            "fc2_weight_int8.bin": {
                "shape": [HIDDEN_DIM, NUM_CLASSES],
                "dtype": "int8",
                "scale": w2_scale,
                "zero_point": 0,
                "note": "transposed from nn.Linear's [out,in] to [in,out]",
            },
            "fc2_bias_int32.bin": {
                "shape": [NUM_CLASSES],
                "dtype": "int32",
                "scale": scale_b2,
                "zero_point": 0,
                "note": "scale == hidden.scale * fc2_weight.scale",
            },
        },
        "quantization_scheme": "per-tensor symmetric (zero_point always 0)",
        "float32_test_accuracy": fp32_accuracy,
        "quantized_test_accuracy": quantized_accuracy,
    }
    with open(EXPORT_DIR / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)

    print(f"float32 test accuracy:   {fp32_accuracy:.4f}")
    print(f"quantized test accuracy: {quantized_accuracy:.4f}")
    print(f"accuracy delta:          {quantized_accuracy - fp32_accuracy:+.4f}")
    print(f"exported to {EXPORT_DIR}/")


if __name__ == "__main__":
    main()
