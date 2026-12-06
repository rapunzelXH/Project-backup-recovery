# Owner: Personi 1 + Personi 2 (KONTRATA e perbashket - ndryshohet vetem me marreveshje te dyanshme)
"""Nderfaqja qe secili adapter DBMS duhet ta implementoje.

Personi 1 implementon pg/adapter.py, Personi 2 implementon mariadb/adapter.py.
Runner-i (runner/run_one.py) thirr VETEM keto metoda, prandaj te dy mund te
punojne paralelisht qe nga dita e pare.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

LEDGER_TABLE = "rpo_ledger"
SYSBENCH_TABLES_PREFIX = "sbtest"


class DBMSAdapter(ABC):
    name: str            # "pg" | "mariadb"
    container: str       # emri i kontejnerit kryesor

    def __init__(self, cfg: dict, run_dir: Path | None = None):
        self.cfg = cfg
        self.run_dir = run_dir

    # ---------- cikli i jetes ----------
    @abstractmethod
    def start(self, archiving: bool = True) -> None: ...
    @abstractmethod
    def stop(self) -> None: ...           # ndalim i paster (clean shutdown)
    @abstractmethod
    def kill(self) -> None: ...           # ndalim i menjehershem (SIGKILL)
    @abstractmethod
    def wait_ready(self, timeout: float) -> float: ...
    @abstractmethod
    def reset_to_golden(self, size: str) -> None: ...
    @abstractmethod
    def prepare_golden(self, size: str) -> dict: ...
    @abstractmethod
    def after_start_setup(self) -> None: ...   # p.sh. stanza-create / arkivuesi i binlog-ut

    # ---------- ngarkesa ----------
    @abstractmethod
    def ledger_connect(self):  # kthen nje lidhje DB-API me autocommit=False
        ...
    @abstractmethod
    def sysbench_conn_args(self) -> list[str]: ...

    # ---------- backup ----------
    @abstractmethod
    def backup(self, strategy: str) -> dict:
        """Kthen {'backup_ok', 'backup_bytes', 't_consistency', ...}.
        t_consistency = momenti (epoch) qe perfaqeson backup-i (fillimi per pg_dump,
        fundi per backup fizik)."""

    # ---------- incidentet (te gjeneruara sintetikisht ne laboratorin tone) ----------
    @abstractmethod
    def incident_drop_table(self) -> dict: ...
    @abstractmethod
    def incident_corrupt_files(self, rng) -> dict: ...
    @abstractmethod
    def incident_instance_loss(self) -> dict: ...

    # ---------- rikthimi ----------
    @abstractmethod
    def restore(self, strategy: str, scenario: str, incident: dict, backup: dict) -> dict:
        """Rikthen dhe nis serverin. Kthen {'restore_ok', fazat ..., 'error'?}.
        Duhet te ktheje vetem kur DB pranon lidhje."""

    # ---------- verifikimi ----------
    @abstractmethod
    def validate(self) -> dict: ...           # {'valid', 'tables_ok', 'detail'}
    @abstractmethod
    def fetch_ledger_seqs(self) -> list[int]: ...
    @abstractmethod
    def db_size_bytes(self) -> int: ...
