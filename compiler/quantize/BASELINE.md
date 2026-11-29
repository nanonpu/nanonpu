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
