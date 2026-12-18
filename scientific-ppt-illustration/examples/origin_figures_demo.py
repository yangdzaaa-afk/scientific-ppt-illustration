# SPDX-License-Identifier: MIT
"""Create synthetic inputs only. No experimental values or journal rules."""

import json
import sys
from pathlib import Path


def example(folder):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "xy.csv").write_text(
        "Time (s),Signal (V)\n0,1\n1,2\n2,1\n3,3\n", encoding="utf-8"
    )
    (folder / "mat.csv").write_text(
        "0,1,2,2,1,0\n1,3,4,3,2,1\n3,4,5,4,3,2\n1,2,3,4,3,1\n0,1,1,2,2,0\n",
        encoding="utf-8",
    )
    cfg = {
        "journal": {"page": [188, 150], "width": 172},
        "profile": {"columns": 3},
        "request": {"columns": 2, "label_pt": 10},
        "figures": [
            {
                "name": "Figure 1",
                "panels": [
                    {"id": "F1a", "source": "xy.csv"},
                    {
                        "id": "F1b",
                        "source": "mat.csv",
                        "kind": "contour",
                        "xymap": [0, 5, 0, 4],
                        "axes": ["Time (s)", "Height (mm)"],
                        "fill_only": True,
                    },
                    {"id": "F1c", "source": "xy.csv", "kind": "scatter", "span": 2},
                ],
            }
        ],
    }
    (folder / "example.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


if __name__ == "__main__":
    example(Path(sys.argv[1]))
