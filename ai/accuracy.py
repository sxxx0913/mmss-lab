#!/usr/bin/env python3
"""Accuracy of the count on our own labels, for both models.

First run: saves 30 frames of the video into data/eval/ and writes the template
results/labels.csv with an empty second column. Look through the frames, count
the people on the pitch in each, fill the column, run the script again.

Second run: runs both models on the same frames and writes results/accuracy.csv.

    A = N_ok / N_labelled,  |count - label| <= tolerance        formula (4)

The accuracy is reported at three tolerances. One person is the tolerance of the
classroom example, where a frame holds five to ten people; a rugby frame holds
ten to eighteen, and the platform uses the count to choose a framing and to flag
a crowded area, so the report also gives the tolerance the domain can absorb.

The frames come from the last 20 s; the calibration frames of ai/quantize.py come
from the first 40 s, so the two sets do not overlap.
"""

from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai.detect import Detector  # noqa: E402

VIDEO = ROOT / "data" / "raw.mov"
EVAL = ROOT / "data" / "eval"
LABELS = ROOT / "results" / "labels.csv"
OUT = ROOT / "results" / "accuracy.csv"
MODELS = {"float32": "ssd_mobilenet_v1_12.onnx", "int8": "ssd_mobilenet_v1_12_int8.onnx"}
N_FRAMES = 30
FIRST, LAST = 1300, 1795


def sample_frames() -> list[int]:
    step = (LAST - FIRST) // N_FRAMES
    return [FIRST + i * step for i in range(N_FRAMES)]


def make_frames() -> None:
    EVAL.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(VIDEO))
    for i, idx in enumerate(sample_frames()):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            raise SystemExit(f"frame {idx} not read")
        # 1280x720 keeps the players visible for counting by eye
        cv2.imwrite(str(EVAL / f"{i:02d}.jpg"), cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA))
    cap.release()
    with LABELS.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "label"])
        for i in range(N_FRAMES):
            w.writerow([f"{i:02d}.jpg", ""])
    print(f"saved {N_FRAMES} frames to {EVAL.relative_to(ROOT)}; fill the label column of "
          f"{LABELS.relative_to(ROOT)} and run again")


def read_labels() -> list[tuple[str, int]]:
    rows = []
    with LABELS.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["label"].strip():
                rows.append((r["frame"], int(r["label"])))
    return rows


def main() -> None:
    if not EVAL.exists() or not any(EVAL.glob("*.jpg")):
        make_frames()
        return
    labels = read_labels()
    if len(labels) < N_FRAMES:
        raise SystemExit(f"{len(labels)} of {N_FRAMES} labels filled in {LABELS.relative_to(ROOT)}")

    imgs = [(name, cv2.imread(str(EVAL / name))) for name, _ in labels]
    rows = []
    for model, file in MODELS.items():
        det = Detector(ROOT / "ai" / "models" / file, threads=1)
        det.run(np.zeros((360, 640, 3), dtype=np.uint8))
        counts = [det.run(img)[1] for _, img in imgs]
        truth = [t for _, t in labels]
        err = [abs(c - t) for c, t in zip(counts, truth)]
        row = {"model": model, "n": len(truth),
               "mean_label": round(float(np.mean(truth)), 1),
               "mean_count": round(float(np.mean(counts)), 1),
               "mae": round(float(np.mean(err)), 2)}
        for tol in (1, 2, 3, 4):
            row[f"a_tol{tol}"] = round(sum(e <= tol for e in err) / len(err), 3)
        rows.append(row)
        print(f"{model:8s} mean label {row['mean_label']:5.1f} count {row['mean_count']:5.1f} "
              f"MAE {row['mae']:4.2f}  A(±1) {row['a_tol1']:.2f}  A(±2) {row['a_tol2']:.2f}  "
              f"A(±3) {row['a_tol3']:.2f}  A(±4) {row['a_tol4']:.2f}")

    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
