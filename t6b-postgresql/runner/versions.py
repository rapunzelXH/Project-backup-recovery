# Owner: Personi 2
"""Regjistron versionet e sakta (digest-et e imazheve, mjetet, host-in) -> results/versions_<host>.json"""
from __future__ import annotations

import json
import os
import platform
import sys
from importlib import metadata

from common.util import ROOT, sh


def cmd(*c: str) -> str:
    p = sh(list(c), check=False)
    return (p.stdout or p.stderr).strip()[:500]


def main() -> None:
    images = ["postgres:16.4-bookworm", "mariadb:11.4.3", "debian:12.7-slim",
              "t6b-postgres:16.4", "t6b-sysbench:1.0.20"]
    v = {
        "host": platform.node(), "platform": platform.platform(), "python": sys.version,
        "cpu_count": os.cpu_count(),
        "mem_total": cmd("bash", "-c", "grep MemTotal /proc/meminfo || sysctl hw.memsize"),
        "disk": cmd("df", "-h", str(ROOT)),
        "docker": cmd("docker", "version", "--format", "{{.Server.Version}}"),
        "images": {i: cmd("docker", "image", "inspect", "--format",
                          "{{json .RepoDigests}} {{.Id}}", i) for i in images},
        "pgbackrest": cmd("docker", "run", "--rm", "--entrypoint", "pgbackrest",
                          "t6b-postgres:16.4", "version"),
        "pg_dump": cmd("docker", "run", "--rm", "--entrypoint", "pg_dump",
                       "t6b-postgres:16.4", "--version"),
        "mariadb_backup": cmd("docker", "run", "--rm", "--entrypoint", "mariadb-backup",
                              "mariadb:11.4.3", "--version"),
        "mariadb_dump": cmd("docker", "run", "--rm", "--entrypoint", "mariadb-dump",
                            "mariadb:11.4.3", "--version"),
        "sysbench": cmd("docker", "run", "--rm", "t6b-sysbench:1.0.20", "--version"),
        "python_packages": {p: metadata.version(p) for p in
                            ("pandas", "scipy", "matplotlib", "psycopg", "PyMySQL", "PyYAML")
                            if _has(p)},
    }
    out = ROOT / "results" / f"versions_{platform.node()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(v, indent=2))
    print(out)


def _has(p: str) -> bool:
    try:
        metadata.version(p)
        return True
    except metadata.PackageNotFoundError:
        return False


if __name__ == "__main__":
    main()
