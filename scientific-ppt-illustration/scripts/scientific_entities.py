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
    "Cu&Ag": ("铜银", "copper silver"),
    "TiO₂/Ti": ("tio2/ti", "tio₂/ti", "tio2 ti", "titanium dioxide", "二氧化钛", "二氧化钛/钛"),
    "CO₂": ("co2", "co₂", "carbon dioxide", "二氧化碳"),
    "NO₃⁻": ("no3-", "no₃⁻", "nitrate", "硝酸根"),
    "H₂": ("h2", "h₂", "hydrogen", "氢气"),
}


def normalize_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Scientific entity identity must be nonempty text")
    return unicodedata.normalize("NFKC", value).strip().casefold()


def build_registry(records=None):
    source = _DEFAULT if records is None else records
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
        keys = {normalize_text(identity), *(normalize_text(v) for v in values)}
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
    key = normalize_text(value)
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
