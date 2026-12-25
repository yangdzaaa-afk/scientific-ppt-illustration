# SPDX-License-Identifier: MIT
"""Opt-in capture on original verified native emission; never issue from a PPTX."""

from uuid import uuid4
from base64 import b64encode
from hashlib import sha256
import zlib
from sphere_paint_replay import digest, raw, radial_dials, replay
from sphere_portable import (
    N,
    NS,
    A,
    P,
    MAX_RAW,
    MAX_PACKED,
    MAX_SPHERES,
    MAX_OWNERS,
    attach,
    owner_pin,
    sid,
    meta,
    ident,
    objects,
    xml_hash,
    order,
    _repaint,
    inspect,
)


class Capture:
    def __init__(self):
        self.records = []
        self.size = 0

    def wrap(self, registry):
        from sphere_material import SpherePlan
        from cylinder_bonds import CylinderBondPlan

        clone = type(registry)()

        def wrapped(kind, emit):
            def actual(canvas, owner, payload, style):
                group = emit(canvas, owner, payload, style)
                if type(payload) is SpherePlan:
                    rows = [(None, group._element, payload, None)]
                elif type(payload) is CylinderBondPlan:
                    groups = {
                        meta(q._element).get("identity"): q._element
                        for q in group.shapes
                        if meta(q._element).get("kind") == "cylinder_bond_atom"
                    }
                    if set(groups) != {a.identity for a in payload.atoms}:
                        raise ValueError("Cannot identify each actual native atom")
                    rows = [
                        (a.identity, groups[a.identity], a.sphere, payload.structure.source_sha256)
                        for a in payload.atoms
                    ]
                else:
                    raise ValueError(
                        "Portable recolour only supports coordinated SpherePlan layers, not projected-gloss or Office native-metal presets"
                    )
                if len(self.records) + len(rows) > MAX_SPHERES:
                    raise ValueError("Portable sphere count exceeds bounded opt-in budget")
                for atom, node, plan, source in rows:
                    p = plan.record()
                    d = radial_dials(p)
                    h = digest(p)
                    if h != plan.sha256 or raw(replay(p, d, p["material"]["base_rgb"])) != raw(p):
                        raise ValueError("Full original paint plan cannot be issued faithfully")
                    _repaint(node, p, check=True)
                    self.size += len(raw(p))
                    if self.size > MAX_RAW:
                        raise ValueError("Portable full plan byte budget exceeded")
                    self.records.append(
                        (
                            owner,
                            kind,
                            {
                                "shape_id": sid(node),
                                "atom": atom,
                                "structure_sha256": source,
                                "plan_sha256": h,
                                "dials": d,
                                "plan": p,
                            },
                        )
                    )
                return group

            return actual

        for kind in registry.kinds:
            adapter = registry.get(kind)
            cb = (
                wrapped(kind, adapter.emit)
                if kind in ("sphere_material", "ball_stick", "cylinder_bonds")
                else adapter.emit
            )
            clone.register(kind, adapter.prepare, cb)
        return clone

    def seal(self, compiled):
        if not self.records:
            raise ValueError("No supported portable sphere; no alternative drawing is issued")
        pres = compiled.canvas.presentation._element
        slide = compiled.canvas.slide._element
        top = {sid(g): g for g in objects(slide) if g.tag == P + "grpSp"}
        core = {
            "schema": NS,
            "issue": uuid4().hex,
            "source_sha256": compiled.source_sha256,
            "size": dict(pres.find("p:sldSz", N).attrib),
            "order": order(slide),
            "owners": [],
        }
        groups = {}
        for key, kind, row in self.records:
            owner = compiled.objects[key]._element
            if (
                sid(owner) not in top
                or meta(owner).get("scene_id") != key
                or meta(owner).get("source_sha256") != compiled.source_sha256
            ):
                raise ValueError(
                    "Portable option currently requires a top-level authored sphere or molecule"
                )
            groups.setdefault((key, kind), []).append(row)
        if len(groups) > MAX_OWNERS:
            raise ValueError("Too many portable owners")
        for (key, kind), rows in groups.items():
            g = compiled.objects[key]._element
            o = {"id": sid(g), "kind": kind, "owner": key, "rows": rows, "native_sha256": xml_hash(g)}
            core["owners"].append(o)
            attach(ident(g), "owner", A, owner_pin(o, core), core["issue"])
        payload = raw(core)
        blob = zlib.compress(payload, 6)
        if len(payload) > MAX_RAW or len(blob) > MAX_PACKED:
            raise ValueError("Portable sphere receipt byte budget exceeded")
        mark = attach(pres, "receipt", P, sha256(payload).hexdigest(), core["issue"])
        mark.text = b64encode(blob).decode("ascii")
        return {
            "schema": NS,
            "issue": core["issue"],
            "source_sha256": core["source_sha256"],
            "spheres": len(self.records),
            "owners": len(groups),
            "original_plans_raw_bytes": len(payload),
            "compressed_bytes": len(blob),
            "embedded": True,
        }


def verify_saved(path):
    from edit_native import _patch_input

    members, pages = _patch_input(path.read_bytes(), [{"slide": 1}])
    return inspect(members["ppt/presentation.xml"], pages[0][2])
