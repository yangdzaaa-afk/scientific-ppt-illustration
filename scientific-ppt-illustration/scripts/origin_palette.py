# SPDX-License-Identifier: MIT
"""Plan series colors within a paper and flag pairs needing a second visual cue."""

import colorsys
import hashlib
import re
from itertools import combinations

import numpy as np

# Machado, Oliveira & Fernandes (2009), supplementary linear RGB matrices
# at severity 1.0. https://doi.org/10.1109/TVCG.2009.113
_Y = [0.2126, 0.7152, 0.0722]
_MODES = {
    "normal": np.eye(3),
    "gray": np.tile(_Y, (3, 1)),
    "protan": [
        [0.152286, 1.052583, -0.204868],
        [0.114503, 0.786281, 0.099216],
        [-0.003882, -0.048116, 1.051998],
    ],
    "deutan": [
        [0.367322, 0.860646, -0.227968],
        [0.280085, 0.672501, 0.047413],
        [-0.011820, 0.042940, 0.968881],
    ],
    "tritan": [
        [1.255528, -0.076749, -0.178779],
        [-0.078411, 0.930809, 0.147602],
        [0.004733, 0.691367, 0.303900],
    ],
}
# Screening thresholds, not a certification of accessibility.
_MIN = np.array([18, 8, 12, 12, 12])


def linear(rgb):
    a = np.asarray(rgb, dtype=float) / 255
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def lab(a):
    xyz = (
        a
        @ np.array(
            [
                [0.4124564, 0.3575761, 0.1804375],
                [0.2126729, 0.7151522, 0.072175],
                [0.0193339, 0.119192, 0.9503041],
            ]
        ).T
    )
    xyz /= [0.95047, 1, 1.08883]
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack(
        [
            116 * f[..., 1] - 16,
            500 * (f[..., 0] - f[..., 1]),
            200 * (f[..., 1] - f[..., 2]),
        ],
        axis=-1,
    )


def features(colors):
    a = linear([list(bytes.fromhex(color[1:])) for color in colors])
    return lab(
        np.stack([np.clip(a @ np.transpose(m), 0, 1) for m in _MODES.values()], axis=1)
    ), a @ _Y


def preview_modes(path):
    """Separate display proofs only. Do not alter the source rendering."""
    from PIL import Image

    with Image.open(path) as img:
        rgb = np.asarray(img.convert("RGB"))
    for mode, matrix in _MODES.items():
        if mode == "normal":
            continue
        out = np.empty_like(rgb)
        for j in range(0, len(rgb), 128):
            a = np.clip(linear(rgb[j : j + 128]) @ np.transpose(matrix), 0, 1)
            s = np.where(a <= 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)
            out[j : j + 128] = np.rint(255 * s).astype(np.uint8)
        from delivery_check import generated_png

        target = path.with_name(f"{path.stem}-{mode}.png")
        Image.fromarray(out).save(target)
        generated_png(target)


def contrast(y, background):
    return (np.maximum(y, background) + 0.05) / (np.minimum(y, background) + 0.05)


def plan_palette(options, figures, registry):
    groups = [[p for p in s["panels"] if p.get("series")] for s in figures]
    names = {n for g in groups for p in g for n in p["series"]}
    mode = options.get("mode", "auto")
    if mode not in ("auto", "check") or not names:
        raise ValueError("palette requires auto or check mode and named series")
    if options.keys() - {
        "mode",
        "background",
        "primary",
        "controls",
        "seed",
        "previews",
    }:
        raise ValueError("Unknown palette option")
    background = options.get("background", "#FFFFFF")
    if not isinstance(background, str) or not re.fullmatch(
        "#[0-9a-fA-F]{6}", background
    ):
        raise ValueError("Invalid palette background")
    if type(options.get("previews", False)) is not bool:
        raise ValueError("previews must be boolean")
    for field in ("primary", "controls"):
        data = options.get(field, [])
        if not isinstance(data, list) or not all(
            isinstance(n, str) and n in names for n in data
        ):
            raise ValueError(f"Specify known series for {field}")
    primary, controls = (set(options.get(k, [])) for k in ("primary", "controls"))
    if primary & controls:
        raise ValueError("A control cannot also be primary")
    if mode == "check" and names - registry.keys():
        raise ValueError("Palette check requires known colors for all series")
    # Weight co-occurrence above adjacency and adjacency above shared figure.
    edges = {name: {} for name in names}

    def link(series, weight):
        for a, b in combinations(dict.fromkeys(series), 2):
            edges[a][b] = edges[b][a] = max(weight, edges[a].get(b, 0))

    for group in groups:
        link([n for p in group for n in p["series"]], 1)
        for i, p in enumerate(group):
            if i:
                link([*group[i - 1]["series"], *p["series"]], 2)
            link(p["series"], 4)
    seed = str(options.get("seed", "\n".join(sorted(names))))
    start = int.from_bytes(hashlib.sha256(seed.encode()).digest()[:2], "big") / 65536
    candidates = []
    for saturation in (0.68, 0.46, 0.18):
        for lightness in (0.16, 0.24, 0.36, 0.46, 0.58, 0.72, 0.82, 0.92):
            for j in range(20):
                rgb = colorsys.hls_to_rgb((start + j / 20) % 1, lightness, saturation)
                candidates.append(
                    ("#" + "".join(f"{round(v * 255):02X}" for v in rgb), saturation)
                )
    colors = [c for c, _ in candidates] + list(registry.values()) + [background]
    pos = {c: i for i, c in enumerate(colors)}
    values, luminance = features(colors)
    ratios = contrast(luminance, luminance[-1])
    order = sorted(
        names - registry.keys(),
        key=lambda n: (n not in primary, -sum(edges[n].values()), n),
    )
    for name in order:
        pool = [
            i
            for i, (c, sat) in enumerate(candidates)
            if ratios[i] >= 3 and (sat == 0.18 if name in controls else sat >= 0.46)
        ]
        labs = values[pool]
        score = np.full(len(pool), 2.0)
        used = set(registry.values())
        for other in sorted(names & registry.keys()):
            pair = np.linalg.norm(labs - values[pos[registry[other]]], axis=2) / _MIN
            # Permit reuse of luminance across unrelated figures, never of identity.
            wt = edges[name].get(other, 0)
            if wt:
                rank = pair.min(axis=1) * 0.7 + np.minimum(pair[:, 0], 3) * 0.3
                score = np.minimum(score, rank * (4 / wt) ** 0.45)
            else:
                score = np.minimum(score, pair[:, 0] * 2)
        target = 8 if name in primary else 4.5
        for slot, i in enumerate(pool):
            c, sat = candidates[i]
            if c in used:
                score[slot] = -np.inf
            else:
                score[slot] -= 0.045 * abs(ratios[i] - target) + 0.25 * abs(
                    sat - (0.68 if name in primary else 0.46)
                )
        if not np.isfinite(score).any():
            raise ValueError("Palette exhausted. Supply additional explicit colors")
        registry[name] = candidates[pool[int(np.argmax(score))]][0]
    for group in groups:
        for i, p in enumerate(group):
            issues = []
            current = list(dict.fromkeys(p["series"]))
            previous = list(dict.fromkeys(group[i - 1]["series"])) if i else []
            for j, a in enumerate(current):
                ia = pos[registry[a]]
                if ratios[ia] < 3:
                    issues.append(
                        {
                            "series": a,
                            "background_contrast": round(float(ratios[ia]), 2),
                        }
                    )
                for b in current[:j] + [n for n in previous if n not in current]:
                    distances = np.linalg.norm(
                        values[ia] - values[pos[registry[b]]], axis=1
                    )
                    risks = [
                        k
                        for k, flag in zip(_MODES, distances < _MIN, strict=True)
                        if flag
                    ]
                    if risks:
                        issues.append(
                            {
                                "pair": [a, b],
                                "scope": "panel" if b in current else "neighbor",
                                "risk": risks,
                            }
                        )
            p["palette_check"] = {
                "issues": issues,
                "action": "review markers or dashes" if issues else "clear",
            }
