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


def main() -> None:
    torch.manual_seed(SEED)
    device = "cpu"  # this model is tiny; no need for an accelerator

    transform = transforms.ToTensor()
    train_set = datasets.MNIST(root=DATA_DIR, train=True, download=True, transform=transform)
    test_set = datasets.MNIST(root=DATA_DIR, train=False, download=True, transform=transform)
    train_loader = DataLoader(train_set, batch_size=BATCH_SIZE, shuffle=True)
    test_loader = DataLoader(test_set, batch_size=512, shuffle=False)

    model = DigitClassifier().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)

    model.train()
    for epoch in range(EPOCHS):
        total_loss = 0.0
        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad()
            logits = model(images)
            loss = F.cross_entropy(logits, labels)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * images.size(0)
        print(f"epoch {epoch + 1}/{EPOCHS}: train loss {total_loss / len(train_set):.4f}")

    model.eval()
    correct = 0
    with torch.no_grad():
        for images, labels in test_loader:
            images, labels = images.to(device), labels.to(device)
            preds = model(images).argmax(dim=1)
            correct += (preds == labels).sum().item()
    accuracy = correct / len(test_set)

    n_weight_bytes = weight_bytes()
    print(f"test accuracy: {accuracy:.4f} ({correct}/{len(test_set)})")
    print(f"weight bytes (int8, fc1+fc2): {n_weight_bytes} ({n_weight_bytes / 1024:.1f} KiB "
          f"of the 64 KiB main-memory budget)")

    torch.save(model.state_dict(), CHECKPOINT_PATH)
    print(f"saved weights to {CHECKPOINT_PATH}")


if __name__ == "__main__":
    main()
