"""Tiny per-frame classifier trained on a separate simulated calibration scene."""

import io
from functools import lru_cache

import numpy as np
from PIL import Image

from ..world import PADS, Table


def features(table, frame):
    # The first panel is calibrated. Pool chromaticity to reduce effects of shadows.
    with Image.open(io.BytesIO(frame.jpeg_bytes)) as pair:
        pixels = np.asarray(pair, dtype=np.float32)
    out = []
    for xy in PADS.values():
        x, y = table.project(xy)
        patch = pixels[y - 18 : y + 18, x - 18 : x + 18]
        ratios = patch / (1 + patch.sum(axis=2, keepdims=True))
        out.append(ratios.reshape(3, 12, 3, 12, 3).mean(axis=(1, 3)).ravel())
    return np.column_stack((out, np.ones(len(out))))


@lru_cache(maxsize=1)
def calibrate():
    """Ridge regression with balanced classes. Keep fixtures outside test episodes."""
    sample = Table(0, "stage")
    try:
        x, y = [], []
        for label in (None, *PADS):
            if label:
                sample.insert_book(label)
            x.extend(features(sample, sample.frame(1)))
            y.extend(1.0 if pad == label else -1.0 for pad in PADS)
        a, b = np.asarray(x), np.asarray(y)
        weights = np.where(b > 0, 3.0, 1.0)
        aw = a.T * weights
        return np.linalg.solve(aw @ a + 0.01 * np.eye(a.shape[1]), aw @ b)
    finally:
        sample.close()


def predict(table, frame, model):
    scores = features(table, frame) @ model
    return {pad for pad, confidence in zip(PADS, scores, strict=True) if confidence > 0}
