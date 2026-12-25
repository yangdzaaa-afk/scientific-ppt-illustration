# SPDX-License-Identifier: MIT
"""Canonical scientific entity identities and explicit aliases.

Aliases are identity conveniences. They do not infer roles, oxidation states,
polarity or scientific conclusions.
"""
from __future__ import annotations
import re
import unicodedata

_DEFAULT = {
    "Cu": ("cu", "copper", "铜", "cu site", "cu atom"),
    "Ag": ("ag", "silver", "银", "ag site", "ag atom"),
    "Cu&Ag": ("铜银", "copper & silver"),
    "TiO₂/Ti": ("tio2/ti", "tio₂/ti", "二氧化钛/钛"),
    "TiO₂": ("tio2", "tio₂", "titanium dioxide", "二氧化钛"),
    "CO₂": ("co2", "co₂", "carbon dioxide", "二氧化碳"),
    "NO₃⁻": ("no3-", "no₃⁻", "nitrate", "硝酸根"),
    "H₂": ("h2", "h₂", "hydrogen", "氢气"),
}


def normalize_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Scientific entity identity must be nonempty text")
    value = unicodedata.normalize("NFKC", value).strip().casefold()
    value = value.replace("−", "-").replace("–", "-").replace("—", "-")
    value = re.sub(r"\s+", " ", value)
    # Chemical formulas are commonly entered with spaces around a support
    # slash. Keeping one canonical spelling avoids duplicate identities.
    value = re.sub(r"\s*/\s*", "/", value)
    return value


def normalize_formula(value):
    """Normalize common formula typography without changing its chemistry."""
    value = normalize_text(value)
    if re.fullmatch(r"[a-z][a-z0-9+\-]*(?:/[a-z][a-z0-9+\-]*)?", value):
        return value.replace(" ", "")
    return value


def _key(value):
    """Retain formula case when folding it would merge e.g. CO with Co."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Scientific entity identity must be nonempty text")
    trimmed = unicodedata.normalize("NFKC", value).strip().translate(str.maketrans("−–—", "---"))
    trimmed = re.sub(r"\s*/\s*", "/", trimmed)
    if re.fullmatch(r"[A-Z][A-Za-z0-9&@/+.-]*", trimmed):
        from structure_data import _ELEMENTS

        atoms = re.findall(r"[A-Z][a-z]?", trimmed)
        if all(a in _ELEMENTS for a in atoms) and (len(atoms) > 1 or
                (len(trimmed) == 2 and all(c in _ELEMENTS for c in trimmed.upper()))):
            return trimmed
    return normalize_text(value)


def build_registry(records=None, *, base=None):
    source = dict(_DEFAULT if base is None else base)
    if records is not None:
        base_ids = {_key(k): k for k in source}
        if not isinstance(records, dict):
            raise ValueError("Entity registry must be a mapping")
        for identity, values in records.items():
            identity = base_ids.get(_key(identity), identity)
            if not isinstance(values, (list, tuple)):
                raise ValueError(f"Invalid aliases for {identity}")
            if identity in source:
                source[identity] = tuple(source[identity]) + tuple(values)
            else:
                source[identity] = values
    if not isinstance(source, dict):
        raise ValueError("Entity registry must be a mapping")
    aliases = {}
    canonical = {}
    for identity, values in source.items():
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError("Entity registry IDs must be nonempty text")
        identity = identity.strip()
        if not isinstance(values, (list, tuple)) or any(not isinstance(v, str) or not v.strip() for v in values):
            raise ValueError(f"Invalid aliases for {identity}")
        keys = {_key(identity), *(_key(v) for v in values)}
        for key in keys:
            previous = aliases.get(key)
            if previous is not None and previous != identity:
                raise ValueError(f"Alias collision between {previous} and {identity}")
            aliases[key] = identity
        canonical[identity] = tuple(values)
    return {"canonical": canonical, "aliases": aliases}


REGISTRY = build_registry()


def canonicalize(value, registry=None):
    registry = registry or REGISTRY
    key = _key(value)
    return registry["aliases"].get(key, value.strip())


def aliases_for(value, registry=None):
    registry = registry or REGISTRY
    identity = canonicalize(value, registry)
    return [identity, *registry["canonical"].get(identity, ())]


def resolve_mapping(mapping, registry=None):
    if not isinstance(mapping, dict):
        raise ValueError("Entity mapping must be an object")
    result = {}
    for key, value in mapping.items():
        identity = canonicalize(key, registry)
        if identity in result and result[identity] != value:
            raise ValueError(f"Conflicting values for entity aliases of {identity}")
        result[identity] = value
    return result


def extend_registry(records, base=None):
    """Return a temporary registry and reject aliases that collide."""
    return build_registry(records, base=base or _DEFAULT)


def find_entities(text, registry=None):
    """Find registered aliases in text with formula-aware boundary handling."""
    if not isinstance(text, str):
        raise ValueError("Entity text must be text")
    registry = registry or REGISTRY
    source = normalize_text(text)
    original = unicodedata.normalize("NFKC", text).translate(str.maketrans("−–—", "---"))
    original = re.sub(r"\s*/\s*", "/", original)
    found = {}
    for alias, identity in sorted(registry["aliases"].items(), key=lambda item: len(item[0]), reverse=True):
        if not alias:
            continue
        if alias.isascii():
            pattern = r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])"
            if not any(_key(m.group()) == alias for m in re.finditer(pattern, original, re.I)):
                continue
        elif alias not in source:
            continue
        found.setdefault(identity, []).append(alias)
    return found
