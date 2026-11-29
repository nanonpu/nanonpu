# Demo model baseline (NAN-71)

Architecture: `DigitClassifier` (`model.py`) — a two-layer MLP, no conv or
pooling, matching the compiler frontend's narrow op scope (matmul + bias-add
+ ReLU only): `784 → 16 (ReLU) → 10` logits, predicted digit = argmax.

Trained with `train.py` (MNIST, 5 epochs, Adam, lr=1e-3, seed=0).

| Metric | Value |
|---|---|
| Test accuracy (float32) | **93.61%** (9361/10000) |
| Weight bytes (int8, fc1+fc2) | 12,704 B (**12.4 KiB**) |
| 64 KiB main-memory budget used | ~19% |

12.4 KiB of weights leaves roughly 51.6 KiB for the program, stack, and a
test digit image (784 B) — comfortably inside the 64 KiB window (PRD §3's
demo-workload decision).

This is the float32 baseline NAN-72's post-training int8 quantization gets
checked against (NFR-06: quantized accuracy must not regress below a
documented floor relative to this number).

## Quantized result (NAN-72)

Per-tensor symmetric int8 quantization (`quantize.py`, scheme details in
its module docstring): weights, biases, and activations all quantized
with `zero_point = 0` throughout, chosen specifically because the NPU's
register contract (`interface_spec.md` §8) runs a raw int8×int8→int32
accumulation with no zero-point correction terms.

| Metric | Value |
|---|---|
| Test accuracy (quantized int8) | **93.58%** (9358/10000) |
| Accuracy delta vs. float32 | **−0.03 pp** |
| Documented regression floor (NFR-06) | 2 pp |

Export (`export/`): `fc1_weight_int8.bin`, `fc1_bias_int32.bin`,
`fc2_weight_int8.bin`, `fc2_bias_int32.bin`, `metadata.json` (per-tensor
scale/zero-point, op graph order, NPU- vs. CPU-offloaded ops — matching
`prd.md` §8.3). Total export size: ~16.8 KiB.
