# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

def test_workflow_benchmark_entrypoint_exists():
    assert (Path(__file__).resolve().parents[1] / 'scripts' / 'workflow_benchmark.py').is_file()
