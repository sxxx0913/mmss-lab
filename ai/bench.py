#!/usr/bin/env python3
"""Latency, memory and processor of the four variants: edge/server x float32/int8.

The edge variant runs the model in this process with EDGE_THREADS threads, which
is the node of Lab 1 and Lab 3 modelled by a thread limit. The server variant
runs ai/bench.py --serve in a second process with all the cores, sends it a JPEG
frame over HTTP on 127.0.0.1, and adds the channel time of formula (2):

    tremote = 8 * S / C + tRTT + tserver

C and tRTT come from the deployment view of Lab 1 and from Lab 3: 1000 kbit/s
(UPLINK_KBPS) and 20 ms. The channel is calculated, not emulated, because on one
computer the real HTTP hop is about a millisecond (Table 1 of the instructions).

    python ai/bench.py                 # 4 variants x 3 repetitions -> results/inference.csv
    python ai/bench.py --repeats 1     # one repetition, to check the scripts
    python ai/bench.py --serve int8 8765   # what the client starts; not for manual use
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai.detect import Detector  # noqa: E402

VIDEO = ROOT / "data" / "raw.mov"
OUT = ROOT / "results" / "inference.csv"
MODELS = {"float32": "ssd_mobilenet_v1_12.onnx", "int8": "ssd_mobilenet_v1_12_int8.onnx"}

EDGE_THREADS = 1
LINK_KBPS = 1000.0          # Lab 1 deployment view; UPLINK_KBPS of Lab 3
RTT_MS = 20.0
JPEG_QUALITY = 85
FRAMES = 40                 # analysis frames per repetition
PORT = 8765

COLUMNS = ["place", "model", "threads", "n", "pre_ms", "model_ms", "post_ms",
           "net_ms", "med_ms", "p95_ms", "mem_mb", "cpu", "frame_kb"]


# --------------------------------------------------------------------- frames
def load_frames() -> list[np.ndarray]:
    """Analysis frames from the last 20 s, so that they do not overlap calibration."""
    cap = cv2.VideoCapture(str(VIDEO))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {VIDEO}")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    step = max(1, (total - 1300) // FRAMES)
    out = []
    for i in range(FRAMES):
        cap.set(cv2.CAP_PROP_POS_FRAMES, 1300 + i * step)
        ok, frame = cap.read()
        if not ok:
            break
        out.append(frame)
    cap.release()
    return out


# --------------------------------------------------------------------- server
class _Handler(BaseHTTPRequestHandler):
    det: Detector
    proc = psutil.Process()
    base_mb = 0.0
    peak_mb = 0.0
    t0 = 0.0
    cpu0 = None

    def log_message(self, *a):
        pass

    def _send(self, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        cpu = self.proc.cpu_times()
        used = (cpu.user + cpu.system) - (self.cpu0.user + self.cpu0.system)
        self._send({"mem_mb": round(self.peak_mb - self.base_mb, 1),
                    "cpu_s": used, "wall_s": time.perf_counter() - self.t0})

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        a = time.perf_counter()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        b = time.perf_counter()
        tensors, origins = self.det.preprocess(img)
        c = time.perf_counter()
        outs = self.det.infer(tensors)
        d = time.perf_counter()
        _, count = self.det.postprocess(outs, origins, img.shape)
        e = time.perf_counter()
        self.peak_mb = max(self.peak_mb, self.proc.memory_info().rss / 1e6)
        self._send({"count": count, "decode_ms": (b - a) * 1000, "pre_ms": (c - b) * 1000,
                    "model_ms": (d - c) * 1000, "post_ms": (e - d) * 1000})


def serve(model: str, port: int) -> None:
    det = Detector(ROOT / "ai" / "models" / MODELS[model], threads=os.cpu_count() or 1)
    _Handler.det = det
    _Handler.base_mb = _Handler.proc.memory_info().rss / 1e6
    det.run(np.zeros((360, 640, 3), dtype=np.uint8))          # warm-up on a black frame
    _Handler.peak_mb = _Handler.proc.memory_info().rss / 1e6
    _Handler.cpu0 = _Handler.proc.cpu_times()
    _Handler.t0 = time.perf_counter()
    ThreadingHTTPServer(("127.0.0.1", port), _Handler).serve_forever()


class Server:
    """The second process, started and stopped around one block of repetitions."""

    def __init__(self, model: str) -> None:
        self.p = subprocess.Popen([sys.executable, str(Path(__file__)), "--serve", model, str(PORT)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(200):
            try:
                self.stats()
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("the server process did not start")

    def infer(self, jpeg: bytes) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/infer", data=jpeg)
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def stats(self) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/stats") as r:
            return json.loads(r.read())

    def stop(self) -> None:
        self.p.terminate()
        self.p.wait(timeout=10)


# ----------------------------------------------------------------------- runs
def run_edge(det: Detector, imgs: list[np.ndarray], mem_mb: float) -> dict:
    """One repetition in this process. The memory is measured once, when the
    session is created, because a second session of the same model is already
    resident and its growth would read as zero."""
    proc = psutil.Process()
    cpu0, t0 = proc.cpu_times(), time.perf_counter()

    pre, mod, post_, tot = [], [], [], []
    for img in imgs:
        a = time.perf_counter()
        tensors, origins = det.preprocess(img)
        b = time.perf_counter()
        outs = det.infer(tensors)
        c = time.perf_counter()
        det.postprocess(outs, origins, img.shape)
        d = time.perf_counter()
        pre.append((b - a) * 1000); mod.append((c - b) * 1000); post_.append((d - c) * 1000)
        tot.append((d - a) * 1000)

    wall = time.perf_counter() - t0
    cpu = proc.cpu_times()
    return {"pre": pre, "model": mod, "post": post_, "net": [0.0] * len(tot), "total": tot,
            "mem_mb": mem_mb,
            "cpu": ((cpu.user + cpu.system) - (cpu0.user + cpu0.system)) / wall,
            "frame_kb": 0.0}


def run_server(srv: Server, imgs: list[np.ndarray]) -> dict:
    before = srv.stats()
    pre, mod, post_, net, tot, sizes = [], [], [], [], [], []
    for img in imgs:
        a = time.perf_counter()
        ok, jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        enc = (time.perf_counter() - a) * 1000
        r = srv.infer(jpeg.tobytes())
        size = len(jpeg)
        sizes.append(size / 1024)
        channel = 8 * size / (LINK_KBPS * 1000) * 1000 + RTT_MS      # formula (2), ms
        pre.append(r["pre_ms"]); mod.append(r["model_ms"]); post_.append(r["post_ms"])
        net.append(channel)
        tot.append(enc + r["decode_ms"] + r["pre_ms"] + r["model_ms"] + r["post_ms"] + channel)
    after = srv.stats()
    wall = after["wall_s"] - before["wall_s"]
    return {"pre": pre, "model": mod, "post": post_, "net": net, "total": tot,
            "mem_mb": after["mem_mb"],
            "cpu": (after["cpu_s"] - before["cpu_s"]) / wall if wall else 0.0,
            "frame_kb": sum(sizes) / len(sizes)}


def row(place: str, model: str, threads: int, r: dict) -> dict:
    tot = sorted(r["total"])
    return {
        "place": place, "model": model, "threads": threads, "n": len(tot),
        "pre_ms": round(statistics.median(r["pre"]), 1),
        "model_ms": round(statistics.median(r["model"]), 1),
        "post_ms": round(statistics.median(r["post"]), 1),
        "net_ms": round(statistics.median(r["net"]), 1),
        "med_ms": round(statistics.median(tot), 1),
        "p95_ms": round(tot[int(0.95 * (len(tot) - 1))], 1),
        "mem_mb": round(r["mem_mb"], 1),
        "cpu": round(r["cpu"], 2),
        "frame_kb": round(r["frame_kb"], 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--serve", nargs=2, metavar=("MODEL", "PORT"))
    args = ap.parse_args()

    if args.serve:
        serve(args.serve[0], int(args.serve[1]))
        return

    imgs = load_frames()
    print(f"{len(imgs)} analysis frames, {LINK_KBPS:.0f} kbit/s, RTT {RTT_MS:.0f} ms, "
          f"edge {EDGE_THREADS} thread(s), {args.repeats} repetitions")

    rows: list[dict] = []
    # one session per model, and its memory growth measured while it is created
    edge, edge_mem = {}, {}
    for m in MODELS:
        base = psutil.Process().memory_info().rss / 1e6
        det = Detector(ROOT / "ai" / "models" / MODELS[m], threads=EDGE_THREADS)
        det.run(np.zeros((360, 640, 3), dtype=np.uint8))
        edge_mem[m] = psutil.Process().memory_info().rss / 1e6 - base
        edge[m] = det
    order = [("edge", "float32"), ("server", "float32"), ("edge", "int8"), ("server", "int8")]

    for rep in range(args.repeats):
        # rotate the order so that a burst of load on the computer does not always
        # fall on the same variant
        seq = order[rep % len(order):] + order[:rep % len(order)]
        server = None
        server_model = None
        for place, model in seq:
            if place == "edge":
                r = run_edge(edge[model], imgs, edge_mem[model])
                rows.append(row(place, model, EDGE_THREADS, r))
            else:
                if server_model != model:
                    if server is not None:
                        server.stop()
                    server, server_model = Server(model), model
                r = run_server(server, imgs)
                rows.append(row(place, model, os.cpu_count() or 1, r))
            last = rows[-1]
            print(f"  rep {rep + 1} {place:6s} {model:7s} med {last['med_ms']:7.1f} ms "
                  f"p95 {last['p95_ms']:7.1f} ms mem {last['mem_mb']:5.1f} MB cpu {last['cpu']:.2f}")
        if server is not None:
            server.stop()

    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
