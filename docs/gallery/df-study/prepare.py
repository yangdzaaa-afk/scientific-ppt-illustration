# SPDX-License-Identifier: MIT
"""Prepare six panels from one Fe31 vacancy migration path, without starting Office."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scientific-ppt-illustration/scripts"))
from visual_fields import run
from neb_projection import read_outcar

HASHES = [
    "d7fe4bf787675ea44a55dcea4ce192451cab44aa05947fbb1431f4eaab4759a4",
    "8cd0d9426bbd13b2b6ca5d4463520447ef881eef5942ade3c50a95902ec65ae3",
    "0a59e4355a64e5cefc241cdfb5d2c05b340bd801528201a2300a495d58fefcec",
    "7d9a0ac83c97457bef46b0b9792223054f6894499f5ee701fa1d88156919a41b",
    "0ea5f685d66f8f401eef1ef94bc1d0b116b898323c36045c26b50d566c9dbab5",
]


def extract(directory):
    frames = []
    for i, digest in enumerate(HASHES):
        path = directory / f"{i:02d}" / "OUTCAR"
        with path.open("rb") as f:
            f.seek(-32768, 2)
            if hashlib.sha256(f.read()).hexdigest() != digest:
                raise ValueError(f"Unexpected OUTCAR suffix at image {i}")
        frames.append(read_outcar(path, ["Fe"] * 31))
    return frames


def prepare(output, raw=None):
    if raw is not None and extract(raw) != json.loads((HERE / "fe31.json").read_text()):
        raise ValueError("Public source does not reproduce the archived samples")
    run(HERE / "path.json", output)
    file = output / "request.json"
    request = json.loads(file.read_text(encoding="utf-8"))
    request.update(
        request=dict(
            page=[180, 101.25],
            columns=3,
            aspect=1.4,
            margin=3,
            clearance=1.2,
            labels=True,
            label_pt=8.5,
            font="Arial",
            tick_pt=24,
            title_pt=28,
            axis_pt=2.7,
            line_pt=4,
        ),
        purpose="paper",
        paginate=False,
    )
    panels = request["figures"][0]["panels"]
    labels = [
        "Initial site",
        "Highest sampled energy",
        "Final site",
        "Fe vacancy migration",
        "Local compression",
        "Fe spin projection",
    ]
    for i, (p, title) in enumerate(zip(panels, labels, strict=True)):
        p["label"] = chr(97 + i) + "    " + title
        if i >= 3:
            p.update(
                colors=[["#B95024", "#236980", "#986226"][i - 3]],
                symbol_pt=15,
                max_ticks=5,
                minor_ticks=True,
            )
            p["axes"][1] = [
                "Relative energy (eV)",
                "Mean Fe–Fe distance (Å)",
                "Local moment (μ_{B})",
            ][i - 3]
    file.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify-raw", type=Path)
    args = parser.parse_args()
    prepare(args.output, args.verify_raw)
