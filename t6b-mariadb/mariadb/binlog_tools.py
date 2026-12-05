from __future__ import annotations
import re

BINLOG_RE = re.compile("^mysql-bin\\.\\d{6}$")
AT_RE = re.compile("^# at (\\d+)")


def parse_backup_binlog_info(text: str) -> tuple[str, int]:
    parts = text.strip().split()
    return (parts[0], int(parts[1]))


def binlogs_from(files: list[str], start_file: str) -> list[str]:
    names = sorted((f for f in files if BINLOG_RE.match(f)))
    return [f for f in names if f >= start_file]


def find_drop_position(
    decoded: str, table: str = "rpo_ledger"
) -> int | None:
    last_at = None
    last_gtid_at = None
    drop_re = re.compile(
        f"DROP TABLE\\b.*\\b`?{re.escape(table)}`?", re.IGNORECASE
    )
    for line in decoded.splitlines():
        m = AT_RE.match(line)
        if m:
            last_at = int(m.group(1))
            continue
        if (
            "GTID" in line
            and ("\tGTID " in line or " GTID " in line)
            and ("Gtid_list" not in line)
        ):
            last_gtid_at = last_at
        if drop_re.search(line):
            return last_gtid_at if last_gtid_at is not None else last_at
    return None
