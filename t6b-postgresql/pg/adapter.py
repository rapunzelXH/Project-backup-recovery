# Owner: Personi 1
"""Adapter PostgreSQL 16 + pg_dump (logjik) + pgBackRest (fizik) + pgBackRest/WAL (PITR)."""
from __future__ import annotations

import json
import time

from common.dbms_base import LEDGER_TABLE, DBMSAdapter
from common.util import (CmdError, compose, copy_dir, ensure_volume_dirs, fsutil, log, sh,
                         wait_until, wipe_dir)
from common.workload import sysbench_prepare

PASSWORD = "t6b-lab-only"
ARCHIVE_ON = "pgbackrest --stanza=main archive-push %p"


class PostgresAdapter(DBMSAdapter):
    name = "pg"
    container = "t6b-postgres"
    service = "postgres"
    DATA, REPO, BACKUP = "pg_data", "pg_repo", "pg_backup"

    def __init__(self, cfg, run_dir=None):
        super().__init__(cfg, run_dir)
        self.size: str | None = None
        self.jobs = int(cfg.get("postgres", {}).get("process_max", 4))
        self.archive_timeout = str(cfg.get("postgres", {}).get("archive_timeout_s", 30))

    # ------------------------------------------------------------------ helpers
    def _env(self, archiving: bool) -> dict:
        return {"PG_ARCHIVE_COMMAND": ARCHIVE_ON if archiving else "/bin/true",
                "PG_ARCHIVE_TIMEOUT": self.archive_timeout}

    def _exec(self, *cmd: str, check=True, timeout=None):
        return sh(["docker", "exec", "-u", "postgres", "-e", f"PGPASSWORD={PASSWORD}",
                   self.container, *cmd], check=check, timeout=timeout)

    def psql(self, *sqls: str, check=True, timeout=None):
        args = ["psql", "-X", "-h", "127.0.0.1", "-U", "postgres", "-d", "bench",
                "-v", "ON_ERROR_STOP=1", "-At"]
        for s in sqls:
            args += ["-c", s]
        return self._exec(*args, check=check, timeout=timeout)

    def _pgbackrest_oneoff(self, *args: str, timeout=None):
        """pgBackRest restore kur serveri eshte i ndalur (kontejner i perkohshem)."""
        return compose("run", "--rm", "--no-deps", "-u", "postgres", "--entrypoint", "pgbackrest",
                       self.service, "--stanza=main", *args, env=self._env(True), timeout=timeout)

    # ------------------------------------------------------------------ lifecycle
    def start(self, archiving: bool = True) -> None:
        ensure_volume_dirs(self.DATA, self.REPO, self.BACKUP)
        compose("up", "-d", "--no-deps", self.service, env=self._env(archiving))

    def stop(self) -> None:
        sh(["docker", "stop", "-t", "120", self.container], check=False)

    def kill(self) -> None:
        sh(["docker", "kill", self.container], check=False)

    def wait_ready(self, timeout: float = 1800) -> float:
        # TCP (jo socket): serveri i perkohshem gjate initdb degjon vetem ne socket.
        return wait_until(lambda: self.psql("SELECT pg_is_in_recovery()", check=False,
                                            timeout=20).stdout.strip() == "f",
                          timeout, 1.0, "postgres ready")

    def after_start_setup(self) -> None:
        self._exec("pgbackrest", "--stanza=main", "stanza-create", timeout=300)
        self._exec("pgbackrest", "--stanza=main", "check", timeout=300)

    def reset_to_golden(self, size: str) -> None:
        self.size = size
        sh(["docker", "rm", "-f", self.container], check=False)
        copy_dir(f"golden_pg_{size}", self.DATA)
        wipe_dir(self.REPO)
        wipe_dir(self.BACKUP)

    def prepare_golden(self, size: str) -> dict:
        spec = self.cfg["sizes"][size]
        sh(["docker", "rm", "-f", self.container], check=False)
        ensure_volume_dirs(self.DATA, self.REPO, self.BACKUP)
        wipe_dir(self.DATA)
        self.start(archiving=False)
        self.wait_ready()
        self.psql(f"CREATE TABLE {LEDGER_TABLE} (client_seq bigint PRIMARY KEY, "
                  "payload text NOT NULL, server_ts timestamptz NOT NULL DEFAULT clock_timestamp())")
        t0 = time.time()
        sysbench_prepare(self.sysbench_conn_args(), spec["tables"], spec["table_size"])
        self.psql("VACUUM ANALYZE", timeout=7200)
        self.psql("CHECKPOINT")
        db_bytes = self.db_size_bytes()
        self.stop()
        copy_dir(self.DATA, f"golden_pg_{size}")
        return {"dbms": self.name, "size": size, "db_bytes": db_bytes,
                "prepare_s": time.time() - t0, **spec}

    # ------------------------------------------------------------------ workload
    def ledger_connect(self):
        import psycopg
        return psycopg.connect(host="127.0.0.1", port=5433, dbname="bench", user="postgres",
                               password=PASSWORD, autocommit=False, connect_timeout=10)

    def sysbench_conn_args(self) -> list[str]:
        return ["--db-driver=pgsql", "--pgsql-host=postgres", "--pgsql-port=5432",
                "--pgsql-user=postgres", f"--pgsql-password={PASSWORD}", "--pgsql-db=bench"]

    # ------------------------------------------------------------------ backup
    def backup(self, strategy: str) -> dict:
        r: dict = {"backup_tool": "pg_dump" if strategy == "logical" else "pgBackRest"}
        t0 = time.time()
        try:
            if strategy == "logical":
                fsutil(f"find /v/{self.BACKUP} -mindepth 1 -delete")
                self._exec("pg_dump", "-h", "127.0.0.1", "-U", "postgres", "-Fd",
                           "-j", str(self.jobs), "-Z", "1", "-f", "/backup/dump", "bench",
                           timeout=6 * 3600)
                t1 = time.time()
                r["backup_bytes"] = int(fsutil(f"du -sb /v/{self.BACKUP}/dump | cut -f1").stdout)
                r["t_consistency"] = t0       # pg_dump: snapshot ne fillim
            else:
                self._exec("pgbackrest", "--stanza=main", "--type=full", "backup", timeout=6 * 3600)
                t1 = time.time()
                info = json.loads(self._exec("pgbackrest", "--stanza=main", "--output=json",
                                             "info").stdout)
                last = info[0]["backup"][-1]
                r["backup_bytes"] = int(last["info"]["repository"]["delta"])
                r["backup_label"] = last["label"]
                r["t_consistency"] = t1       # backup fizik: konsistent ne fund
            r["backup_ok"] = True
        except CmdError as e:
            t1 = time.time()
            r.update(backup_ok=False, backup_error=str(e)[:1000])
        r.update(t_backup_start=t0, t_backup_end=t1, backup_s=t1 - t0)
        return r

    # ------------------------------------------------------------------ incidents
    def incident_drop_table(self) -> dict:
        out = self.psql("SELECT extract(epoch from clock_timestamp())::text || '|' || "
                        "clock_timestamp()::text", f"DROP TABLE {LEDGER_TABLE}").stdout
        first = out.strip().splitlines()[0]
        epoch, ts = first.split("|", 1)
        return {"t_incident": float(epoch), "pitr_target": ts}

    def _relfile(self, table: str) -> str:
        rel = self.psql(f"SELECT pg_relation_filepath('{table}')").stdout.strip()
        return f"/v/{self.DATA}/{rel}"

    def incident_corrupt_files(self, rng) -> dict:
        k = int(self.cfg.get("corruption", {}).get("pages_per_file", 8))
        files = [self._relfile(LEDGER_TABLE), self._relfile("sbtest1")]
        self.stop()
        corrupted = []
        for f in files:
            size = int(fsutil(f"stat -c %s {f}").stdout.strip())
            npages = max(1, size // 8192)
            pages = sorted(rng.sample(range(npages), min(k, npages)))
            cmds = " ".join(f"dd if=/dev/urandom of={f} bs=8192 count=1 seek={p} conv=notrunc "
                            "status=none;" for p in pages)
            fsutil(cmds)
            corrupted.append({"file": f, "pages": pages, "npages": npages})
        # A e zbulon DBMS korruptimin? (checksums te aktivizuara me initdb --data-checksums)
        self.start(archiving=True)
        detected, msg = False, ""
        try:
            self.wait_ready(300)
            for t in (LEDGER_TABLE, "sbtest1"):
                p = self.psql(f"SELECT count(*) FROM {t}", check=False, timeout=3600)
                if p.returncode != 0:
                    detected, msg = True, (msg + p.stderr.strip()[:300] + " ")
        except TimeoutError as e:
            detected, msg = True, f"server did not start: {e}"
        self.stop()
        return {"corrupted": corrupted, "corruption_detected": detected, "detect_msg": msg}

    def incident_instance_loss(self) -> dict:
        self.kill()
        wipe_dir(self.DATA)   # humbje e plote e instances (data + pg_wal); repo mbijeton
        return {}

    # ------------------------------------------------------------------ restore
    def restore(self, strategy: str, scenario: str, incident: dict, backup: dict) -> dict:
        r: dict = {}
        t0 = time.time()
        try:
            self.stop()   # ne drop_table serveri eshte ende ndezur
            if strategy == "pitr" and scenario in ("drop_table", "corrupt_files"):
                # pg_wal eshte i paprekur: ruajme segmentet qe s'jane arkivuar ende
                fsutil(f"mkdir -p /v/{self.BACKUP}/saved_wal && "
                       f"find /v/{self.DATA}/pg_wal -maxdepth 1 -type f "
                       "-regextype posix-extended -regex '.*/[0-9A-F]{24}' "
                       f"-exec cp -a {{}} /v/{self.BACKUP}/saved_wal/ \\;")
            sh(["docker", "rm", "-f", self.container], check=False)
            wipe_dir(self.DATA)
            r["t_wipe_done"] = time.time()

            if strategy == "logical":
                self.start(archiving=False)        # instance e re bosh (initdb)
                self.wait_ready()
                r["t_instance_ready"] = time.time()
                p = self._exec("pg_restore", "-h", "127.0.0.1", "-U", "postgres", "-d", "bench",
                               "-j", str(self.jobs), "--no-owner", "/backup/dump",
                               check=False, timeout=12 * 3600)
                r["restore_rc"] = p.returncode
                if p.returncode != 0:
                    r["restore_stderr"] = p.stderr[-1000:]
            else:
                args = ["--delta"]
                if strategy == "physical":
                    args += ["--type=immediate", "--target-action=promote"]
                elif scenario == "drop_table":
                    args += ["--type=time", f"--target={incident['pitr_target']}",
                             "--target-action=promote"]
                # pitr per corrupt/instance_loss: --type=default = deri ne fund te WAL
                self._pgbackrest_oneoff(*args, "restore", timeout=12 * 3600)
                r["t_files_restored"] = time.time()
                if strategy == "pitr" and scenario in ("drop_table", "corrupt_files"):
                    fsutil(f"cp -a /v/{self.BACKUP}/saved_wal/. /v/{self.DATA}/pg_wal/ && "
                           f"chown -R 999:999 /v/{self.DATA}/pg_wal")
                self.start(archiving=True)
                self.wait_ready(self.cfg["timing"]["ready_timeout_s"])
                r["restore_rc"] = 0
            r["restore_ok"] = r["restore_rc"] == 0
        except (CmdError, TimeoutError) as e:
            r.update(restore_ok=False, restore_error=str(e)[:1500])
            log.error("restore failed: %s", e)
        r.update(t_restore_start=t0, t_restore_end=time.time(),
                 rto_s=time.time() - t0)
        return r

    # ------------------------------------------------------------------ validation
    def validate(self) -> dict:
        spec = self.cfg["sizes"][self.size] if self.size else None
        counts, errors = {}, []
        tables = [LEDGER_TABLE] + [f"sbtest{i}" for i in range(1, (spec or {"tables": 0})["tables"] + 1)]
        for t in tables:
            p = self.psql(f"SELECT count(*) FROM {t}", check=False, timeout=3600)
            if p.returncode == 0:
                counts[t] = int(p.stdout.strip())
            else:
                errors.append(f"{t}: {p.stderr.strip()[:200]}")
        sb_ok = spec is not None and all(counts.get(f"sbtest{i}") == spec["table_size"]
                                         for i in range(1, spec["tables"] + 1))
        return {"valid": not errors and sb_ok, "tables_ok": len(counts), "errors": errors,
                "sbtest_counts_ok": sb_ok}

    def fetch_ledger_seqs(self) -> list[int]:
        p = self.psql(f"SELECT client_seq FROM {LEDGER_TABLE} ORDER BY 1", check=False, timeout=600)
        if p.returncode != 0:
            return []
        return [int(x) for x in p.stdout.split()]

    def db_size_bytes(self) -> int:
        return int(self.psql("SELECT pg_database_size('bench')").stdout.strip())
