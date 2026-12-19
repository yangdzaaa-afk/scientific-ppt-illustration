# SPDX-License-Identifier: MIT
"""Reproduce the display subset from the original CC BY 4.0 Zenodo archive.

Data © 2025 Jan Dismas Buriánek et al., https://doi.org/10.5281/zenodo.17131804
See README.md for file numbering, acquisition ambiguity and attribution.
"""

import argparse
import csv
from decimal import Decimal
from hashlib import sha256
from io import TextIOWrapper
from itertools import zip_longest
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ARCHIVE = "5199526fa2bb6944175bddaa52cf4674203c6c51f558e0b272f9598713065cb4"
FILES = (23, 26, 27, 28, 29, 58, 59, 60, 61)


def voltammogram(archive, number):
    name = f"VZ2_015_021_VSCHT_D_{number:04d}_v2.txt"
    with (
        archive.open(name) as raw,
        TextIOWrapper(raw, encoding="ascii", newline="") as stream,
    ):
        rows = csv.reader(stream, delimiter=";")
        fields = next(rows)
        if fields[2:5] != ["Time (s)", "WE(1).Potential (V)", "WE(1).Current (A)"]:
            raise ValueError(f"Unexpected data columns in {name}")
        return [(v[3], Decimal(v[4])) for v in rows]


def subset(rows, stride):
    # Preserve measurement order, including local reversals and end samples.
    points = rows[::stride]
    if (len(rows) - 1) % stride:
        points.append(rows[-1])
    return points


def prepare(source, folder, *, stride=20):
    if folder.exists():
        raise FileExistsError(folder)
    if stride < 1:
        raise ValueError("A positive integer stride is required")
    with source.open("rb") as raw:
        digest = sha256()
        for chunk in iter(lambda: raw.read(1024 * 1024), b""):
            digest.update(chunk)
        if digest.hexdigest() != ARCHIVE:
            raise ValueError("Use the original v2 archive for Zenodo record 17131804")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp, ZipFile(source) as archive:
        dest = Path(tmp)
        labels = []
        columns = []
        for number in FILES:
            rows = voltammogram(archive, number)
            points = subset(rows, stride)
            labels.extend([f"E{number:04d}_V", f"I{number:04d}_mA"])
            columns.extend([[x for x, _ in points], [y * 1000 for _, y in points]])
            if number == 23:
                # Select first, then stride, so both endpoints survive.
                background = subset(
                    [
                        (x, y)
                        for x, y in rows
                        if Decimal("0.08") <= Decimal(x) <= Decimal("1.60")
                    ],
                    stride,
                )
                with (dest / "background.csv").open(
                    "x", newline="", encoding="utf8"
                ) as stream:
                    writer = csv.writer(stream, lineterminator="\n")
                    writer.writerow(["E0023_V", "I0023_uA"])
                    writer.writerows((x, y * 1000000) for x, y in background)
        with (dest / "lsv.csv").open("x", newline="", encoding="utf8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(labels)
            writer.writerows(zip_longest(*columns))
        copyfile(Path(__file__).with_name("request.json"), dest / "request.json")
        if folder.exists():
            raise FileExistsError(folder)
        dest.rename(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--stride", type=int, default=20, help="Use 1 for all measured points"
    )
    args = parser.parse_args()
    prepare(args.archive, args.folder, stride=args.stride)
