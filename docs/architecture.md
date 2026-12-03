# Architecture of the sports streaming platform

The final description of the system built in Labs 1 to 4. The reports of each
measurement stay where they were, in `docs/requirements.md`,
`docs/quality-scenarios.md`, `docs/pipeline.md`, `docs/qoe.md`,
`docs/telemetry.md` and `docs/inference.md`; this document is the whole they
belong to.

## Purpose and boundary

The platform streams a live sports event from the venue to remote viewers, and it
carries the telemetry of the athletes on the same infrastructure. Three
stakeholders drive it: the event broadcaster, who needs to switch cameras and to
keep the show on air; the remote viewer, who needs a picture that does not stop;
and the club, which wants the event archived and its players' readings on a
dashboard. `docs/requirements.md` holds the stakeholder table, the data register
and the functional requirements FR-01 to FR-08.

The system begins at the cameras and the wearables and ends at the player and the
database of the building server. Between them sit four stages: capture and
mixing, encoding, packaging and delivery, and the telemetry channel. The
intelligent module of Lab 4 counts the people on the pitch and feeds the
automatic framing.

Outside the boundary: the cameras themselves, the CDN provider's internal
routing, the club's billing system, and the mobile applications of the viewers.
The work is a course project on one computer; the edge node is modelled by a
thread or CPU limit, the link by a calculated term, and the CDN by the profile of
a single browser. Those substitutions are listed in Table 1 of the Lab 4
instructions and in the "Measurements" section of `docs/inference.md`.

## Views

Three views, in `docs/diagrams/`, each as a `.mmd` source and the `.svg` rendered
from it.

| View | File | Stakeholder | What changed since Lab 1 |
|---|---|---|---|
| Context | `context.mmd`, `context.svg` | club owner, platform administrator | the wearable sensors and the athlete appear as external actors; the media archive is the object storage of ADR-0003 |
| Components | `components.mmd`, `components.svg` | broadcaster, maintainer | the packager and the segment store of Lab 2, the broker, the gateway and the subscriber of Lab 3, and the detector of Lab 4 |
| Deployment | `deployment.mmd`, `deployment.svg` | platform administrator | the venue node now holds the detector (ADR-0007); the server holds the subscriber and the archive; the two brokers sit on either side of the link |

The components view carries the stages in the order they run: capture, mixer,
encoder, packager, segment store, load balancer, CDN, player, with the archive
writer and the object storage branching off the encoder. The telemetry branch
hangs off the sensors: edge broker, gateway, server broker, subscriber. The
detector hangs off the encoder: `process()` calls it during the transformation
stage and draws the result on the frame before encoding.

The deployment view places every component on a node. The venue node runs the
cameras, the mixer, the encoder with the detector, the packager, the segment
store, the edge broker, the gateway and the sensor emulator. The cloud region
runs the load balancer, the CDN edge, the object storage, the server broker, the
subscriber and the dashboard. The link between the two carries the compressed
stream, the telemetry of the gateway and the control commands of the dashboard.
The frames of the detector do not leave the venue.

## Decisions

Seven records, all accepted, none superseded.

| ADR | Decision | Status and what confirmed it |
|---|---|---|
| 0001 | Encode and package at the venue, deliver from the cloud | Confirmed. The QoE runs of Lab 2 measure the ladder and the ABR on three link profiles (`results/qoe.csv`), and the encoder never leaves the venue in any measurement. |
| 0002 | LL-HLS with an adaptive ladder | Partly confirmed. The ladder and the ABR are measured; the LL-HLS tier is not built, and ADR-0004 records why and what the HLS floor costs (`docs/qoe.md`, "the link to the architecture"). |
| 0003 | Archive to object storage | Partly confirmed. Lab 2 measures the archive rate at 5.0 Mbit/s for AV1 (`results/encoding.csv`), which is what the storage estimate of the ADR needs; the price per event-hour is not measured. |
| 0004 | Ladder, segment duration, initial level, codecs | Confirmed. The four variants of `results/encoding.csv` and the three profiles of `results/qoe.csv` are the numbers the ADR cites; the startup experiment (9.2 s to 2.5 s with `startLevel: 0`) is in `docs/qoe.md`. |
| 0005 | Publish-subscribe and buffering at the edge | Confirmed. The 60 s break of `docs/deployment.md` loses no reading, and the load test of `results/load.csv` finds the ceiling of the chain at Θ ≈ 845 messages/s. |
| 0006 | Python, SQLite and Mosquitto | Confirmed for the telemetry chain. `results/docker_stats.csv` shows the gateway at half of its core at the ceiling, so the language is not what limits the chain. The detector is the other case: it fills its one core at 150 ms per frame (`results/inference.csv`), which is why ADR-0007 gives it a thread budget rather than a faster language. |
| 0007 | Detector on the edge, float32, one thread | Confirmed. `results/placement.csv` dominates both server variants, and `results/accuracy.csv` gives 0.63 at the tolerance of the domain against 0.50 for int8. |

## Quality indicators

Every non-functional requirement of Lab 1 and both quality scenarios, with the
target, the measured value and the file that holds it. A requirement that was not
measured stays in the table with the reason.

| Requirement | Target | Measured | Where it is proved | Conclusion |
|---|---|---|---|---|
| NFR-01, latency | glass to glass ≤ 1.5 s at the 95th percentile | startup 0.96 s on the 8 Mbit/s profile; the media latency of standard HLS with 2 s segments has a floor of about 6 s | `results/qoe.csv` row 1; `docs/qoe.md`, "the link to the architecture" | not met. The delivery path works, the latency of the tier does not. LL-HLS is the fix and is not built |
| NFR-02, scalability | 10k to 50k viewers, latency +10% at most, stalls +2 at most | three link profiles, 0 stalls on 8 and 2 Mbit/s, 23 on 0.7 Mbit/s before the fourth rung and 1 after | `results/qoe.csv`; `docs/qoe.md`, "the optional experiments" | partly met. A single viewer's behaviour is measured; the CDN at 50k viewers is modelled from the segment rate (25 000 requests/s), not tested |
| NFR-03, availability | 99.9% of a scheduled event | not measured | none | no season of events exists in the project. The break experiments of Lab 3 measure recovery of a component, not availability of the service |
| NFR-04, failover | encoder failure handled in ≤ 10 s, QS-02 asks 3 s | not measured | none | the standby encoder of FR-08 is described in the deployment view and not built |
| NFR-05, storage cost | ≤ 0.10 EUR per event-hour on hot storage | archive rate 5.0 Mbit/s for AV1 and 4.9 Mbit/s for H.264, that is 2.2 GB per event-hour | `results/encoding.csv` rows 2 and 4 | the rate is measured, the price is not: no billing data. The tiering of ADR-0003 is a plan |
| NFR-06, maintainability | a new camera changes no core code | the domain-specific code is one function, `process()` in `pipeline/pipeline.py`, and one module, `ai/detect.py` | `docs/pipeline.md`, "Pipeline"; `docs/inference.md`, "Integration" | met by construction: a second camera is another input to the same transformation |
| QS-01, burst | ≤ 1.5 s at the 95th percentile, ≤ 2 stalls, request rate within plan | 0 stalls on the two faster profiles, 1 on the slowest after the fourth rung; request rate 25 000 per second at 50k viewers with 2 s segments | `results/qoe.csv`; `docs/qoe.md`, "Segment duration" | the stall measure is met on two of three profiles; the latency measure is not (same cause as NFR-01) |
| QS-02, encoder failure | failover ≤ 3 s, frame drop ≤ 1 s | not measured | none | the scenario is a plan. Lab 3 measures a link failure and a component restart, which is the closest experiment in the project |
| Intelligent module (Lab 4) | count within 3 people on 60% of frames, analysis frame within the 500 ms budget | A = 0.63 at ±3, frame time 151 ms, p95 157 ms | `results/accuracy.csv`; `results/placement.csv` row 1 | met: 0.63 against a target of 0.60, and 151 ms of the 500 ms budget |

## Trade-offs

The segment duration of 2 s (Lab 2) is the first balance point. Two-second
segments make the playlist responsive: the player can change rung within 2 s, and
the startup of the worst profile fell from 9.2 s to 2.5 s once the initial rung
was pinned low. They also raise the request rate to the CDN by a factor of three
against 6 s segments, 25 000 requests per second at 50k viewers, and they put a
floor of about 6 s under the latency. The attribute improved is the adaptability
of the player, the attribute degraded is the request rate and, with it, the cost
of delivery. ADR-0004.

The buffer capacity of 50 000 records (Lab 3) is the second. A large buffer
survives a long break: the 60 s break of `docs/deployment.md` put
17 790 records in the outbox and lost none. The same capacity is the largest
delivery latency a reading can suffer, 167 s at 300 messages per second, and the
load test shows what happens when the buffer is small: with 10 000 records, steps
at 1 200 and 1 500 messages/s discard 304 and 2 043 readings. The attribute
improved is the tolerance of a link failure, the attribute degraded is the age of
the oldest reading in the system. ADR-0005.

The model variant, float32 (Lab 4), is the third. float32 keeps the count within
three people on 19 of 30 frames, takes 151 ms per analysis frame and 103 MB of
memory. int8 is 7% faster, needs 22% less memory and a third of the disk, and
keeps the count within three people on 15 of 30 frames. The attribute
improved is the accuracy of the count, the attribute degraded is the frame time
and the memory of the node. ADR-0007.

## Directions for further research

Three experiments that carry the work further.

Does the count hold on a different scene? Goal: know whether 0.63 is a
property of the model or of this pitch. Question: does the accuracy at ±3 stay
above 0.6 when the camera looks at a corner instead of the middle? Metric: A on
100 labelled frames per scene. Factors: the scene, two levels (midfield, corner),
with the model and the threshold fixed. Hypothesis: the corner, with fewer people
and more of them apart, scores higher than the middle, where the scrum is.

Does int8 keep the accuracy when the calibration set is wider? Goal: decide
whether the 8% of frame time is free. Question: does A at ±3 reach 0.6 when the
calibration frames come from three matches instead of one? Metric: A on the same
labelled set, with a 95% interval. Factor: the composition of the calibration
set, two levels (one match, three matches). Hypothesis: a wider calibration set
moves int8 from 0.50 to within the interval of float32.

How often may the overlay be stale? Goal: choose the analysis rate from what
the viewer sees, with the budget as a constraint. Question: at which rate does a
viewer notice that the boxes lag the players? Metric: the share of frames whose
boxes are more than one analysis period old, and a paired comparison of 1, 2 and
4 analyses per second. Factor: the analysis rate, three levels. Hypothesis: at 2
per second the lag is invisible on a wide shot, and at 1 per second it shows when
the play moves quickly.

## Demonstration

Seven minutes, run from the repository root with the environment of Lab 2
activated.

| Minute | What is shown | Command or file |
|---|---|---|
| 0:00 | the final architecture, one slide: the three views, the four labs | `docs/architecture.md`, `docs/diagrams/*.svg` |
| 1:00 | the model and its provenance; the pipeline started in a second window | `ai/models/README.md`, `python ai/detect.py`, then `python pipeline/pipeline.py --skip-reference` (about five minutes) |
| 2:30 | where the detector sits in the pipeline and at which rate it runs | `pipeline/pipeline.py`, `process()`; `docs/inference.md`, "Integration" |
| 4:00 | the count of every analysis frame | `results/people.csv` |
| 5:00 | the four variants and the placement table | `python ai/summary.py`, `results/placement.csv` |
| 6:00 | the reference with the boxes, and the trade-off | `data/reference.mkv`; `docs/adr/0007-edge-ai-placement.md` |
| 6:45 | the telemetry channel and its break, from Lab 3 | `docs/deployment.md`, "Link break" |

The demonstration runs the components: the detector is executed on the video, the
pipeline writes `results/people.csv`, and `ai/summary.py` prints the table.
