# Inference in the pipeline: the model, the measurements and the placement

The intelligent module of the platform counts the people on the pitch. The count
feeds the automatic framing of the broadcast: the director cuts to the group, and
the controller needs to know how many people are in the shot. The module runs
inside the Lab 2 pipeline, on every analysis frame, and this document records how
it was measured and where it was placed.

## Model

`ai/models/ssd_mobilenet_v1_12.onnx`, SSD-MobileNet v1 trained on COCO and
exported by tf2onnx. It is 29.5 MB, opset 12, and its SHA-256 and download
address are in `ai/models/README.md`. The input is a uint8 RGB image in NHWC
order, 1×300×300×3; the normalisation to [−1, 1] is inside the graph. The four
outputs are boxes, classes, scores and the number of detections, at most 20 per
pass. The only class used is 1, person.

The instructions suggest "the ball is in the frame" for the sports domain. The
model does have a sports-ball class, and on ten frames of our video it returned
none above 0.3, out of 246 raw detections: a rugby ball about 10 px wide is
below what a 300×300 detector resolves. The function was therefore taken as the
count of people, which the model does serve, and the substitution is recorded
here.

Three choices of the wrapper (`ai/detect.py`) change the count, and all three are
part of the model description.

The frame is cut into four tiles. A 1920×1080 frame scaled to 300×300 shrinks a
player of 60 px to 9 px, and on the lineout frame of the clip the detector then
finds 7 people. With four tiles of 960×540, each scaled to 300×300, the same
frame yields 22 raw boxes, of which 10 fall on the spectators and are removed by
the rule below. The boxes of the tiles are merged by non-maximum suppression at
IoU 0.45. The price is four inferences per analysis frame.

The score threshold is 0.3. At 0.5 the same lineout frame yields 3 people, which
is half of what a person counts; below 0.3 the detector starts adding boxes on the
advertising boards and the count stops falling with the threshold.

The region is the pitch. The camera is fixed and the pitch occupies the lower 58%
of the frame, so boxes whose centre is above 0.42 of the height are dropped,
together with any box covering more than a fifth of the frame. This removes the
spectators and one recurrent false positive on the roof of the stand.

## Integration

`pipeline/pipeline.py` calls the model from `process()`, the function that Lab 2
already used for the scoreboard. The model runs at the analysis rate
`ANALYSIS_FPS = 2`, that is every 15th frame of the 30 fps stream; between
analyses the last boxes are drawn again on the frame. The budget of formula (1)
is 1/fa = 500 ms per analysis frame, and the median analysis frame takes 132 ms.

The result of the run is `results/people.csv`, one row per analysis frame, 120
rows for the 60 s clip:

```
t_s,frame_index,count,frame_ms
0.0,0,12,135.79
0.5,15,11,153.44
```

The overlay in `data/reference.mkv` shows the boxes and the count in the corner
of the frame, under the timestamp and the frame counter. The mean count over the
clip is 13.4 people.

The model runs in the float32 variant with one thread, which is the operating
point chosen in the section below. Both are constants at the top of the file
(`MODEL`, `THREADS`).

## Measurements

The four variants are two placements and two models. The edge variant runs the
model in the pipeline process with one thread, which is the room node of Lab 1
and Lab 3 modelled by a thread limit. The server variant runs
`ai/bench.py --serve` as a second process with sixteen threads, sends it a JPEG
frame over HTTP on 127.0.0.1, and adds the channel time of formula (2) with the
parameters of the deployment view: 1000 kbit/s, the `UPLINK_KBPS` of Lab 3, and
20 ms of exchange time. The channel is calculated from (2), because
on one computer the HTTP hop is about a millisecond.

Conditions: AMD Ryzen 7 6800H, 8 cores and 16 threads, 16.3 GB, Windows 11,
Python 3.13.14, ONNX Runtime 1.23.2 with CPUExecutionProvider, OpenCV 5.0.0,
40 analysis frames per repetition, three repetitions, the order of the variants
rotated between repetitions, one warm-up inference on a black frame discarded.
The measurement is `ai/bench.py` and the raw rows are `results/inference.csv`
(12 rows).

| Variant | Frame time, ms | p95 ± half-CI, ms | Memory, MB | CPU, cores | A (±3) | Dominated by |
|---|---|---|---|---|---|---|
| edge, float32 | 129.4 | 132.7 ± 2.4 | 103.4 | 1.00 | 0.63 | none |
| edge, int8 | 119.7 | 123.0 ± 2.7 | 81.0 | 1.00 | 0.50 | none |
| server, float32 | 1604.1 | 1692.0 ± 53.1 | 20.4 | 14.18 | 0.63 | edge, float32 |
| server, int8 | 1611.1 | 1701.0 ± 48.2 | 21.8 | 13.74 | 0.50 | edge, float32; edge, int8; server, float32 |

The memory of the edge variants is the growth of the resident memory of the
process from the creation of the session to its peak, 103 MB for float32 and
81 MB for int8, which is the session plus its arena. The memory of the server
variants is the same quantity in the server process. The processor of the server
is 14 cores because sixteen threads work on four tiles at once; the edge is one
core by construction.

The frame time of a server variant is 1.6 s and almost all of it is the link: a
180 kB JPEG takes 8 · 180 000 / 10⁶ = 1.44 s at 1000 kbit/s, and the RTT adds
20 ms. The model itself is faster on the server (79 ms against 129 ms), and that
gain of 50 ms is invisible next to the 1.5 s of the channel.

## Accuracy

The accuracy is measured on 30 frames of our own video, saved by
`ai/accuracy.py` into `data/eval/` and labelled by eye. The frames come from the
last 20 s; the calibration frames of `ai/quantize.py` come from the first 40 s,
so the two sets do not overlap. A frame is counted as correct when the count is
within the tolerance of the label, formula (4).

Labelling protocol: the number of people on the pitch, players and officials,
excluding anyone above the fence line. The boxes of the float32 model were drawn
on the frames as a checklist, every person without a box was added and every box
that covered no person was removed. A count in a ruck is uncertain by about one
person, which is the reason the tolerance below is not one person.

| Model | Mean label | Mean count | MAE | A(±1) | A(±2) | A(±3) | A(±4) |
|---|---|---|---|---|---|---|---|
| float32 | 15.0 | 12.1 | 2.97 | 0.23 | 0.40 | 0.63 | 0.80 |
| int8 | 15.0 | 11.0 | 4.07 | 0.17 | 0.30 | 0.50 | 0.60 |

Both models undercount, float32 by 2.9 people on average and int8 by 4.1. The
error is not uniform: on frames where the players stand apart the count is within
one or two of the label, and on frames with a scrum the model sees 5 to 7 of the
9 to 11 players in the pile. A person counting the frame sees heads; a 300×300
detector sees overlapping torsos.

The tolerance of the domain is 3 people. The framing controller reacts to a
change of about 20% of the count, which on a frame of 15 people is 3, and the
requirement taken for the choice below is A ≥ 0.6 at that tolerance.

Three limitations belong to this assessment. Thirty frames of one scene do not
cover the season; the labels carry an uncertainty of about one person; and the
tolerance of 3 is a fifth of the count, so the number describes a coarse
occupancy indicator and not a player-level count. With 30 frames the 95%
confidence interval of an accuracy near 0.6 is about ±0.17, so the gap between
0.63 and 0.50 is a threshold decision and not a proved difference.

## Trade-off and recommendation

Dominance is decided on the frame time and the accuracy, because the memory and
the processor of a server variant belong to the server and not to the node. Both
server variants are dominated by the edge variant of the same model: the same
accuracy, 1.5 s more per frame. The two edge variants do not dominate each other.
int8 is 8% faster (120 ms against 129 ms), needs 22% less memory (81 MB against
103 MB) and a third of the disk (10.0 MB against 29.5 MB), and its accuracy falls
from 0.63 to 0.50.

The condition under which the server wins follows from (3). With
tlocal = 129.4 ms, tserver = 105.6 ms (the frame time of the server minus the
channel, that is the JPEG encoding and decoding plus the three stages) and
tRTT = 20 ms, the denominator is 3.8 ms and

C* = 8 · 184 013 / 0.0038 ≈ 387 Mbit/s.

The link would have to carry 387 Mbit/s for the server to break even, against the
1 Mbit/s of the deployment view. At a 1 ms RTT the same calculation gives
65 Mbit/s, still sixty-five times the link.

The recommendation is edge, float32, one thread. It is the only variant that
meets A ≥ 0.6 at the tolerance of the domain, and the placement costs 129 ms of
the 500 ms budget. The choice degrades the frame time by 10 ms and the memory by
22 MB against int8, and it keeps the 29.5 MB model on the node instead of the
10.0 MB one.

The decision is recorded in `docs/adr/0007-edge-ai-placement.md`, with the
condition under which it must be reviewed: a labelled set large enough to
separate 0.63 from 0.50, a model with a larger input or one trained on crowded
scenes, or a link above 387 Mbit/s.
