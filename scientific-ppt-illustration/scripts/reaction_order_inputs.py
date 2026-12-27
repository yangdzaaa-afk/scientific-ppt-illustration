# SPDX-License-Identifier: MIT
"""Evidence for the two raw columns in the existing ln–ln apparent-order fit."""
import re
from unicodedata import normalize


# An explicit function call, or a logarithm applied to a named kinetic quantity.
# Do not infer a transform from positive values, dimension, or substrings like "catalog".
_LOG = re.compile(
    r"^\s*[+−-]?\s*(?:ln|lg|log(?:_?(?:\{(?:\d+|e)\}|\d+|e))?)"
    r"(?:\s*[\[(]|[\s_]+(?:initial[\s_]+rate|reaction[\s_]+rate|concentration|conc|rate|c|r|v0?|浓度|速率)(?![a-z0-9]))",
    re.I,
)


def source_job(job, path):
    if path.suffix.lower() == ".xlsx" and isinstance(job.get("columns"), dict):
        from eis_units import positional_headers
        headers = positional_headers(job, path, technique="reaction_order")
        if headers is None:
            raise ValueError("Declare header_row for positional reaction_order inputs; aliases do not establish raw concentration and rate")
        return {**job, "columns": headers}
    return job


def check_raw(job):
    fields = [job[k] for k in ("concentration", "rate")]
    if fields[0] == fields[1]:
        raise ValueError("Select separate raw concentration and rate columns; a self-fit is not a measured reaction order")
    mapping = job.get("columns")
    for role, field in zip(("concentration", "rate"), fields):
        header = mapping.get(field) if isinstance(mapping, dict) else field
        if not isinstance(header, str) or not header.strip():
            raise ValueError(f"Supply a named raw reaction_order {role} column")
        if _LOG.match(normalize("NFKC", header)):
            raise ValueError(f"reaction_order: selected {role} source {header!r} already denotes a logarithm; select the original positive readings, not another log transform")
