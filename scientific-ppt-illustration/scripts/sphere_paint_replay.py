# SPDX-License-Identifier: MIT
"""Secondary runtime: recolour a bounded, actually captured v1 SpherePlan using frozen geometry and six scalar light coefficients. No geometry generator import."""

from copy import deepcopy
from hashlib import sha256
import json, re, math

MODEL = "coordinated-sphere-normal-domain-v3"


def raw(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def digest(value):
    return sha256(raw(value)).hexdigest()


def pigment(v):
    if not isinstance(v, str) or not re.fullmatch("[0-9A-Fa-f]{6}", v):
        raise ValueError("six digit RGB required")
    return v.upper()


def channels(v):
    return tuple(bytes.fromhex(pigment(v)))


def mix(a, b, t):
    return "".join("%02X" % round(x * (1 - t) + y * t) for x, y in zip(channels(a), channels(b)))


def radial_dials(original):
    # Only the issuer performs sqrt, using the same values/evaluation order as prepare_sphere.
    z = original["source"]["light_screen"][2]
    vals = []
    for rho in (0, 0.25, 0.5, 0.75, 0.9, 1):
        nz = math.sqrt(max(0, 1 - rho * rho))
        brightness = 0.25 + 0.60 * max(0, z) * nz
        if z < 0:
            brightness *= 1 + z * nz * 0.7
        vals.append(brightness.hex())
    return vals


def interp(knots, u):
    if u <= knots[0][0]:
        return channels(knots[0][1])
    for (a, ca), (b, cb) in zip(knots, knots[1:]):
        if u <= b:
            f = (u - a) / (b - a)
            return tuple(x + f * (y - x) for x, y in zip(channels(ca), channels(cb)))
    return channels(knots[-1][1])


def hex3(vals):
    return "".join("%02X" % round(c) for c in vals)


def replay(original, dials, base):
    if original.get("schema_version") != 1 or original.get("model") != MODEL:
        raise ValueError("Unknown original sphere plan schema")
    base = pigment(base)
    r = deepcopy(original)
    layers = {l["role"]: l for l in r["layers"]}
    if len(layers) != len(r["layers"]) or not {"base", "diffuse"} <= layers.keys() <= {
        "base",
        "diffuse",
        "rim",
        "specular",
    }:
        raise ValueError("unknown native sphere layers")
    s = r["source"]
    mat = r["material"]
    mat["base_rgb"] = base
    dark = mix(base, "101923", 0.42)
    rad = mix(base, "FFFFFF", 0.38)
    lit = mix(base, "FFFFFF", 0.35)

    def station(role, cols):
        stops = layers[role]["fill"]["stops"]
        if len(stops) != len(cols):
            raise ValueError("unsupported sphere paint stations")
        for t, c in zip(stops, cols):
            t[1] = c

    if len(dials) != 6 or any(
        not isinstance(d, str) or len(d) > 32 or not 0 <= float.fromhex(d) <= 1 for d in dials
    ):
        raise ValueError("unsupported radial coefficients")
    station("base", [mix(dark, rad, float.fromhex(d)) for d in dials])
    sm = s["diffuse_samples"]
    field = s["diffuse_field"]
    if field is None:
        if sm:
            raise ValueError("unexpected axial diffuse samples")
        station("diffuse", [base, base])
    else:
        knots = field["ramp"]["knots"]
        if len(sm) != 17 or len(sm) != len(knots):
            raise ValueError("unsupported diffuse markers")
        for v, k in zip(sm, knots):
            if v["u"] != k[0]:
                raise ValueError("diffuse knot coordinate mismatch")
            c = mix(dark, lit, 0.18 + 0.72 * v["lambert"])
            v["rgb"] = c
            k[1] = c
        lo, hi = field["parameter_range"]
        a = interp(knots, lo)
        b = interp(knots, hi)
        rows = [[0, hex3(a)]]
        for u, col in knots:
            if lo < u < hi:
                pos = round((u - lo) / (hi - lo) * 100000)
                if pos == rows[-1][0]:
                    if col != rows[-1][1]:
                        raise ValueError("new colour would collapse distinct source stations")
                else:
                    rows.append([pos, col])
        if rows[-1][0] == 100000:
            if rows[-1][1] != hex3(b):
                raise ValueError("new colour would conflict at final source station")
        else:
            rows.append([100000, hex3(b)])
        if [x[0] for x in rows] != [x[0] for x in field["stops"]]:
            raise ValueError("fixed paint grid mismatch")
        field["stops"] = rows
        field["max_endpoint_color_quantization_error"] = max(
            abs(v - q) for vs, col in ((a, rows[0][1]), (b, rows[-1][1])) for v, q in zip(vs, channels(col))
        )
        station("diffuse", [x[1] for x in rows])
    if "specular" in layers:
        station(
            "specular",
            [mix("FFFFFF", base, 0.35 if mat["material"] == "metal" else 0.04)]
            * len(layers["specular"]["fill"]["stops"]),
        )
    if "rim" in layers:
        station("rim", [dark] * len(layers["rim"]["fill"]["stops"]))
    return r
