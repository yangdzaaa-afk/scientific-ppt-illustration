# SPDX-License-Identifier: MIT
"""Reproduce the selected tables from the original, unmodified Zenodo archive."""

import argparse
import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

SHA256 = "32de4a0969bdeac41b74a4da0fce6f513ea8133dcd5eacf5782c75989103b976"
FOLDER = "fig_03_EXAFS_FT_WT/"


def tables(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Use the original ZIP from Zenodo record 7096004")
    with ZipFile(io.BytesIO(data)) as z:

        def read(name, skip=1):
            rows = z.read(name).decode("ascii").splitlines()
            return [row.split("\t") for row in rows[skip:]]

        mu = read("fig_01_XANES/b_CuCHA_0.5-15_red-ox.txt")
        red = read(FOLDER + "a_RED_NO-NH3_200C_FT-EXAFS.txt")
        ox = read(FOLDER + "c_OX_O2_200C_FT-EXAFS.txt")
        wt = read(FOLDER + "d_OX_O2_200C_CuCHA_0.5-15_WT_zoom.txt", 0)
    if wt[:3] != [
        ["#matrix_dimensions (ColumnsxRows)=100x51"],
        ["#Map_Columns_to_x [k (Ang^-1)] from 0 Ang^-1 to 12 Ang^-1"],
        ["#Map_Rows_to_y [R (Ang)] from 1.9949 Ang to 4.0151 Ang"],
    ]:
        raise ValueError("Check WT coordinates against request.json")
    wt = wt[3:]
    if len(wt) != 51 or any(len(row) != 100 for row in wt):
        raise ValueError("WT matrix shape differs from the published grid")
    if [r[0] for r in red] != [r[0] for r in ox]:
        raise ValueError("Inconsistent R coordinates")
    return {
        "xanes.csv": [["E", "Reduced", "Ox. scan 1", "Ox. scan 10"]]
        + [[r[0], r[1], r[2], r[11]] for r in mu],
        "ft.csv": [["R", "Reduced", "Oxidized"]]
        + [[a[0], a[2], b[2]] for a, b in zip(red, ox, strict=True)],
        "wt.csv": wt,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    rows = tables(args.archive.read_bytes())
    args.destination.mkdir(parents=True, exist_ok=False)
    for filename, table in rows.items():
        with (args.destination / filename).open("x", encoding="utf8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(table)


if __name__ == "__main__":
    main()
