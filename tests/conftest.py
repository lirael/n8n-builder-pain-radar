import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def _trace_to_tmp(tmp_path, monkeypatch):
    from agent import config
    monkeypatch.setattr(config, "TRACE_DIR", tmp_path / "runs")
