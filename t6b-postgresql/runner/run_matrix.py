# Owner: Personi 2
"""Ekzekuton matricen e plote te eksperimentit. E rifillueshme: kapercen ekzekutimet e kryera.

  python -m runner.run_matrix --dbms pg                # matrica e plote per PostgreSQL
  python -m runner.run_matrix --dbms mariadb --pilot   # 1 perseritje, vetem 'small' (per Demo)
  python -m runner.run_matrix --dbms pg --list         # shfaq planin pa ekzekutuar
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import time

from common.config import load_config
from common.util import ROOT

from .run_one import run_one

RAW = ROOT / "results" / "raw"


def make_adapter(dbms: str, cfg: dict):
    if dbms == "pg":
        from pg.adapter import PostgresAdapter
        return PostgresAdapter(cfg)
    if dbms == "mariadb":
        from mariadb.adapter import MariaDBAdapter
        return MariaDBAdapter(cfg)
    raise ValueError(dbms)


def build_plan(cfg: dict, dbms: str, pilot: bool = False, only: str | None = None) -> list[dict]:
    reps = 1 if pilot else cfg["repetitions"]
    sizes = ["small"] if pilot else list(cfg["sizes"])
    plan = []
    if only in (None, "main"):
        for size in sizes:
            for st in cfg["strategies"]:
                for sc in cfg["scenarios"]:
                    for r in range(1, reps + 1):
                        plan.append(dict(experiment="main", dbms=dbms, size=size,
                                         load=cfg["main_load"], strategy=st, scenario=sc, rep=r))
    if only in (None, "writeload") and not pilot:
        wl = cfg["writeload_experiment"]
        wl_reps = wl.get("repetitions", reps)
        for load in wl["loads"]:
            for st in cfg["strategies"]:
                for sc in wl["scenarios"]:
                    for r in range(1, wl_reps + 1):
                        plan.append(dict(experiment="writeload", dbms=dbms, size=wl["size"],
                                         load=load, strategy=st, scenario=sc, rep=r))
    for p in plan:
        p["run_id"] = (f"{p['dbms']}-{p['experiment']}-{p['size']}-{p['load']}-"
                       f"{p['strategy']}-{p['scenario']}-r{p['rep']}")
    # Rendi: matrica kryesore para writeload; brenda saj perseritja 1 per te gjitha qelizat,
    # pastaj perseritja 2, etj. (rastesisht brenda cdo perseritje). Nese koha mbaron,
    # te dhenat mbeten te balancuara mes qelizave.
    rng = random.Random(cfg["seed"])
    rng.shuffle(plan)
    plan.sort(key=lambda p: (p["experiment"] != "main", p["rep"]))
    return plan


def done_ids(dbms: str, retry_errors: bool) -> set[str]:
    path = RAW / f"runs_{dbms}.jsonl"
    ids = set()
    if path.exists():
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            if d.get("status") == "done" or not retry_errors:
                ids.add(d["run_id"])
    return ids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dbms", required=True, choices=["pg", "mariadb"])
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--only", choices=["main", "writeload"])
    ap.add_argument("--retry-errors", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--scenario", choices=["drop_table", "corrupt_files", "instance_loss"])
    ap.add_argument("--strategy", choices=["logical", "physical", "pitr"])
    ap.add_argument("--size", choices=["small", "large"])
    ap.add_argument("--limit", type=int, default=None, help="ekzekuto vetem N ekzekutimet e para")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.v else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    plan = build_plan(cfg, a.dbms, a.pilot, a.only)
    skip = done_ids(a.dbms, a.retry_errors)
    todo = [p for p in plan if p["run_id"] not in skip]
    print(f"plan: {len(plan)} runs, done: {len(plan) - len(todo)}, todo: {len(todo)}")
    for key in ("scenario", "strategy", "size"):
        if getattr(a, key):
            todo = [p for p in todo if p[key] == getattr(a, key)]
            print(f"--{key}={getattr(a, key)}: {len(todo)} selected")
    if a.limit:
        todo = todo[: a.limit]
        print(f"--limit: running only {len(todo)}")
    if a.list:
        for p in todo:
            print(p["run_id"])
        return
    adapter = make_adapter(a.dbms, cfg)
    RAW.mkdir(parents=True, exist_ok=True)
    t_start = time.time()
    for i, spec in enumerate(todo, 1):
        logging.info("[%d/%d] %s", i, len(todo), spec["run_id"])
        res = run_one(adapter, spec, cfg, RAW / a.dbms / spec["run_id"])
        slim = {k: v for k, v in res.items() if k != "traceback"}
        with open(RAW / f"runs_{a.dbms}.jsonl", "a") as f:
            f.write(json.dumps(slim, default=str) + "\n")
        el = time.time() - t_start
        logging.info("   status=%s RTO=%.1fs RPO=%s tx / %ss | ETA %.1f h", res["status"],
                     res.get("rto_s") or -1, res.get("rpo_tx"), res.get("rpo_s"),
                     el / i * (len(todo) - i) / 3600)


if __name__ == "__main__":
    main()
