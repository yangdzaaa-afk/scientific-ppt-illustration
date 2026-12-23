# SPDX-License-Identifier: MIT
"""Repository-local entry point for the workflow benchmark."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "benchmarks" / "workflow_measure.py"), run_name="__main__")
