# SPDX-License-Identifier: MIT
"""Synthetic data for real Origin / PowerPoint checks, not experimental results."""

import json
import sys
from pathlib import Path

import numpy as np
from openpyxl import Workbook


def example(folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=False)
    book = Workbook()
    for i, name in enumerate(("Sample A", "Sample B")):
        ws = book.active if not i else book.create_sheet()
        ws.title = name
        ws.append(["Synthetic input, no fit"])
        ws.append(
            [
                "Hz",
                "Magnitude",
                "Negative phase",
                "log10(|j|/(mA cm⁻²))",
                "Overpotential (mV)",
                "SD (mV)",
                "Shift",
                "Signal",
            ]
        )
        for j, v in enumerate(np.linspace(-1, 4, 21 - 4 * i)):
            z = 4 + 24 / (1 + 1j * 10 ** (v - 1 - i * 0.45))
            x = (v + 1) / 5
            values = [
                10**v,
                abs(z),
                -np.angle(z, deg=True),
                2 * x - 1,
                80 + 110 * x + 32 * i + 3 * np.sin(v),
                6 + 2 * x,
                200 + 800 * x,
                0.02
                + np.exp(-(((x - 0.35 - 0.07 * i) / 0.11) ** 2))
                + 0.55 * np.exp(-(((x - 0.78) / 0.07) ** 2)),
            ]
            ws.append([round(float(n), 7) for n in values])
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from office_output import save
    save(book, folder / "synthetic.xlsx")
    book.close()

    def panel(key, technique, x, y, err=False, **kw):
        samples = ["A", "B"]
        if key == "phase":
            samples.reverse()
        return dict(
            id=key,
            source="synthetic.xlsx",
            header_row=2,
            technique=technique,
            series=samples,
            curves=[
                dict(
                    sheet="Sample " + s,
                    x=x,
                    y=y,
                    name=s,
                    **({"yerr": "SD (mV)"} if err else {}),
                )
                for s in samples
            ],
            **kw,
        )

    panels = [
        panel(
            "magnitude",
            "Bode magnitude",
            "Hz",
            "Magnitude",
            x_unit="frequencyValues",
            y_unit="ohm",
            y_scale="log10",
        ),
        panel(
            "phase",
            "Bode phase",
            "Hz",
            "Negative phase",
            x_unit="frequencyValues",
            y_unit="degrees",
            phase="negative_phase",
        ),
        panel(
            "tafel",
            "Tafel",
            "log10(|j|/(mA cm⁻²))",
            "Overpotential (mV)",
            True,
            x_unit="log10CurrentDensity",
            max_ticks=6,
        ),
        panel("spectrum", "Raman", "Shift", "Signal", max_ticks=7),
    ]
    config = {
        "purpose": "presentation",
        "series_colors": {"A": "#236391", "B": "#CB572F"},
        "max_panels": 2,
        "figures": [{"panels": panels}],
    }
    (folder / "request.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    example(sys.argv[1])
