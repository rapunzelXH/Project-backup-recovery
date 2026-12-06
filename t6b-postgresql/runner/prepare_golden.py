# Owner: Personi 2 (perdor adapterat e te dy personave)
"""Gjeneron nje here te dhenat sintetike (sysbench) per cdo madhesi dhe ruan 'golden snapshot'.
Cdo ekzekutim pastaj nis nga kjo kopje identike.

  python -m runner.prepare_golden --dbms pg --size small large
"""
from __future__ import annotations

import argparse
import json
import logging

from common.config import load_config
from common.util import ROOT

from .run_matrix import make_adapter


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dbms", required=True, choices=["pg", "mariadb"])
    ap.add_argument("--size", nargs="+", default=None)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    adapter = make_adapter(a.dbms, cfg)
    out = ROOT / "results" / "golden"
    out.mkdir(parents=True, exist_ok=True)
    for size in a.size or list(cfg["sizes"]):
        logging.info("preparing %s/%s ...", a.dbms, size)
        info = adapter.prepare_golden(size)
        (out / f"{a.dbms}_{size}.json").write_text(json.dumps(info, indent=2))
        logging.info("done: %s", info)


if __name__ == "__main__":
    main()
