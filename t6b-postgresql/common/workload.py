# Owner: Personi 1
"""Ngarkesa e vazhdueshme e shkrimit me sysbench + parser per raportet per-sekonde."""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

from .util import sh

SB_IMAGE = "t6b-sysbench:1.0.20"
SB_CONTAINER = "t6b-sb-run"
NETWORK = "t6b_default"

# [ 12s ] thds: 8 tps: 149.98 qps: 899.90 (r/w/o: 0.00/599.93/299.97) lat (ms,95%): 8.43 err/s: 0.00 reconn/s: 0.00
LINE_RE = re.compile(
    r"\[\s*(?P<t>\d+)s\s*\]\s+thds:\s*(?P<thds>\d+)\s+tps:\s*(?P<tps>[\d.]+)\s+qps:\s*(?P<qps>[\d.]+).*?"
    r"lat \(ms,95%\):\s*(?P<p95>[\d.]+)\s+err/s:?\s*(?P<err>[\d.]+)")


def sysbench_prepare(conn_args: list[str], tables: int, table_size: int) -> None:
    sh(["docker", "run", "--rm", "--network", NETWORK, SB_IMAGE, "oltp_write_only",
        *conn_args, f"--tables={tables}", f"--table-size={table_size}",
        f"--threads={min(tables, 16)}", "prepare"], timeout=6 * 3600)


class SysbenchRun:
    """Nis sysbench ne sfond (--time=0 = pa limit) dhe e ndalon me docker kill."""

    def __init__(self, conn_args: list[str], tables: int, table_size: int, rate: int,
                 threads: int, log_path: Path):
        self.cmd = ["docker", "run", "--rm", "--name", SB_CONTAINER, "--network", NETWORK,
                    SB_IMAGE, "oltp_write_only", *conn_args, f"--tables={tables}",
                    f"--table-size={table_size}", f"--threads={threads}", f"--rate={rate}",
                    "--time=0", "--report-interval=1", "--db-ps-mode=disable", "run"]
        self.log_path = Path(log_path)
        self.proc: subprocess.Popen | None = None
        self.t_start: float | None = None

    def start(self) -> None:
        sh(["docker", "rm", "-f", SB_CONTAINER], check=False)
        self._fh = open(self.log_path, "w")
        self.t_start = time.time()
        self.proc = subprocess.Popen(self.cmd, stdout=self._fh, stderr=subprocess.STDOUT)

    def stop(self) -> None:
        sh(["docker", "kill", SB_CONTAINER], check=False)
        if self.proc:
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self._fh.close()


def parse_sysbench_log(path: Path, t_start: float) -> list[dict]:
    """Kthen rreshta {'t': epoch, 'tps', 'qps', 'p95_ms', 'err_s'}."""
    rows = []
    with open(path, errors="replace") as f:
        for line in f:
            m = LINE_RE.search(line)
            if m:
                rows.append({"t": t_start + int(m["t"]), "tps": float(m["tps"]),
                             "qps": float(m["qps"]), "p95_ms": float(m["p95"]),
                             "err_s": float(m["err"])})
    return rows


def window_stats(rows: list[dict], t0: float, t1: float) -> dict:
    sel = [r for r in rows if t0 <= r["t"] <= t1]
    if not sel:
        return {"n": 0, "tps": None, "p95_ms": None}
    return {"n": len(sel),
            "tps": sum(r["tps"] for r in sel) / len(sel),
            "p95_ms": sum(r["p95_ms"] for r in sel) / len(sel)}
