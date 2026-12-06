# Owner: Personi 1
"""Shkruesi i "ledger"-it per matjen e RPO-se.

Cdo transaksion fut nje rresht me nje numer rendor (client_seq) ne tabelen rpo_ledger.
VETEM pasi COMMIT kthehet me sukses, (seq, koha) shkruhet ne nje CSV lokal (me fsync).
Pas rikthimit krahasojme: cfare ishte konfirmuar te klienti vs cfare ekziston ne DB.
  RPO_tx = numri i transaksioneve te konfirmuara qe mungojne
  RPO_s  = koha e konfirmimit te fundit - koha e transaksionit te fundit te rikuperuar
"""
from __future__ import annotations

import csv
import os
import threading
import time
from pathlib import Path
from typing import Callable


class LedgerWriter(threading.Thread):
    def __init__(self, connect: Callable, csv_path: Path, rate_per_s: float,
                 placeholder: str = "%s"):
        super().__init__(daemon=True, name="ledger-writer")
        self.connect = connect
        self.csv_path = Path(csv_path)
        self.interval = 1.0 / rate_per_s
        self.ph = placeholder
        self._stop_event = threading.Event()
        self.last_seq = 0
        self.last_ack_t: float | None = None
        self.error: str | None = None
        self.t_start: float | None = None

    def stop(self, timeout: float = 10) -> None:
        self._stop_event.set()
        self.join(timeout)

    def run(self) -> None:
        conn = self.connect()
        cur = conn.cursor()
        sql = f"INSERT INTO rpo_ledger (client_seq, payload) VALUES ({self.ph}, {self.ph})"
        self.t_start = time.time()
        next_t = self.t_start
        with open(self.csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["client_seq", "t_ack"])
            seq = 0
            while not self._stop_event.is_set():
                seq += 1
                try:
                    cur.execute(sql, (seq, f"payload-{seq:012d}"))
                    conn.commit()
                except Exception as e:  # noqa: BLE001 - incidenti (DROP/kill) shkakton gabim
                    self.error = f"{type(e).__name__}: {e}"[:500]
                    break
                t_ack = time.time()
                w.writerow([seq, f"{t_ack:.6f}"])
                f.flush()
                os.fsync(f.fileno())
                self.last_seq, self.last_ack_t = seq, t_ack
                next_t += self.interval
                delay = next_t - time.time()
                if delay > 0:
                    self._stop_event.wait(delay)
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def read_ledger_csv(path: Path) -> list[tuple[int, float]]:
    with open(path, newline="") as f:
        r = csv.DictReader(f)
        return [(int(row["client_seq"]), float(row["t_ack"])) for row in r]
