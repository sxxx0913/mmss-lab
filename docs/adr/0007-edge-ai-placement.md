# ADR-0007. Where the person detector runs, and in which variant

## Status

Accepted, 2026-12-02. Confirmed by `results/inference.csv`, `results/accuracy.csv`
and `results/placement.csv`.

## Context

The pipeline of Lab 2 analyses two frames per second and overlays the number of
people on the pitch. The model is SSD-MobileNet v1 in ONNX, 29.5 MB, wrapped by
`ai/detect.py`; the analysis frame budget is 1/fa = 500 ms by formula (1).

The detector can run on the room node or on the server, and in float32 or int8.
The node is the computer of the lab, modelled by a thread limit; the server is a
second process with all the cores; the link between them is the 1000 kbit/s of
the Lab 3 deployment view with a 20 ms exchange time. What is measured and what
is modelled is in Table 1 of the instructions and repeated in
`docs/inference.md`.

The four variants and their numbers, from three repetitions each:

| Variant | Frame time, ms | p95 ± half-CI, ms | Memory, MB | CPU, cores | A (±3) |
|---|---|---|---|---|---|
| edge, float32 | 129.4 | 132.7 ± 2.4 | 103.4 | 1.00 | 0.63 |
| edge, int8 | 119.7 | 123.0 ± 2.7 | 81.0 | 1.00 | 0.50 |
| server, float32 | 1604.1 | 1692.0 ± 53.1 | 20.4 | 14.18 | 0.63 |
| server, int8 | 1611.1 | 1701.0 ± 48.2 | 21.8 | 13.74 | 0.50 |

## Options

(a) The model on the edge node, float32.
(b) The model on the edge node, int8, quantized by `ai/quantize.py`.
(c) The frame on the server, float32, JPEG over the link.
(d) The frame on the server, int8.
(e) A light model on the node and a heavy model on the server. Not measured in
this work; the instructions list it as an extension by formula (7) of Lecture 13.

## Decision

Option (a): the detector runs on the edge node, in the float32 variant, with one
thread, at two analyses per second.

The server variants are out by (3). With tlocal = 129.4 ms, tserver = 105.6 ms and
tRTT = 20 ms, the link at which the two placements break even is
`C* = 8 · 184 013 / 0.0038 ≈ 387 Mbit/s`, against the 1 Mbit/s of the deployment
view. The server computes the model in 79 ms against 129 ms, and that 50 ms is
spent four times over on encoding a 180 kB frame and putting it on the link.

Between the two edge variants the requirement decides. The count is used by the
framing controller, which tolerates an error of about 20% of the count, three
people on a frame of fifteen, and the requirement taken for this decision is
A ≥ 0.6 at that tolerance. float32 reaches 0.63, int8 reaches 0.50. int8 is 8%
faster, needs 22% less memory and a third of the disk, which is the price of
crossing the threshold.

The operating point costs 129 ms of the 500 ms budget, 26% of it.

## Consequences

+ The count is available on the node, so the pipeline keeps working when the link
  to the server is down, as it did for 60 s in the Lab 3 experiment.
+ The analysis frame takes 129 ms of the 500 ms budget, and the p95 of 133 ms
  leaves the same margin at the tail.
+ No frame leaves the venue: the video of the pitch, which is personal data, is
  not sent anywhere. Only the count is written, to `results/people.csv`.
− The node carries a 29.5 MB model and a session of 103 MB, two thirds of what a
  device with 256 MB of RAM has. The int8 model would bring both down to 10 MB and
  81 MB at the cost of the accuracy.
− The accuracy of 0.63 at ±3 people is the weakest number in the project. The
  function is a coarse occupancy indicator, and the ADR is reviewed if the count
  is asked to do more than choose a framing.
− The choice rests on a difference of four frames out of thirty between 0.63 and
  0.50, which the labelled set is too small to prove. The decision stands on the
  threshold and not on a significance test.

## When this decision must be reviewed

The decision changes if any of the following happens.

1. A labelled set of a few hundred frames shows that int8 reaches A ≥ 0.6 at ±3
   people. The 8% of frame time and the 15 MB of memory would then be free.
2. A model with a larger input, or one trained on crowded scenes, brings the
   count within one person on most frames. The tolerance would then fall to one,
   and the variant that meets it would be chosen again from these measurements.
3. The link between the venue and the server reaches 387 Mbit/s at a 20 ms RTT,
   or 65 Mbit/s at 1 ms. At that point the server wins on frame time and the
   calculation of (3) must be redone with the new parameters.
4. The edge node is given less than one core for the analysis, or the analysis
   rate rises above 7.7 frames per second, which is where 130 ms stops fitting the
   budget of (1).
