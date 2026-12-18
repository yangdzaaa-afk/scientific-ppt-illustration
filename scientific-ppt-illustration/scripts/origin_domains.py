# SPDX-License-Identifier: MIT
"""Domain contracts for supplied measurements. No automatic derived columns."""

FREQ = {"log10Values": "log [Frequency (Hz)]", "frequencyValues": "Frequency (Hz)"}
PROFILES = {
    "tafel": ("tafel", "log|j| (mA cm⁻²)", "Overpotential (mV)"),
    "bodemagnitude": (
        "eis_bode_magnitude",
        FREQ,
        {"ohm": "|Z| (Ω)", "areaNormalized": "|Z| (Ω·cm²)"},
    ),
    "bodephase": ("eis_bode_phase", FREQ, {"degrees": "−Phase angle (°)"}),
    "xanes": ("xanes", "Photon energy (eV)", "Intensity (a.u.)"),
    "exafsr": (
        "exafs_r_space",
        "R (Å)",
        {"k2": "FT k²χ(R) (a.u.)", "k3": "FT k³χ(R) (a.u.)"},
    ),
    "exafsk": ("exafs_k_space", "k", {"k2": "k²χ(k)", "k3": "k³χ(k)"}),
    "raman": ("raman", "Raman shift (cm⁻¹)", "Intensity (a.u.)"),
    "ftir": (
        "ftir",
        "Wavenumber (cm⁻¹)",
        {"intensity": "Intensity (a.u.)", "absorbance": "Absorbance"},
    ),
}


def profile(kind, item):
    if kind not in PROFILES:
        raise ValueError("Unknown XY technique")
    if kind == "xanes" and not item.get("template"):
        item.setdefault("max_ticks", 6)
    if kind.startswith("bode"):
        unit = item.get("x_unit")
        if unit not in FREQ:
            raise ValueError("Declare frequencyValues (Hz) or log10Values")
        if unit == "log10Values" and item.get("x_scale", "linear") != "linear":
            raise ValueError("Do not log already transformed frequency")
        item.setdefault("x_scale", "log10" if unit == "frequencyValues" else "linear")
        if (
            kind == "bodephase"
            and "axes" not in item
            and item.get("phase") != "negative_phase"
        ):
            raise ValueError("Supply negative_phase or explicit signed axes")
    if kind == "tafel":
        if (
            item.get("x_unit") != "log10CurrentDensity"
            or item.get("x_scale", "linear") != "linear"
        ):
            raise ValueError("Tafel expects log10CurrentDensity and linear display")
        item.setdefault("kind", "scatter")
    return PROFILES[kind]
