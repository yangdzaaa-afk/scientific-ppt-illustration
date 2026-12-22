# SPDX-License-Identifier: MIT
"""Generate a synthetic XY plot request. The curves are not measurements."""

import argparse
import csv
import json
import math
from pathlib import Path


def example(folder):
    folder.mkdir(parents=True, exist_ok=False)
    names = ["Cu", "Ag", "Cu&Ag"]
    with (folder / "synthetic.csv").open("w", newline="", encoding="utf8") as stream:
        rows = csv.writer(stream)
        rows.writerow(["Potential (V vs. RHE)", *names])
        for i in range(151):
            potential = round(-0.8 + i * 0.006, 5)
            rows.writerow(
                [
                    potential,
                    *[
                        round(-a / (1 + math.exp((potential - b) * c)) - 0.7, 5)
                        for a, b, c in [
                            (44, -0.53, 10),
                            (36, -0.39, 13),
                            (68, -0.28, 12),
                        ]
                    ],
                ]
            )
    panel = {
        "id": "example",
        "source": "synthetic.csv",
        "kind": "line_symbol",
        "technique": "LSV",
        "x_unit": "rhe",
        "y_unit": "geometricArea",
        "series": names,
        "axis_options": {
            "x": {"range": [-0.85, 0.15], "step": 0.2, "minor_count": 1},
            "y": {"range": [-80, 10], "step": 20, "minor_count": 1},
        },
        "legend_policy": {
            "order": ["Cu&Ag", "Ag", "Cu"],
            "columns": 2,
            "corner": "top-left",
        },
    }
    request = {
        "purpose": "paper",
        "request": {"frame_width": 64, "frame_height": 49},
        "publication_pt": {
            "legend_pt": 7.5,
            "symbol_pt": 3.5,
            "tick_pt": 7.5,
            "title_pt": 8.5,
            "line_pt": 1.0,
            "axis_pt": 0.8,
        },
        "series_styles": {
            "Cu": {"marker": "circle", "fill": "solid", "marker_every": 10},
            "Ag": {"marker": "triangle", "fill": "open", "marker_every": 10},
            "Cu&Ag": {"marker": "square", "fill": "solid", "marker_every": 10},
        },
        "series_colors": dict(
            zip(names, ["#515151", "#F14040", "#1A6FDF"], strict=True)
        ),
        "figures": [{"name": "Synthetic polarization curves", "panels": [panel]}],
    }
    (folder / "request.json").write_text(
        json.dumps(request, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    example(parser.parse_args().folder)
