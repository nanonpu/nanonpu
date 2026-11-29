"""The demo digit-classifier model — see docs/prd.md §3's locked demo-
workload decision and docs/jira.md NAN-71.

Deliberately just two nn.Linear layers with a ReLU between them: matmul +
bias-add + one activation function is exactly the op set the compiler
frontend is scoped to parse (prd.md §3, §9 top risk #3) -- no conv, no
pooling, nothing the frontend would need widening to handle.
"""

import torch
import torch.nn as nn

INPUT_DIM = 28 * 28
HIDDEN_DIM = 16
NUM_CLASSES = 10


class DigitClassifier(nn.Module):
    def __init__(self, hidden_dim: int = HIDDEN_DIM):
        super().__init__()
        self.fc1 = nn.Linear(INPUT_DIM, hidden_dim)
        self.relu = nn.ReLU()
        self.fc2 = nn.Linear(hidden_dim, NUM_CLASSES)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x.view(x.size(0), -1)
        x = self.relu(self.fc1(x))
        return self.fc2(x)  # raw logits; the predicted digit is argmax


def weight_bytes(hidden_dim: int = HIDDEN_DIM) -> int:
    """Size of fc1.weight + fc2.weight at 1 byte/element (post-quantization,
    int8) -- the number that matters for the 64 KiB main-memory budget."""
    fc1 = INPUT_DIM * hidden_dim
    fc2 = hidden_dim * NUM_CLASSES
    return fc1 + fc2
