# SPDX-License-Identifier: MIT
"""Native coordinates for completed electronic-structure and vibrational results."""

import numpy as np
from origin_distributions import Panel

MODES = {"cohp", "coop", "icohp", "phonon", "levels"}


def electronic(job, col):
    mode = job["mode"]
    axes = job["axes"]
    p = Panel(axes)
    metrics = {}
    if mode == "levels":
        energy = col(job["energy_eV"]) - float(job["reference_eV"])
        groups = col(job["group"])
        keys = np.unique(groups)
        names = [job.get("names", {}).get(f"{g:g}", f"{g:g}") for g in keys]
        labels = []
        if len(keys) > 40:
            raise ValueError("Use at most 40 level groups per panel")
        for i, key in enumerate(keys, 1):
            values = np.sort(energy[groups == key])
            p.segments(
                names[i - 1], [[(i - 0.27, e), (i + 0.27, e)] for e in values], i - 1
            )
            labels.extend([[i + 0.28, e, f"{e:.2f}"] for e in values])
        p.options["drawing"].update(categories=names, xlim=[0.4, len(keys) + 0.85, 1])
        if job.get("show_values", True):
            p.options["drawing"]["labels"] = labels
        metrics["reference_eV"] = job["reference_eV"]
    else:
        fields = job["series"]
        if not fields or len(set(fields)) != len(fields):
            raise ValueError("Specify distinct series")
        if mode == "phonon":
            x = col(job["distance"])
            if np.any(np.diff(x) < 0) or not np.ptp(x):
                raise ValueError("Use continuous nondecreasing path distances")
            for key in fields:
                p.trace(key, x, col(key))
            low, high = (
                min(col(k).min() for k in fields),
                max(col(k).max() for k in fields),
            )
            if low < 0 < high:
                p.trace("Zero", [x.min(), x.max()], [0, 0])
                p.options["drawing"]["muted"] = [len(fields)]
            p.options["drawing"]["labels"] = []
            for at, text in job.get("boundaries", []):
                if not x.min() <= at <= x.max():
                    raise ValueError("Boundary outside phonon path")
                p.trace(str(text), [at, at], [low, high])
                p.options["drawing"].setdefault("muted", []).append(
                    len(p.columns) // 2 - 1
                )
                p.options["drawing"]["labels"].append([at, low, str(text)])
            metrics["minimum_frequency"] = float(low)
        else:
            energy = col(job["energy_eV"]) - float(job["reference_eV"])
            if not (np.all(np.diff(energy) > 0) or np.all(np.diff(energy) < 0)):
                raise ValueError("Energy must be monotone")
            negate = job["negate"]
            if type(negate) is not bool:
                raise ValueError("negate must be boolean")
            on_y = job.get("energy_on_y", True)
            if type(on_y) is not bool:
                raise ValueError("energy_on_y must be boolean")
            for key in fields:
                values = (-1 if negate else 1) * col(key)
                p.trace(key, values if on_y else energy, energy if on_y else values)
            metrics.update(
                reference_eV=job["reference_eV"],
                sign=-1 if negate else 1,
                integrated_input=mode == "icohp",
            )
    return [p.finish()], metrics
