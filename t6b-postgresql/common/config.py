# Owner: Personi 1
from __future__ import annotations

from pathlib import Path

import yaml

from .util import ROOT

CONFIG_PATH = ROOT / "config" / "experiment.yaml"


def load_config(path: Path | None = None) -> dict:
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for key in ("sizes", "write_loads", "strategies", "scenarios", "repetitions", "timing"):
        if key not in cfg:
            raise ValueError(f"config missing '{key}'")
    return cfg
