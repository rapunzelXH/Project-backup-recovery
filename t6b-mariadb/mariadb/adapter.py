from __future__ import annotations
import time
from common.dbms_base import LEDGER_TABLE, DBMSAdapter
from common.util import (
    CmdError,
    compose,
    copy_dir,
    ensure_volume_dirs,
    fsutil,
    log,
    sh,
    wait_until,
    wipe_dir,
)
from common.workload import sysbench_prepare
from .binlog_tools import (
    binlogs_from,
    find_drop_position,
    parse_backup_binlog_info,
)

PASSWORD = "t6b-lab-only"
CLIENT = [
    "mariadb",
    "-h127.0.0.1",
    "--protocol=tcp",
    "-uroot",
    f"-p{PASSWORD}",
]


class MariaDBAdapter(DBMSAdapter):
    name = "mariadb"
    container = "t6b-mariadb"
    service = "mariadb"
    archiver = "t6b-binlog-archiver"
    DATA, BACKUP, ARCHIVE = (
        "ma_data",
        "ma_backup",
        "ma_binlog_archive",
    )

    def __init__(self, cfg, run_dir=None):
        super().__init__(cfg, run_dir)
        self.size: str | None = None
        self.parallel = int(cfg.get("mariadb", {}).get("parallel", 4))

    def _exec(self, *cmd: str, check=True, timeout=None):
        return sh(
            ["docker", "exec", self.container, *cmd],
            check=check,
            timeout=timeout,
        )

    def _bash(self, script: str, check=True, timeout=None):
        return self._exec(
            "bash",
            "-c",
            "set -o pipefail; " + script,
            check=check,
            timeout=timeout,
        )

    def sql(self, *sqls: str, check=True, timeout=None):
        return self._exec(
            *CLIENT,
            "-N",
            "-B",
            "bench",
            "-e",
            "; ".join(sqls),
            check=check,
            timeout=timeout,
        )

    def start(self, archiving: bool = True) -> None:
        ensure_volume_dirs(self.DATA, self.BACKUP, self.ARCHIVE)
        compose("up", "-d", "--no-deps", self.service)

    def stop(self) -> None:
        sh(["docker", "stop", "-t", "10", self.archiver], check=False)
        sh(["docker", "stop", "-t", "120", self.container], check=False)

    def kill(self) -> None:
        sh(["docker", "kill", self.container], check=False)
        sh(["docker", "stop", "-t", "5", self.archiver], check=False)

    def wait_ready(self, timeout: float = 1800) -> float:
        return wait_until(
            lambda: self.sql(
                "SELECT 1", check=False, timeout=20
            ).returncode
            == 0,
            timeout,
            1.0,
            "mariadb ready",
        )

    def after_start_setup(self) -> None:
        compose("up", "-d", "--no-deps", "binlog-archiver")
        wait_until(
            lambda: "mysql-bin."
            in fsutil(f"ls /v/{self.ARCHIVE}").stdout,
            120,
            1.0,
            "binlog archiver",
        )

    def reset_to_golden(self, size: str) -> None:
        self.size = size
        sh(
            ["docker", "rm", "-f", self.archiver, self.container],
            check=False,
        )
        copy_dir(f"golden_ma_{size}", self.DATA)
        wipe_dir(self.BACKUP)
        wipe_dir(self.ARCHIVE)

    def prepare_golden(self, size: str) -> dict:
        spec = self.cfg["sizes"][size]
        sh(
            ["docker", "rm", "-f", self.archiver, self.container],
            check=False,
        )
        ensure_volume_dirs(self.DATA, self.BACKUP, self.ARCHIVE)
        wipe_dir(self.DATA)
        self.start()
        self.wait_ready()
        self.sql(
            f"CREATE TABLE {LEDGER_TABLE} (client_seq BIGINT PRIMARY KEY, "
            "payload VARCHAR(64) NOT NULL, "
            "server_ts DATETIME(6) NOT NULL DEFAULT NOW(6)) "
            "ENGINE=InnoDB"
        )
        t0 = time.time()
        sysbench_prepare(
            self.sysbench_conn_args(),
            spec["tables"],
            spec["table_size"],
        )
        self.sql("RESET MASTER")
        db_bytes = self.db_size_bytes()
        self.stop()
        copy_dir(self.DATA, f"golden_ma_{size}")
        return {
            "dbms": self.name,
            "size": size,
            "db_bytes": db_bytes,
            "prepare_s": time.time() - t0,
            **spec,
        }

    def ledger_connect(self):
        import pymysql

        return pymysql.connect(
            host="127.0.0.1",
            port=3306,
            user="root",
            password=PASSWORD,
            database="bench",
            autocommit=False,
            connect_timeout=10,
        )

    def sysbench_conn_args(self) -> list[str]:
        return [
            "--db-driver=mysql",
            "--mysql-host=mariadb",
            "--mysql-port=3306",
            "--mysql-user=root",
            f"--mysql-password={PASSWORD}",
            "--mysql-db=bench",
        ]
    def backup(self, strategy: str) -> dict:
        r: dict = {
            "backup_tool": (
                "mariadb-dump"
                if strategy == "logical"
                else "mariadb-backup"
            )
        }
        t0 = time.time()
        try:
            fsutil(f"find /v/{self.BACKUP} -mindepth 1 -delete")
            if strategy == "logical":
                self._bash(
                    f"mariadb-dump -h127.0.0.1 --protocol=tcp -uroot "
                    f"-p{PASSWORD} --single-transaction --quick "
                    "--routines --triggers bench "
                    "| gzip -1 > /backup/dump.sql.gz",
                    timeout=12 * 3600,
                )
                t1 = time.time()
                r["t_consistency"] = t0
                path = f"/v/{self.BACKUP}/dump.sql.gz"
            else:
                self._exec(
                    "mariadb-backup",
                    "--backup",
                    "-uroot",
                    f"-p{PASSWORD}",
                    "--target-dir=/backup/phys",
                    f"--parallel={self.parallel}",
                    timeout=12 * 3600,
                )
                t1 = time.time()
                r["t_consistency"] = t1
                path = f"/v/{self.BACKUP}/phys"
            r["backup_bytes"] = int(
                fsutil(f"du -sb {path} | cut -f1").stdout
            )
            r["backup_ok"] = True
        except CmdError as e:
            t1 = time.time()
            r.update(backup_ok=False, backup_error=str(e)[:1000])
        r.update(t_backup_start=t0, t_backup_end=t1, backup_s=t1 - t0)
        return r

    def incident_drop_table(self) -> dict:
        out = self.sql(
            "SELECT UNIX_TIMESTAMP(NOW(6))",
            f"DROP TABLE {LEDGER_TABLE}",
        ).stdout
        return {"t_incident": float(out.strip().splitlines()[0])}

    def incident_corrupt_files(self, rng) -> dict:
        k = int(self.cfg.get("corruption", {}).get("pages_per_file", 8))
        files = [
            f"/v/{self.DATA}/bench/{LEDGER_TABLE}.ibd",
            f"/v/{self.DATA}/bench/sbtest1.ibd",
        ]
        self.stop()
        corrupted = []
        for f in files:
            size = int(fsutil(f"stat -c %s {f}").stdout.strip())
            npages = max(4, size // 16384)
            pages = sorted(
                rng.sample(range(3, npages), min(k, npages - 3))
            )
            cmds = " ".join(
                (
                    f"dd if=/dev/urandom of={f} bs=16384 count=1 "
                    f"seek={p} conv=notrunc status=none;"
                    for p in pages
                )
            )
            fsutil(cmds)
            corrupted.append(
                {"file": f, "pages": pages, "npages": npages}
            )
        self.start()
        detected, msg = (False, "")
        try:
            self.wait_ready(300)
            for t in (LEDGER_TABLE, "sbtest1"):
                p = self.sql(
                    f"SELECT COUNT(*) FROM {t} FORCE INDEX (PRIMARY)",
                    check=False,
                    timeout=3600,
                )
                if p.returncode != 0:
                    detected, msg = (
                        True,
                        msg + p.stderr.strip()[:300] + " ",
                    )
        except TimeoutError as e:
            detected, msg = (True, f"server did not start: {e}")
        if not detected:
            st = sh(
                [
                    "docker",
                    "inspect",
                    "-f",
                    "{{.State.Running}}",
                    self.container,
                ],
                check=False,
            )
            detected = st.stdout.strip() != "true"
        self.stop()
        return {
            "corrupted": corrupted,
            "corruption_detected": detected,
            "detect_msg": msg,
        }

    def incident_instance_loss(self) -> dict:
        self.kill()
        wipe_dir(self.DATA)
        return {}
    def _replay_binlogs(self, scenario: str, r: dict) -> None:
        info = fsutil(
            f"cat /v/{self.BACKUP}/phys/mariadb_backup_binlog_info"
        ).stdout
        start_file, start_pos = parse_backup_binlog_info(info)
        src = (
            "/backup/binlogs_local"
            if scenario in ("drop_table", "corrupt_files")
            else "/archive"
        )
        vsrc = (
            f"/v/{self.BACKUP}/binlogs_local"
            if src.startswith("/backup")
            else f"/v/{self.ARCHIVE}"
        )
        files = binlogs_from(
            fsutil(f"ls -1 {vsrc}").stdout.split(), start_file
        )
        if not files:
            raise CmdError(
                "binlog list",
                1,
                "",
                f"no binlogs >= {start_file} in {src}",
            )
        stop_args: list[str] = []
        if scenario == "drop_table":
            chosen = []
            for i, f in enumerate(files):
                args = ["mariadb-binlog", "--base64-output=decode-rows"]
                if i == 0:
                    args.append(f"--start-position={start_pos}")
                dec = self._exec(
                    *args, f"{src}/{f}", check=False, timeout=3600
                ).stdout
                chosen.append(f)
                pos = find_drop_position(dec)
                if pos is not None:
                    stop_args = [f"--stop-position={pos}"]
                    break
            files = chosen
            r["pitr_stop"] = (
                files[-1] + ":" + (
                    stop_args[0].split("=")[1] if stop_args else "END")
            )
        paths = " ".join((f"{src}/{f}" for f in files))
        p = self._bash(
            f"mariadb-binlog --start-position={start_pos} "
            + " ".join(stop_args) + " " + paths
            + " > /backup/replay.sql",
            check=False,
            timeout=6 * 3600,
        )
        r["binlog_rc"] = p.returncode
        r["binlog_stderr"] = p.stderr[-500:]
        r["t_binlog_decoded"] = time.time()
        self._bash(
            " ".join(CLIENT)
            + " --init-command='SET sql_log_bin=0'"
            + " < /backup/replay.sql",
            timeout=12 * 3600,
        )
        r["binlog_files"] = len(files)

    def restore(
        self, strategy: str, scenario: str, incident: dict, backup: dict
    ) -> dict:
        r: dict = {}
        t0 = time.time()
        try:
            self.stop()
            if strategy == "pitr" and scenario in (
                "drop_table",
                "corrupt_files",
            ):
                fsutil(
                    f"mkdir -p /v/{self.BACKUP}/binlogs_local && "
                    f"cp -a /v/{self.DATA}/mysql-bin.[0-9]* "
                    f"/v/{self.BACKUP}/binlogs_local/"
                )
            sh(
                ["docker", "rm", "-f", self.archiver, self.container],
                check=False,
            )
            wipe_dir(self.DATA)
            r["t_wipe_done"] = time.time()
            if strategy == "logical":
                self.start()
                self.wait_ready()
                r["t_instance_ready"] = time.time()
                p = self._bash(
                    "gunzip -c /backup/dump.sql.gz | "
                    + " ".join(CLIENT)
                    + " --init-command='SET sql_log_bin=0' bench",
                    check=False,
                    timeout=24 * 3600,
                )
                r["restore_rc"] = p.returncode
                if p.returncode != 0:
                    r["restore_stderr"] = p.stderr[-1000:]
            else:
                compose(
                    "run",
                    "--rm",
                    "--no-deps",
                    "--entrypoint",
                    "bash",
                    self.service,
                    "-c",
                    "set -e; mariadb-backup --prepare "
                    "--target-dir=/backup/phys; "
                    "mariadb-backup --copy-back "
                    "--target-dir=/backup/phys "
                    "--datadir=/var/lib/mysql "
                    f"--parallel={self.parallel}; "
                    "chown -R mysql:mysql /var/lib/mysql",
                    timeout=12 * 3600,
                )
                r["t_files_restored"] = time.time()
                self.start()
                self.wait_ready(self.cfg["timing"]["ready_timeout_s"])
                if strategy == "pitr":
                    self._replay_binlogs(scenario, r)
                r["restore_rc"] = 0
            r["restore_ok"] = r["restore_rc"] == 0
        except (CmdError, TimeoutError) as e:
            r.update(restore_ok=False, restore_error=str(e)[:1500])
            log.error("restore failed: %s", e)
        r.update(
            t_restore_start=t0,
            t_restore_end=time.time(),
            rto_s=time.time() - t0,
        )
        return r

    def validate(self) -> dict:
        spec = self.cfg["sizes"][self.size] if self.size else None
        counts, errors = ({}, [])
        n = spec["tables"] if spec else 0
        for t in [LEDGER_TABLE] + [
            f"sbtest{i}" for i in range(1, n + 1)
        ]:
            p = self.sql(
                f"SELECT COUNT(*) FROM {t}", check=False, timeout=3600
            )
            if p.returncode == 0:
                counts[t] = int(p.stdout.strip())
            else:
                errors.append(f"{t}: {p.stderr.strip()[:200]}")
        sb_ok = spec is not None and all(
            (
                counts.get(f"sbtest{i}") == spec["table_size"]
                for i in range(1, n + 1)
            )
        )
        return {
            "valid": not errors and sb_ok,
            "tables_ok": len(counts),
            "errors": errors,
            "sbtest_counts_ok": sb_ok,
        }

    def fetch_ledger_seqs(self) -> list[int]:
        p = self.sql(
            f"SELECT client_seq FROM {LEDGER_TABLE} ORDER BY 1",
            check=False,
            timeout=600,
        )
        return (
            [int(x) for x in p.stdout.split()]
            if p.returncode == 0
            else []
        )

    def db_size_bytes(self) -> int:
        out = self.sql(
            "SELECT SUM(data_length + index_length) "
            "FROM information_schema.tables "
            "WHERE table_schema = 'bench'"
        ).stdout.strip()
        return int(float(out or 0))
