# Owner: Personi 1
"""Mostrim i CPU / memorie / I/O te kontejnerit te DB me `docker stats` (~1 Hz)."""
from __future__ import annotations

import csv
import json
import re
import subprocess
import threading
import time
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12,
         "kib": 1024, "mib": 1024**2, "gib": 1024**3, "tib": 1024**4}


def to_bytes(s: str) -> float:
    m = re.match(r"\s*([\d.]+)\s*([A-Za-z]+)", s)
    if not m:
        return 0.0
    return float(m[1]) * UNITS.get(m[2].lower(), 1)


class DockerStatsMonitor(threading.Thread):
    def __init__(self, container: str, csv_path: Path):
        super().__init__(daemon=True, name="docker-stats")
        self.container, self.csv_path = container, Path(csv_path)
        self._stop_event = threading.Event()
        self.proc: subprocess.Popen | None = None

    def stop(self) -> None:
        self._stop_event.set()
        if self.proc:
            self.proc.terminate()
        self.join(10)

    def run(self) -> None:
        self.proc = subprocess.Popen(
            ["docker", "stats", "--format", "{{json .}}", self.container],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        with open(self.csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "cpu_pct", "mem_bytes", "blk_read", "blk_write"])
            for line in self.proc.stdout:
                if self._stop_event.is_set():
                    break
                line = ANSI.sub("", line).strip()
                if not line.startswith("{"):
                    continue
                try:
                    d = json.loads(line)
                    rd, wr = (d.get("BlockIO", "0B / 0B").split("/") + ["0B"])[:2]
                    w.writerow([f"{time.time():.3f}", d.get("CPUPerc", "0%").rstrip("%"),
                                to_bytes(d.get("MemUsage", "0B").split("/")[0]),
                                to_bytes(rd), to_bytes(wr)])
                    f.flush()
                except (ValueError, KeyError):
                    continue


def cpu_window_mean(csv_path: Path, t0: float, t1: float) -> float | None:
    vals = []
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            t = float(row["t"])
            if t0 <= t <= t1:
                try:
                    vals.append(float(row["cpu_pct"]))
                except ValueError:
                    pass
    return sum(vals) / len(vals) if vals else None
