# The model

`ssd_mobilenet_v1_12.onnx` — SSD-MobileNet v1, trained on COCO, exported by tf2onnx.

| | |
|---|---|
| Source | https://github.com/onnx/models, `validated/vision/object_detection_segmentation/ssd-mobilenetv1/model/ssd_mobilenet_v1_12.onnx` |
| Licence | Apache 2.0 (the licence of the model zoo; the model itself comes from the TensorFlow object detection API) |
| SHA-256 | `b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058` |
| Size | 29 461 455 bytes (29.5 MB) |
| Opset | 12 |
| Input | `inputs`, uint8, NHWC, 1×300×300×3. The normalisation is inside the graph: the export casts to float and scales by 1/127.5 with an offset of −1 |
| Outputs | `detection_boxes` 1×100×4 (ymin, xmin, ymax, xmax, normalised), `detection_classes` 1×100, `detection_scores` 1×100, `num_detections` 1 |
| Classes used | 1 — person (COCO). The model returns at most 20 detections per pass after its own non-maximum suppression |

The file is not in the repository (`.gitignore`). To restore it:

```bash
curl -L -o ai/models/ssd_mobilenet_v1_12.onnx \
  https://github.com/onnx/models/raw/main/validated/vision/object_detection_segmentation/ssd-mobilenetv1/model/ssd_mobilenet_v1_12.onnx
sha256sum ai/models/ssd_mobilenet_v1_12.onnx     # must print the hash above
```

`ssd_mobilenet_v1_12_int8.onnx` is produced from it by `ai/quantize.py` and is not
in the repository either. It is 10.0 MB and carries the same input and outputs.

## Why this model, and what it does not do

The intelligent function of the domain (Lab 1, no. 8) is the number of people on
the pitch, used by the automatic framing of the broadcast: the camera crops to
the group, so the controller needs to know how many people are in the frame.

The model is 29 MB, runs in one thread at about 130 ms per 1080p frame, and its
person class covers the players. What it does not do is count a scrum: the
players are piled up and partly hidden, and the model sees 5 to 7 of the 9 to 11
there. The accuracy section of `docs/inference.md` measures this.

The classes of the model do include a sports ball, and the instructions suggest
"the ball is in the frame" for this domain. A check on ten frames of our video
found the ball class in none of them: a rugby ball 10 px wide is below what a
300×300 detector resolves. Counting people is the function the model can serve,
and the limitation is recorded here rather than hidden.
