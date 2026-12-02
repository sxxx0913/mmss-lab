#!/usr/bin/env python3
"""The comparison table of the four variants: results/placement.csv.

Reads results/inference.csv (three repetitions per variant) and
results/accuracy.csv, and for every variant gives

  * the mean of the median frame time over the repetitions;
  * the median of the memory and of the processor over the repetitions;
  * the half-width of the 95 % confidence interval of p95, t * s / sqrt(n) with
    t = 4.303 for two degrees of freedom (three repetitions);
  * the accuracy at the tolerance of the domain;
  * the variants that dominate it.

Dominance is decided on the frame time and the accuracy. The memory and the
processor of a "server" variant are resources of the server, not of the node, so
they are reported but not compared with the edge variants (Table 1 of the
instructions makes the same reservation).

    python ai/summary.py
"""

from __future__ import annotations

import csv
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INFERENCE = ROOT / "results" / "inference.csv"
ACCURACY = ROOT / "results" / "accuracy.csv"
OUT = ROOT / "results" / "placement.csv"

T95 = 4.303        # two degrees of freedom, three repetitions
TOL = "a_tol3"     # the tolerance of the domain, see docs/inference.md


def main() -> None:
    with INFERENCE.open(encoding="utf-8") as fh:
        inf = list(csv.DictReader(fh))
    with ACCURACY.open(encoding="utf-8") as fh:
        acc = {r["model"]: float(r[TOL]) for r in csv.DictReader(fh)}

    variants = []
    for place in ("edge", "server"):
        for model in ("float32", "int8"):
            rows = [r for r in inf if r["place"] == place and r["model"] == model]
            if not rows:
                continue
            p95 = [float(r["p95_ms"]) for r in rows]
            ci = T95 * statistics.stdev(p95) / math.sqrt(len(p95)) if len(p95) > 1 else 0.0
            variants.append({
                "variant": f"{place}_{model}",
                "place": place,
                "model": model,
                "med_ms": round(statistics.mean(float(r["med_ms"]) for r in rows), 1),
                "p95_ms": round(statistics.mean(p95), 1),
                "p95_ci": round(ci, 1),
                "mem_mb": round(statistics.median(float(r["mem_mb"]) for r in rows), 1),
                "cpu": round(statistics.median(float(r["cpu"]) for r in rows), 2),
                "accuracy": acc.get(model, 0.0),
            })

    for v in variants:
        better = []
        for o in variants:
            if o is v:
                continue
            no_worse = o["p95_ms"] <= v["p95_ms"] and o["accuracy"] >= v["accuracy"]
            better_somewhere = o["p95_ms"] < v["p95_ms"] or o["accuracy"] > v["accuracy"]
            if no_worse and better_somewhere:
                better.append(o["variant"])
        v["dominated_by"] = ",".join(better)

    cols = ["variant", "place", "model", "med_ms", "p95_ms", "p95_ci", "mem_mb", "cpu",
            "accuracy", "dominated_by"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(variants)

    print("| Variant | Frame time, ms | p95 ± half-CI, ms | Memory, MB | CPU, cores | A (±3) | Dominated by |")
    print("|---|---|---|---|---|---|---|")
    for v in variants:
        print(f"| {v['variant']} | {v['med_ms']} | {v['p95_ms']} ± {v['p95_ci']} | {v['mem_mb']} | "
              f"{v['cpu']} | {v['accuracy']:.2f} | {v['dominated_by'] or '—'} |".replace("—", "none"))
    print(f"\nwrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
