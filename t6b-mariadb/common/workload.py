from __future__ import annotations
import re
import subprocess
import time
from pathlib import Path
from .util import sh
SB_IMAGE = 't6b-sysbench:1.0.20'
SB_CONTAINER = 't6b-sb-run'
NETWORK = 't6b_default'
LINE_RE = re.compile(
    r'\[\s*(?P<t>\d+)s\s*\]\s+thds:\s*(?P<thds>\d+)'
    r'\s+tps:\s*(?P<tps>[\d.]+)'
    r'\s+qps:\s*(?P<qps>[\d.]+)'
    r'.*?lat \(ms,95%\):\s*(?P<p95>[\d.]+)'
    r'\s+err/s:?\s*(?P<err>[\d.]+)')


def sysbench_prepare(conn_args, tables, table_size):
    cmd = ['docker', 'run', '--rm', '--network', NETWORK,
           SB_IMAGE, 'oltp_write_only', *conn_args,
           f'--tables={tables}', f'--table-size={table_size}',
           f'--threads={min(tables, 16)}', 'prepare']
    sh(cmd, timeout=6 * 3600)


class SysbenchRun:

    def __init__(self, conn_args, tables, table_size, rate,
                 threads, log_path):
        self.cmd = ['docker', 'run', '--rm',
                    '--name', SB_CONTAINER,
                    '--network', NETWORK,
                    SB_IMAGE, 'oltp_write_only', *conn_args,
                    f'--tables={tables}',
                    f'--table-size={table_size}',
                    f'--threads={threads}', f'--rate={rate}',
                    '--time=0', '--report-interval=1',
                    '--db-ps-mode=disable', 'run']
        self.log_path = Path(log_path)
        self.proc = None
        self.t_start = None

    def start(self):
        sh(['docker', 'rm', '-f', SB_CONTAINER], check=False)
        self._fh = open(self.log_path, 'w')
        self.t_start = time.time()
        self.proc = subprocess.Popen(
            self.cmd, stdout=self._fh, stderr=subprocess.STDOUT)

    def stop(self):
        sh(['docker', 'kill', SB_CONTAINER], check=False)
        if self.proc:
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self._fh.close()


def parse_sysbench_log(path, t_start):
    rows = []
    with open(path, errors='replace') as f:
        for line in f:
            m = LINE_RE.search(line)
            if m:
                rows.append({'t': t_start + int(m['t']),
                             'tps': float(m['tps']),
                             'qps': float(m['qps']),
                             'p95_ms': float(m['p95']),
                             'err_s': float(m['err'])})
    return rows


def window_stats(rows, t0, t1):
    sel = [r for r in rows if t0 <= r['t'] <= t1]
    if not sel:
        return {'n': 0, 'tps': None, 'p95_ms': None}
    n = len(sel)
    return {'n': n,
            'tps': sum(r['tps'] for r in sel) / n,
            'p95_ms': sum(r['p95_ms'] for r in sel) / n}
