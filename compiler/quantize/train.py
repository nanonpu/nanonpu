"""Train the demo digit classifier and record its float32 baseline
accuracy — see docs/jira.md NAN-71.

    python3 compiler/quantize/train.py

Downloads MNIST into compiler/quantize/data/ (gitignored) on first run,
trains a few epochs, evaluates on the test set, and saves the trained
weights to compiler/quantize/baseline_fp32.pt (gitignored -- NAN-72's
quantization/export script is what produces the small, committed int8
blobs; this checkpoint is laptop-local training output, not a build
artifact).
"""

import pathlib

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import datasets, transforms

from model import DigitClassifier, weight_bytes

HERE = pathlib.Path(__file__).parent
DATA_DIR = HERE / "data"
CHECKPOINT_PATH = HERE / "baseline_fp32.pt"

EPOCHS = 5
BATCH_SIZE = 128
LR = 1e-3
SEED = 0


def get_mnist_datasets():
    transform = transforms.ToTensor()
    train_set = datasets.MNIST(root=DATA_DIR, train=True, download=True, transform=transform)
    test_set = datasets.MNIST(root=DATA_DIR, train=False, download=True, transform=transform)
    return train_set, test_set


def evaluate(model: DigitClassifier, test_set) -> float:
    model.eval()
    test_loader = DataLoader(test_set, batch_size=512, shuffle=False)
    correct = 0
    with torch.no_grad():
        for images, labels in test_loader:
            preds = model(images).argmax(dim=1)
            correct += (preds == labels).sum().item()
    return correct / len(test_set)


def train_model() -> tuple[DigitClassifier, float]:
    """Train from scratch; returns the model and its float32 test accuracy.
    Used both by this script's __main__ and, when no checkpoint is on
    disk, by quantize.py (NAN-72) so quantization always has a model to
    work from without duplicating the training loop."""
    torch.manual_seed(SEED)
    train_set, test_set = get_mnist_datasets()
    train_loader = DataLoader(train_set, batch_size=BATCH_SIZE, shuffle=True)

    model = DigitClassifier()
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)

    model.train()
    for epoch in range(EPOCHS):
        total_loss = 0.0
        for images, labels in train_loader:
            optimizer.zero_grad()
            logits = model(images)
            loss = F.cross_entropy(logits, labels)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * images.size(0)
        print(f"epoch {epoch + 1}/{EPOCHS}: train loss {total_loss / len(train_set):.4f}")

    accuracy = evaluate(model, test_set)
    return model, accuracy


def load_or_train_model() -> DigitClassifier:
    """What quantize.py calls: load the committed-workflow checkpoint if
    one is sitting on disk from a previous `train.py` run, else train a
    fresh one (so this never hard-depends on a gitignored artifact)."""
    model = DigitClassifier()
    if CHECKPOINT_PATH.exists():
        model.load_state_dict(torch.load(CHECKPOINT_PATH, weights_only=True))
        return model
    trained, _ = train_model()
    return trained


def main() -> None:
    model, accuracy = train_model()
    _, test_set = get_mnist_datasets()

    n_weight_bytes = weight_bytes()
    print(f"test accuracy: {accuracy:.4f} ({round(accuracy * len(test_set))}/{len(test_set)})")
    print(f"weight bytes (int8, fc1+fc2): {n_weight_bytes} ({n_weight_bytes / 1024:.1f} KiB "
          f"of the 64 KiB main-memory budget)")

    torch.save(model.state_dict(), CHECKPOINT_PATH)
    print(f"saved weights to {CHECKPOINT_PATH}")


if __name__ == "__main__":
    main()
