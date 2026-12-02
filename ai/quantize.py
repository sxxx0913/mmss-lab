#!/usr/bin/env python3
"""Static post-training quantization of the detector: float32 -> int8 (QDQ).

The ranges of the activations are measured on 100 frames of our own video, taken
from the first 20 s. The frames used for the accuracy assessment (ai/accuracy.py)
come from the last 20 s, so the calibration set and the labelled set do not
overlap.

Only the convolutions are quantized. With every operator quantized the model
returned no detections at all on our frames, which is the failure the
instructions warn about.

    python ai/quantize.py
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from onnxruntime.quantization import (CalibrationDataReader, QuantFormat,
                                      QuantType, quantize_static)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "ai" / "models" / "ssd_mobilenet_v1_12.onnx"
DST = ROOT / "ai" / "models" / "ssd_mobilenet_v1_12_int8.onnx"
VIDEO = ROOT / "data" / "raw.mov"

SIZE = 300
CALIB_FRAMES = 100
CALIB_FIRST, CALIB_LAST = 0, 1200      # first 40 s of the clip


class Frames(CalibrationDataReader):
    """Tiles of the calibration frames, in the uint8 NHWC form of the export."""

    def __init__(self, path: Path, input_name: str) -> None:
        self.input_name = input_name
        self.frames = self._read(path)
        self.i = 0

    @staticmethod
    def _read(path: Path) -> list[np.ndarray]:
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            raise SystemExit(f"cannot open {path}")
        step = (CALIB_LAST - CALIB_FIRST) // CALIB_FRAMES
        out = []
        for n in range(CALIB_FRAMES):
            cap.set(cv2.CAP_PROP_POS_FRAMES, CALIB_FIRST + n * step)
            ok, frame = cap.read()
            if not ok:
                break
            tile = cv2.resize(frame, (SIZE, SIZE), interpolation=cv2.INTER_LINEAR)
            out.append(cv2.cvtColor(tile, cv2.COLOR_BGR2RGB)[None])
        cap.release()
        return out

    def get_next(self):
        if self.i >= len(self.frames):
            return None
        item = {self.input_name: self.frames[self.i]}
        self.i += 1
        return item


def main() -> None:
    if not SRC.exists():
        raise SystemExit(f"missing {SRC}; see ai/models/README.md")
    session = ort.InferenceSession(str(SRC), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name

    reader = Frames(VIDEO, input_name)
    print(f"calibration: {len(reader.frames)} frames from {CALIB_FIRST} to {CALIB_LAST}")

    quantize_static(
        model_input=str(SRC),
        model_output=str(DST),
        calibration_data_reader=reader,
        quant_format=QuantFormat.QDQ,
        op_types_to_quantize=["Conv"],
        per_channel=False,   # opset 12 has no axis attribute on DequantizeLinear
        activation_type=QuantType.QUInt8,
        weight_type=QuantType.QInt8,
    )

    a, b = SRC.stat().st_size, DST.stat().st_size
    print(f"float32 {a / 1e6:.1f} MB -> int8 {b / 1e6:.1f} MB, ratio {a / b:.2f}")


if __name__ == "__main__":
    main()
