# Owner: Personi 1
"""Funksione ndihmese: komanda shell, docker compose, operacione mbi volumet, kohematesa."""
from __future__ import annotations

import logging
import shlex
import subprocess
import time
from pathlib import Path
from typing import Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "docker" / "docker-compose.yml"
VOLUMES = ROOT / "volumes"
FSUTIL_IMAGE = "t6b-fsutil:local"
DB_UID = "999:999"  # uid/gid e postgres dhe mysql ne imazhet zyrtare

log = logging.getLogger("t6b")


class CmdError(RuntimeError):
    def __init__(self, cmd, rc, out, err):
        super().__init__(f"command failed rc={rc}: {cmd}\nSTDOUT:{out[-2000:]}\nSTDERR:{err[-2000:]}")
        self.rc, self.out, self.err = rc, out, err


def sh(cmd: Sequence[str] | str, check: bool = True, timeout: float | None = None,
       env: dict | None = None, input: str | None = None) -> subprocess.CompletedProcess:
    """Ekzekuton nje komande dhe kthen rezultatin (stdout/stderr si tekst)."""
    shell = isinstance(cmd, str)
    printable = cmd if shell else " ".join(shlex.quote(c) for c in cmd)
    log.debug("$ %s", printable)
    import os
    full_env = None
    if env:
        full_env = os.environ.copy()
        full_env.update(env)
    p = subprocess.run(cmd, shell=shell, capture_output=True, text=True,
                       timeout=timeout, env=full_env, input=input)
    if check and p.returncode != 0:
        raise CmdError(printable, p.returncode, p.stdout, p.stderr)
    return p


def compose(*args: str, check: bool = True, env: dict | None = None,
            timeout: float | None = None) -> subprocess.CompletedProcess:
    return sh(["docker", "compose", "-f", str(COMPOSE_FILE), *args],
              check=check, env=env, timeout=timeout)


def fsutil(script: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    """Operacione mbi skedaret e volumeve brenda nje kontejneri ndihmes (pa sudo ne host).
    Volumet jane te montuara ne /v."""
    VOLUMES.mkdir(exist_ok=True)
    return sh(["docker", "run", "--rm", "-v", f"{VOLUMES}:/v", FSUTIL_IMAGE,
               "bash", "-c", "set -euo pipefail; " + script], timeout=timeout)


def ensure_volume_dirs(*names: str) -> None:
    for n in names:
        (VOLUMES / n).mkdir(parents=True, exist_ok=True)
    fsutil(" ".join(f"mkdir -p /v/{n} && chown {DB_UID} /v/{n};" for n in names))


def wipe_dir(name: str) -> None:
    fsutil(f"mkdir -p /v/{name} && find /v/{name} -mindepth 1 -delete && chown {DB_UID} /v/{name}")


def copy_dir(src: str, dst: str) -> None:
    """Kopjim i plote duke ruajtur pronesine dhe lejet."""
    fsutil(f"mkdir -p /v/{dst} && "
           f"find /v/{dst} -mindepth 1 -delete && "
           f"rsync -aHAX --numeric-ids "
           f"/v/{src}/ /v/{dst}/", timeout=7200)


def dir_size_bytes(name: str) -> int:
    out = fsutil(f"du -sb /v/{name} | cut -f1").stdout.strip()
    return int(out or 0)


def wait_until(fn: Callable[[], bool], timeout: float, interval: float = 1.0,
               what: str = "condition") -> float:
    """Pret derisa fn() te kthejë True. Kthen kohen e pritjes ne sekonda."""
    t0 = time.time()
    while True:
        try:
            if fn():
                return time.time() - t0
        except Exception as e:  # noqa: BLE001 - provat e gatishmerise mund te deshtojne
            log.debug("wait %s: %s", what, e)
        if time.time() - t0 > timeout:
            raise TimeoutError(f"timeout waiting for {what} after {timeout}s")
        time.sleep(interval)


class Phase:
    """Kohematës per fazat:  with Phase(d, 'restore'): ...  -> d['restore_s']"""

    def __init__(self, store: dict, name: str):
        self.store, self.name = store, name

    def __enter__(self):
        self.t0 = time.time()
        self.store[f"t_{self.name}_start"] = self.t0
        return self

    def __exit__(self, *exc):
        t1 = time.time()
        self.store[f"t_{self.name}_end"] = t1
        self.store[f"{self.name}_s"] = t1 - self.t0
        return False
