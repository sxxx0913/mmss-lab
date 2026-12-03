# ADR-0007. Where the person detector runs, and in which variant

## Status

Accepted, 2026-12-03. Confirmed by `results/inference.csv`, `results/accuracy.csv`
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
| edge, float32 | 150.5 | 157.3 ± 2.1 | 103.4 | 0.99 | 0.63 |
| edge, int8 | 140.6 | 150.7 ± 21.3 | 80.5 | 0.99 | 0.50 |
| server, float32 | 1640.7 | 1719.7 ± 11.2 | 20.7 | 13.10 | 0.63 |
| server, int8 | 1634.6 | 1718.4 ± 31.0 | 21.5 | 13.46 | 0.50 |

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

The server variants are out by (3). With tlocal = 150.5 ms, tserver = 142.2 ms
and tRTT = 20 ms the denominator is negative: the server runs the model in
122 ms against 150 ms, and with the JPEG encoding and decoding counted its frame
costs 142 ms against 150, eight milliseconds less, while the exchange costs
20 ms. No bandwidth closes that gap, and the 1 Mbit/s link adds 1.5 s of transmission on
top. At a 1 ms RTT the break-even link would be
`C* = 8 · 184 013 / 0.0073 ≈ 202 Mbit/s`, two hundred times the link of the
deployment view.

Between the two edge variants the requirement decides. The count is used by the
framing controller, which tolerates an error of about 20% of the count, three
people on a frame of fifteen, and the requirement taken for this decision is
A ≥ 0.6 at that tolerance. float32 reaches 0.63, int8 reaches 0.50. int8 saves 7%
of the frame time, 22% of the memory and two thirds of the disk, and it sits below
the requirement.

The operating point costs 151 ms of the 500 ms budget, 30% of it.

## Consequences

+ The count is available on the node, so the pipeline keeps working when the link
  to the server is down, as it did for 60 s in the Lab 3 experiment.
+ The analysis frame takes 151 ms of the 500 ms budget, and the p95 of 157 ms
  leaves the same margin at the tail.
+ No frame leaves the venue: the video of the pitch, which is personal data, is
  not sent anywhere. Only the count is written, to `results/people.csv`.
− The node carries a 29.5 MB model and a session of 103 MB, 40% of the memory of
  a 256 MB device. The int8 model would bring them down to 10 MB and 81 MB, at the
  cost of the accuracy requirement.
− The count supports the framing and not a player-level use. A = 0.63 at ±3
  people describes how many people are in the shot; a heat map or a substitution
  decision would need a model that resolves the scrum, and a new assessment with
  it.
− The decision rests on the requirement A ≥ 0.6, which separates the two models
  cleanly. The gap of four frames between them is narrower than the interval
  around either number, so the ordering alone would not carry the choice. The
  safer side costs 10 ms and 22 MB, both inside the budget.

## When this decision must be reviewed

The decision changes if any of the following happens.

1. A labelled set of a few hundred frames shows that int8 reaches A ≥ 0.6 at ±3
   people. The 7% of frame time and the 22 MB of memory would then be free.
2. A model with a larger input, or one trained on crowded scenes, brings the
   count within one person on most frames. The tolerance would then fall to one,
   and the variant that meets it would be chosen again from these measurements.
3. The exchange time falls below the 8 ms that separate the two placements, and
   the link exceeds 202 Mbit/s at a 1 ms RTT. At that point the server wins on frame
   time and the calculation of (3) must be redone with the new parameters.
4. The edge node is given less than one core for the analysis, or the analysis
   rate rises above 3.3 frames per second, which is where 150 ms stops fitting the
   budget of (1).
