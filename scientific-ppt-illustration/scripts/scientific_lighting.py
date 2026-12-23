# SPDX-License-Identifier: MIT
"""Optional VTK lighting and layer finishes for one common scientific view."""
from __future__ import annotations

from math import hypot, isfinite

# Display parameters, not fitted optical constants. Keep authored element RGB separate.
FINISHES = {"metal": (.82, .26), "brushed": (.65, .43), "ceramic": (.03, .49),
            "carbon": (.08, .65), "polymer": (.02, .33), "liquid": (0., .15),
            "matte": (0., .8)}


def _value(x, key, upper=1):
    if type(x) not in (float, int) or not isfinite(x) or not 0 <= x <= upper:
        raise ValueError(f"{key} must be finite and in [0, {upper}]")
    return float(x)


def finish(value):
    if isinstance(value, str) and value in FINISHES:
        metal, rough = FINISHES[value]
    elif isinstance(value, dict) and value.keys() == {"metallic", "roughness"}:
        metal = _value(value["metallic"], "metallic")
        rough = _value(value["roughness"], "roughness")
    else:
        raise ValueError("Provide a known material or both metallic and roughness")
    return {"pbr": True, "metallic": metal, "roughness": rough}


def albedo(rgb):
    """Convert authored sRGB swatches to linear VTK material reflectance."""
    from semantic_palette import _linear_channel
    return tuple(_linear_channel(v) for v in bytes.fromhex(rgb.lstrip("#")))


def _environment(pv, strength):
    """Analytic linear-radiance studio panorama, kept in memory, with broad soft sources."""
    import numpy as np

    lon, lat = np.meshgrid(np.linspace(-np.pi, np.pi, 256), np.linspace(-np.pi/2, np.pi/2, 128))
    x, y, z = np.cos(lat)*np.cos(lon), np.sin(lat), np.cos(lat)*np.sin(lon)
    field = .09 + .27*np.maximum(0, y+.2)
    for axis, width, power in (((-.65, .65, .4), 23, 3.4), ((.8, .3, -.4), 35, 2.2),
                                ((-.1, .9, -.5), 8, .65)):
        dot = (x*axis[0]+y*axis[1]+z*axis[2])/hypot(*axis)
        field += power*np.exp(width*(dot-1))
    values = np.repeat(field[..., None], 3, axis=2)*strength
    grid = pv.ImageData(dimensions=(values.shape[1], values.shape[0], 1))
    grid.point_data["radiance"] = values.reshape(-1, 3).astype("float32")
    grid.set_active_scalars("radiance")
    texture = pv.Texture(grid)
    texture.interpolate = True
    texture.mipmap = True
    return texture


def illuminate(plotter, pv, options, translucent):
    """Install a shared light rig after camera framing. Report actual pass selection."""
    from rendered_structures import _vec
    if not isinstance(options, dict) or set(options) - {
            "key_from", "key", "fill", "rim", "environment", "ssao", "depth_peeling"}:
        raise ValueError("Unsupported scientific lighting options")
    direction = _vec(options.get("key_from", [-.6, .8, 1.0]), "key_from")
    if not hypot(*direction):
        raise ValueError("key_from must be nonzero")
    settings = {key: _value(options.get(key, default), key, 5) for key, default in
                (("key", 1.85), ("fill", .64), ("rim", 1.05), ("environment", 1.35))}
    for key in ("ssao", "depth_peeling"):
        if key in options and type(options[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    plotter.remove_all_lights()
    for key, vector in (("key", direction), ("fill", (.8, -.25, .8)), ("rim", (.2, .8, -.7))):
        light = pv.Light(position=vector, focal_point=(0, 0, 0), light_type="camera light",
                         intensity=settings[key], positional=False)
        plotter.add_light(light)
    if settings["environment"]:
        plotter.set_environment_texture(_environment(pv, settings["environment"]),
                                        is_srgb=False, resample=False, show_background=False)
    report = {**settings, "key_from": list(direction), "ssao": False, "depth_peeling": False,
              "translucent": translucent, "notes": []}
    # The VTK SSAO pass replaces the normal translucent pass on some drivers.
    if translucent and options.get("depth_peeling", True):
        plotter.render_window.SetAlphaBitPlanes(1)
        plotter.render_window.SetMultiSamples(0)
        active = plotter.enable_depth_peeling(number_of_peels=32, occlusion_ratio=0)
        report["depth_peeling"] = bool(active)
        if not active:
            report["notes"].append("Depth peeling unavailable on this GPU. Check transparency order.")
    if options.get("ssao", True):
        if translucent:
            report["notes"].append("SSAO omitted to preserve translucent surfaces.")
        else:
            radius = .095*plotter.camera.parallel_scale
            plotter.enable_ssao(radius=radius, bias=.012*radius, kernel_size=64, blur=True)
            report.update(ssao=True, ssao_radius=radius)
    return report
