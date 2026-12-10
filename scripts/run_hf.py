"""Isolated entry point so the CLI runs under ``python3 -I``.

``-I`` ignores PYTHONPATH; this wrapper inserts the in-tree src directory on
sys.path explicitly before delegating to the horizonfeed CLI.
"""

import runpy
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
runpy.run_module("horizonfeed", run_name="__main__", alter_sys=True)
