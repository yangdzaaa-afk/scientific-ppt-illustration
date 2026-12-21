# SPDX-License-Identifier: MIT
"""Small, deterministic publication-style registry for mixed scientific figures.

The values are starting presets for physical layout. They are not journal
submission rules. User request, project and measured source values still take
precedence over a preset.
"""

from copy import deepcopy
import json
from math import isfinite
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STYLE_FILE = ROOT / "assets" / "publication-styles.json"


def _number(value, key):
    if type(value) not in (int, float) or not isfinite(value) or value <= 0:
        raise ValueError(f"Invalid publication style {key}")
    return float(value)


def _read():
    try:
        data = json.loads(STYLE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("Cannot read publication style registry") from error
    if data.get("schema") != "scientific-ppt-publication-styles-v1":
        raise ValueError("Unsupported publication style registry")
    styles = data.get("styles")
    if not isinstance(styles, dict) or not styles:
        raise ValueError("Publication style registry is empty")
    return styles


def names():
    """Return stable style names without loading the whole registry in callers."""
    return tuple(sorted(_read()))


def load(name, column="double"):
    """Return a validated style configuration for ``single`` or ``double`` width."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("publication_style must be a nonempty name")
    if column not in ("single", "double"):
        raise ValueError("publication_column must be single or double")
    styles = _read()
    if name not in styles:
        raise ValueError(f"Unknown publication style {name!r}. Choose from {names()}")
    style = deepcopy(styles[name])
    width = style.pop("page_width_mm", {}).get(column)
    if width is None:
        raise ValueError(f"Publication style {name!r} has no {column} width")
    style["request"] = {"width": _number(width, "page_width_mm")}
    for section in ("origin", "figure"):
        if not isinstance(style.get(section), dict):
            raise ValueError(f"Publication style {name!r} has invalid {section}")
        for key, value in style[section].items():
            if key == "font":
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"Invalid publication style {section}.{key}")
            else:
                _number(value, f"{section}.{key}")
    return style


def apply(config):
    """Merge a named publication style into a build request in place.

    ``publication_style`` is the preferred field. A string-valued ``journal``
    remains accepted as a compact alias. Explicit request fields are retained.
    """
    name = config.get("publication_style")
    journal = config.get("journal")
    if name is None and isinstance(journal, str):
        name = journal
    if name is None:
        return config
    column = config.get("publication_column", "double")
    preset = load(name, column)
    config["publication_style"] = name
    config["publication_column"] = column

    existing_layout = config.get("layout_defaults", {})
    if not isinstance(existing_layout, dict):
        raise ValueError("layout_defaults must be an object")
    config["layout_defaults"] = preset["figure"] | existing_layout

    existing_journal = {} if isinstance(journal, str) else journal or {}
    if not isinstance(existing_journal, dict):
        raise ValueError("journal must be an object or publication style name")
    config["journal"] = preset["origin"] | existing_journal

    request = config.get("request", {})
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    explicit_request = dict(request)
    merged_request = preset["request"] | explicit_request
    if "page" in explicit_request and "width" not in explicit_request:
        merged_request.pop("width", None)
    config["request"] = merged_request
    config.setdefault("publication_style_source", "built-in")
    return config
