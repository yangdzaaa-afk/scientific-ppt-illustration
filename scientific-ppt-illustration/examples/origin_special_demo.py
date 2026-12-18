# SPDX-License-Identifier: MIT
"""Generate explicit synthetic jobs and raw CSVs, no Origin or real measurements."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.special import voigt_profile


def example(folder):
    folder.mkdir(parents=True, exist_ok=False)
    jobs = []

    def table(name, headers, *cols):
        np.savetxt(
            folder / (name + ".csv"),
            np.column_stack(cols),
            delimiter=",",
            header=headers,
            comments="",
        )
        return name + ".csv"

    x = np.linspace(10, 70, 601)
    y = sum(
        a * np.exp(-(((x - t) / s) ** 2))
        for a, t, s in [(1, 27, 0.55), (0.48, 36, 0.8), (0.38, 58, 0.6)]
    )
    jobs.append(
        dict(
            id="Stack",
            mode="xrd_waterfall",
            source=table(
                "diffraction",
                "angle,A,B,C",
                x,
                y,
                np.roll(y, 12) * 0.7,
                np.roll(y, -9) * 0.84,
            ),
            x="angle",
            series=["A", "B", "C"],
            offset=1.15,
        )
    )
    p = np.linspace(0.04, 0.27, 24)
    v = p / ((1 - p) * (0.005 + 0.495 * p))
    jobs.append(
        dict(
            id="Adsorption",
            mode="bet",
            source=table("adsorption_raw", "p,v", p, v),
            relative_pressure="p",
            uptake_mmol_g="v",
            range=[0.04, 0.27],
            cross_section_nm2=0.162,
        )
    )
    f = np.logspace(5, -1, 71)
    z = 4 + 1 / (1 / 57 + 2e-5 * (2j * np.pi * f) ** 0.86) + 0.08 * np.sin(np.log(f))
    jobs.append(
        dict(
            id="Impedance",
            mode="eis_fit",
            source=table("impedance_raw", "f,Re,Im", f, z.real, z.imag),
            frequency="f",
            real="Re",
            imag="Im",
            imaginary="Im",
            circuit="Rs+(Rct||CPE)",
            initial=dict(Rs=5, Rct=60, Q=1e-5, alpha=0.9),
        )
    )
    k = np.linspace(1, 15, 281)
    chi = (
        np.sin(4 * k) * np.exp(-(((k - 5) / 3) ** 2))
        + 0.65 * np.sin(7 * k) * np.exp(-(((k - 10) / 3.2) ** 2))
    ) / k**2
    jobs.append(
        dict(
            id="Wavelet",
            mode="wt_exafs",
            source=table("oscillation", "k,chi", k, chi),
            k="k",
            chi="chi",
            kweight=2,
            order=60,
            r_grid=[0.5, 5, 91],
        )
    )
    x = np.linspace(-7, 7, 351)
    y = (
        0.2
        + 0.003 * x * x
        + 3 * voigt_profile(x + 1, 0.48, 0.22)
        + 1.6 * np.exp(-0.5 * ((x - 1) / 0.6) ** 2)
        + 0.005 * np.sin(15 * x)
    )
    jobs.append(
        dict(
            id="Components",
            mode="peaks",
            source=table("signal", "x,y", x, y),
            axes=["Energy (eV)", "Signal (a.u.)"],
            residual_axis="Residual (a.u.)",
            x="x",
            y="y",
            baseline="polynomial",
            degree=2,
            windows=[[-7, -5], [5, 7]],
            peaks=[
                dict(
                    name="A",
                    model="voigt",
                    center=[-2, -1, 0],
                    area=[1, 3, 6],
                    fwhm=[0.5, 1, 2],
                    lorentz_fwhm=[0.1, 0.4, 1],
                ),
                dict(
                    name="B",
                    model="gaussian",
                    center=[0, 1, 2],
                    area=[1, 2, 4],
                    fwhm=[0.5, 1, 2],
                ),
            ],
        )
    )
    # Example-specific choices. The skill has no global paper palette.
    jobs[0]["colors"] = ["#1F5272", "#B34B2B", "#12796E"]
    jobs[1]["colors"] = ["#193B54", "#BC5425"]
    jobs[2].update(
        colors=["#326381", "#C24717"], residual_colors=["#125C78", "#C24717"]
    )
    jobs[4].update(
        colors=["#9FAEB4", "#1A3544", "#777777", "#C54E21", "#007A72"],
        residual_colors=["#195B7A", "#777777"],
    )
    (folder / "jobs.json").write_text(
        json.dumps(dict(jobs=jobs), indent=2), encoding="utf-8"
    )
    t = np.linspace(0, 30, 121)
    dual = dict(
        id="Dual",
        source=table(
            "time",
            "Time,Current,Temperature",
            t,
            18 + 15 * np.exp(-t / 9),
            80 + 5 * np.sin(t / 7),
        ),
        kind="dual_y",
        axes=["Time (min)", "Current (mA)"],
        right_title="Temperature (°C)",
        colors=["#0D6981", "#AD4818"],
    )
    (folder / "dual.json").write_text(
        json.dumps(dict(figures=[dict(panels=[dual])]), indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    example(Path(sys.argv[1]))
