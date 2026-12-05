from __future__ import annotations
from abc import ABC, abstractmethod
from pathlib import Path
LEDGER_TABLE = 'rpo_ledger'
SYSBENCH_TABLES_PREFIX = 'sbtest'

class DBMSAdapter(ABC):
    name: str
    container: str

    def __init__(self, cfg: dict, run_dir: Path | None=None):
        self.cfg = cfg
        self.run_dir = run_dir

    @abstractmethod
    def start(self, archiving: bool=True) -> None:
        ...

    @abstractmethod
    def stop(self) -> None:
        ...

    @abstractmethod
    def kill(self) -> None:
        ...

    @abstractmethod
    def wait_ready(self, timeout: float) -> float:
        ...

    @abstractmethod
    def reset_to_golden(self, size: str) -> None:
        ...

    @abstractmethod
    def prepare_golden(self, size: str) -> dict:
        ...

    @abstractmethod
    def after_start_setup(self) -> None:
        ...

    @abstractmethod
    def ledger_connect(self):
        ...

    @abstractmethod
    def sysbench_conn_args(self) -> list[str]:
        ...

    @abstractmethod
    def backup(self, strategy: str) -> dict:
        pass

    @abstractmethod
    def incident_drop_table(self) -> dict:
        ...

    @abstractmethod
    def incident_corrupt_files(self, rng) -> dict:
        ...

    @abstractmethod
    def incident_instance_loss(self) -> dict:
        ...

    @abstractmethod
    def restore(self, strategy: str, scenario: str, incident: dict, backup: dict) -> dict:
        pass

    @abstractmethod
    def validate(self) -> dict:
        ...

    @abstractmethod
    def fetch_ledger_seqs(self) -> list[int]:
        ...

    @abstractmethod
    def db_size_bytes(self) -> int:
        ...

