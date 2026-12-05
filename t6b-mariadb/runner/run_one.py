from __future__ import annotations
import json
import platform
import random
import time
import traceback
from pathlib import Path
from common.ledger_writer import LedgerWriter, read_ledger_csv
from common.monitor import DockerStatsMonitor, cpu_window_mean
from common.rpo import compute_rpo
from common.util import log
from common.workload import (
    SysbenchRun,
    parse_sysbench_log,
    window_stats,
)


def pct_change(base, new):
    if base in (None, 0) or new is None:
        return None
    return 100.0 * (new - base) / base


def run_one(adapter, spec: dict, cfg: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    adapter.run_dir = out_dir
    size, strategy, scenario = (
        spec["size"],
        spec["strategy"],
        spec["scenario"],
    )
    sz = cfg["sizes"][size]
    rng = random.Random(f"{cfg['seed']}-{spec['run_id']}")
    res: dict = {
        **spec,
        "status": "started",
        "t_run_start": time.time(),
        "host": platform.node(),
    }
    sb = lw = mon = None
    try:
        adapter.reset_to_golden(size)
        adapter.start(archiving=True)
        adapter.wait_ready()
        adapter.after_start_setup()
        res["db_bytes"] = adapter.db_size_bytes()
        mon = DockerStatsMonitor(
            adapter.container, out_dir / "docker_stats.csv"
        )
        mon.start()
        sb = SysbenchRun(
            adapter.sysbench_conn_args(),
            sz["tables"],
            sz["table_size"],
            cfg["write_loads"][spec["load"]],
            cfg["sysbench_threads"],
            out_dir / "sysbench.log",
        )
        sb.start()
        lw = LedgerWriter(
            adapter.ledger_connect,
            out_dir / "ledger.csv",
            cfg["ledger_rate_per_s"],
        )
        lw.start()
        time.sleep(cfg["timing"]["warmup_s"])
        b = adapter.backup(strategy)
        res.update(b)
        if not b.get("backup_ok"):
            raise RuntimeError(
                f"backup failed: {b.get('backup_error')}"
            )
        time.sleep(cfg["timing"]["gap_after_backup_s"])
        if scenario == "drop_table":
            inc = adapter.incident_drop_table()
            lw.stop()
            sb.stop()
        else:
            lw.stop()
            sb.stop()
            t_inc = time.time()
            inc = (
                adapter.incident_corrupt_files(rng)
                if scenario == "corrupt_files"
                else adapter.incident_instance_loss()
            )
            inc.setdefault("t_incident", t_inc)
        mon.stop()
        res.update({k: v for k, v in inc.items() if k != "corrupted"})
        res["corrupted"] = inc.get("corrupted")
        res["writer_error"] = lw.error
        res["consistency_lag_s"] = (
            res["t_incident"] - b["t_consistency"]
        )
        rr = adapter.restore(strategy, scenario, inc, b)
        res.update(rr)
        v = (
            adapter.validate()
            if rr.get("restore_ok")
            else {"valid": False, "errors": ["restore failed"]}
        )
        res.update({f"val_{k}": val for k, val in v.items()})
        seqs = (
            adapter.fetch_ledger_seqs() if rr.get("restore_ok") else []
        )
        acked = read_ledger_csv(out_dir / "ledger.csv")
        rpo = compute_rpo(acked, seqs, lw.t_start)
        res.update(rpo)
        res["restore_success"] = bool(
            rr.get("restore_ok")
            and v.get("valid")
            and rpo["prefix_consistent"]
        )
        rows = parse_sysbench_log(out_dir / "sysbench.log", sb.t_start)
        base = window_stats(rows, sb.t_start + 15, b["t_backup_start"])
        during = window_stats(
            rows, b["t_backup_start"], b["t_backup_end"]
        )
        res.update(
            base_tps=base["tps"],
            backup_tps=during["tps"],
            base_p95_ms=base["p95_ms"],
            backup_p95_ms=during["p95_ms"],
            tps_change_pct=pct_change(base["tps"], during["tps"]),
            p95_change_pct=pct_change(base["p95_ms"], during["p95_ms"]),
            base_cpu_pct=cpu_window_mean(
                out_dir / "docker_stats.csv",
                sb.t_start + 15,
                b["t_backup_start"],
            ),
            backup_cpu_pct=cpu_window_mean(
                out_dir / "docker_stats.csv",
                b["t_backup_start"],
                b["t_backup_end"],
            ),
        )
        res["status"] = "done"
    except Exception as e:
        res["status"] = "harness_error"
        res["error"] = f"{type(e).__name__}: {e}"[:2000]
        res["traceback"] = traceback.format_exc()[-4000:]
        log.error("run %s failed: %s", spec["run_id"], e)
    finally:
        for obj in (lw, sb, mon):
            try:
                if obj is not None:
                    obj.stop()
            except Exception:
                pass
        res["t_run_end"] = time.time()
        with open(out_dir / "result.json", "w") as f:
            json.dump(res, f, indent=2, default=str)
    return res
