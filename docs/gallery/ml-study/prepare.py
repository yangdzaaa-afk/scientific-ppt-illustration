# SPDX-License-Identifier: MIT
"""Generate Matbench Discovery screening diagnostics for a matched Fe cohort."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scientific-ppt-illustration/scripts"))
from origin_analysis import analyze

FILES = {
    "71653870": "68441da399d68f0da3183c692f51b115957e8da1e2ed809fd03e8859302992a2",
    "71653801": "b46584771b4612fd6a2d7020490a0d108b62d53d38f447cc79e5bfc530183496",
    "72134203": "9c41f2e0d125ba7038b6043d48bb9fc8d29a73ad3c8f1c21df5304ee3bee6768",
}
HEADER = [
    "material_id",
    "formula",
    "hull_DFT",
    "formation_DFT",
    "formation_CHGNet",
    "formation_M3GNet",
]


def reconstruct(raw):
    selected = {}
    for i, (file_id, digest) in enumerate(FILES.items()):
        path = raw / (file_id + ".csv.gz")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected dataset version for {file_id}")
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = row["material_id"]
                if i == 0:
                    if row["unique_prototype"] == "True" and re.search(
                        r"\bFe\d", row["formula"]
                    ):
                        if key in selected:
                            raise ValueError("Duplicate WBM reference")
                        selected[key] = [
                            key,
                            row["formula"],
                            row["e_above_hull_mp2020_corrected_ppd_mp"],
                            row["e_form_per_atom_mp2020_corrected"],
                        ]
                elif key in selected:
                    if len(selected[key]) != 3 + i:
                        raise ValueError("Model ID duplicated or missing")
                    selected[key].append(row["e_form_per_atom"])
    return list(selected.values())


def prepare(output, raw=None):
    with gzip.open(HERE / "fe.csv.gz", "rt", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        if next(reader) != HEADER:
            raise ValueError("Unexpected cohort header")
        rows = list(reader)
    if raw is not None and rows != reconstruct(raw):
        raise ValueError("Published tables do not reproduce the archived subset")
    if len(rows) != 15311 or len({row[0] for row in rows}) != len(rows):
        raise ValueError("Incomplete cohort")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        job = json.loads((HERE / "screen.json").read_text(encoding="utf-8"))
        # Round the sum to the six-decimal resolution of the public reference table.
        with (folder / "aligned.csv").open("x", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["CohortRow", "WBM", "DFT", "CHGNet", "M3GNet"])
            for n, (material, _, hull, energy, *models) in enumerate(rows, 1):
                writer.writerow(
                    [
                        n,
                        int(material.split("-")[1]),
                        round(float(hull) * 1000, 3),
                        *(
                            round(
                                (float(hull) + float(estimate) - float(energy)) * 1000,
                                3,
                            )
                            for estimate in models
                        ),
                    ]
                )
        (folder / "screen.json").write_text(json.dumps(job), encoding="utf-8")
        analyze(folder / "screen.json", folder / "prepared")
        root = folder / "prepared"
        (folder / "aligned.csv").rename(root / "aligned.csv")
        (folder / "screen.json").rename(root / "screen.json")
        request = json.loads((root / "request.json").read_text(encoding="utf-8"))
        labels = [
            "CHGNet · counts",
            "M3GNet · counts",
            "Formation energy error",
            "Stable hits recovered",
            "Precision at budget",
            "F_{1} by WBM batch",
        ]
        panels = request["figures"][0]["panels"]
        for i, (p, label) in enumerate(zip(panels, labels, strict=True)):
            p["label"] = chr(97 + i) + "    " + label
            if i < 2:
                p["drawing"] = {"xlim": [-100, 500, 100], "ylim": [-100, 500, 100]}
                continue
            p["colors"] = (["#C5CED4"] if i in (3, 4) else []) + ["#136B75", "#C1592A"]
            if i in (2, 5):
                p["drawing"]["ylim"] = [0, 120, 30] if i == 2 else [0, 80, 20]
        (root / "request.json").write_text(
            json.dumps(request, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if output.exists():
            raise FileExistsError(output)
        root.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify-raw", type=Path)
    args = parser.parse_args()
    prepare(args.output, args.verify_raw)
