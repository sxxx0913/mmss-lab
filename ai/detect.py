#!/usr/bin/env python3
"""ONNX person detector wrapped around the SSD-MobileNet v1 model.

The three stages of an analysis frame are separate methods so that ai/bench.py
can time them apart:

    preprocess(frame)  -> one uint8 NHWC tensor per tile
    infer(tensors)     -> the four raw outputs of the model, per tile
    postprocess(...)   -> person boxes in pixels of the frame, and the count

Why the frame is cut into tiles. The model takes 300x300. A 1920x1080 frame
scaled to that size shrinks a player of 60 px to 9 px, and the detector then
finds 6 or 7 of the 15 people on the pitch. With four tiles of 960x540 the same
player is 17 px and the count comes close to what is visible. The cost is four
inferences per analysis frame instead of one, which still fits the 500 ms budget
of formula (1) (docs/inference.md, "Measurements").

    python ai/detect.py              # ten frames of data/raw.mov, as a check
    python ai/detect.py --frames 30
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "ai" / "models" / "ssd_mobilenet_v1_12.onnx"
VIDEO = ROOT / "data" / "raw.mov"

SIZE = 300              # model input, square
TILES = 2               # 2x2 tiles per frame
PERSON = 1              # class index of "person" in the COCO label map
SCORE_MIN = 0.3         # 0.5 loses half the players (docs/inference.md, "Model")
NMS_IOU = 0.45          # boxes of the same player found in two tiles
ROI_TOP = 0.42          # the pitch starts here; above it are the stand and the building
MAX_DET = 100


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        a1 = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
        a2 = (boxes[rest, 2] - boxes[rest, 0]) * (boxes[rest, 3] - boxes[rest, 1])
        order = rest[inter / (a1 + a2 - inter + 1e-9) <= iou]
    return keep


class Detector:
    """SSD-MobileNet v1 with the pre- and post-processing the model expects."""

    def __init__(self, model_path: Path = MODEL, threads: int = 1) -> None:
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(model_path), sess_options=so, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [o.name for o in self.session.get_outputs()]
        self.threads = threads

    # ---------------------------------------------------------------- stages
    def preprocess(self, frame: np.ndarray):
        """BGR frame -> one 1x300x300x3 uint8 RGB tensor per tile, and the tile origins.

        The export takes uint8 pixels in NHWC order and normalises inside the graph.
        """
        h, w = frame.shape[:2]
        tensors, origins = [], []
        for iy in range(TILES):
            for ix in range(TILES):
                y0, y1 = iy * h // TILES, (iy + 1) * h // TILES
                x0, x1 = ix * w // TILES, (ix + 1) * w // TILES
                tile = cv2.resize(frame[y0:y1, x0:x1], (SIZE, SIZE), interpolation=cv2.INTER_LINEAR)
                tensors.append(cv2.cvtColor(tile, cv2.COLOR_BGR2RGB)[None])
                origins.append((x0, y0, x1 - x0, y1 - y0))
        return tensors, origins

    def infer(self, tensors: list[np.ndarray]):
        return [self.session.run(self.output_names, {self.input_name: t}) for t in tensors]

    def postprocess(self, outputs, origins, frame_shape: tuple):
        """Merge the tiles: person boxes above the threshold, in pixels of the frame."""
        h, w = frame_shape[:2]
        boxes, scores = [], []
        for out, (ox, oy, tw, th) in zip(outputs, origins):
            b, cls, sc, num = out[0][0], out[1][0].astype(np.int32), out[2][0], int(out[3][0])
            for i in range(min(num, MAX_DET)):
                if cls[i] != PERSON or sc[i] < SCORE_MIN:
                    continue
                y0, x0, y1, x1 = b[i]
                boxes.append([ox + x0 * tw, oy + y0 * th, ox + x1 * tw, oy + y1 * th])
                scores.append(float(sc[i]))
        if not boxes:
            return np.empty((0, 5), dtype=np.float32), 0

        boxes = np.asarray(boxes, dtype=np.float32)
        scores = np.asarray(scores, dtype=np.float32)
        keep = _nms(boxes, scores, NMS_IOU)

        result = []
        for i in keep:
            x0, y0, x1, y1 = boxes[i]
            # the camera is fixed: above ROI_TOP is the stand, and a box covering a
            # fifth of the frame is a false positive on the roof rather than a person
            if (y0 + y1) / 2 < ROI_TOP * h or (y1 - y0) * (x1 - x0) > 0.2 * h * w:
                continue
            if (x1 - x0) > 0.5 * w:
                continue
            result.append([x0, y0, x1, y1, scores[i]])
        if not result:
            return np.empty((0, 5), dtype=np.float32), 0
        return np.asarray(result, dtype=np.float32), len(result)

    def run(self, frame: np.ndarray):
        tensors, origins = self.preprocess(frame)
        return self.postprocess(self.infer(tensors), origins, frame.shape)


# --------------------------------------------------------------------- check
def sample(frames: int = 10) -> None:
    """Run the model on the first frames of the video and print what it returns."""
    det = Detector()
    print(f"model      {MODEL.name}")
    print(f"input      {det.input_name} {det.session.get_inputs()[0].type}")
    print(f"outputs    {', '.join(det.output_names)}")

    cap = cv2.VideoCapture(str(VIDEO))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {VIDEO}")
    det.run(np.zeros((360, 640, 3), dtype=np.uint8))     # warm-up
    counts, times = [], []
    for i in range(frames):
        ok, frame = cap.read()
        if not ok:
            break
        t0 = time.perf_counter()
        boxes, count = det.run(frame)
        times.append((time.perf_counter() - t0) * 1000)
        counts.append(count)
        if i < 3:
            first = boxes[0].round(0).tolist() if count else "-"
            print(f"  frame {i}: {count} persons, first box {first}")
    cap.release()
    print(f"ten frames: persons per frame {counts}")
    print(f"mean {np.mean(counts):.1f} persons, {np.median(times):.0f} ms per analysis frame "
          f"({TILES}x{TILES} tiles, {det.threads} thread)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=10)
    args = ap.parse_args()
    sample(args.frames)
