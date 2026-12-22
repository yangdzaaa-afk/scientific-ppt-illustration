# SPDX-License-Identifier: MIT
"""Explicit reuse of unchanged local VESTA views and PowerPoint plate exports."""

import json
import re
from hashlib import sha256
from pathlib import Path

from PIL import Image


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def key(*parts):
    return sha256(
        json.dumps(
            parts, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def renderer(exe):
    """Include display defaults, excluding VESTA's recent-file list."""
    files = {}
    for path in (
        exe,
        *(
            exe.parent / f
            for f in ("style.ini", "elements.ini", "VESTA_def.ini", "VESTA.ini")
        ),
    ):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if path.name == "VESTA.ini":
            data = re.split(rb"(?m)^\s*\d+\s+\d+\s*// Recent files", data, maxsplit=1)[
                0
            ]
        files[path.name] = sha256(data).hexdigest()
    return key("vesta-xyz-1", files)


def sources(folder):
    if folder is None:
        return {}, {}
    folder = Path(folder).resolve(strict=True)
    pages = json.loads((folder / "layout.json").read_text(encoding="utf8"))
    views = {}
    plates = {}
    for page in pages:
        if page.get("plate_key"):
            plates[page["plate_key"]] = (folder, page)
        for panel in page["panels"]:
            if panel.get("view_key"):
                views[panel["view_key"]] = (folder, panel)
    return views, plates


def _read(folder, name, expected):
    path = folder / name
    if (
        not expected
        or path.is_symlink()
        or not path.is_file()
        or path.resolve().parent != folder
    ):
        return None
    data = path.read_bytes()
    return data if sha256(data).hexdigest() == expected else None


def reuse_view(folder, item, views):
    match = views.get(item["view_key"])
    if match is None:
        return False
    root, old = match
    stem = old.get("stem", "")
    if not re.fullmatch(r"vsi_[0-9]{3,}", stem):
        return False
    image = _read(root, stem + ".png", old.get("png_sha256"))
    model = _read(root, stem + ".vesta", old.get("vesta_sha256"))
    if not image or not model or not model.startswith(b"#VESTA_FORMAT"):
        return False
    size = old.get("viewport", [])
    crop = old.get("crop", [])
    if not (
        isinstance(size, list)
        and isinstance(crop, list)
        and len(size) == 2
        and len(crop) == 4
        and all(type(v) is int for v in size + crop)
    ):
        return False
    l, t, r, b = crop
    if not 0 <= l < r <= size[0] or not 0 <= t < b <= size[1]:
        return False
    from io import BytesIO

    with Image.open(BytesIO(image)) as im:
        if im.size != (r - l, b - t) or im.format != "PNG":
            return False
        im.verify()
    if old.get("view_proof") != key(
        item["view_key"], size, crop, old["png_sha256"], old["vesta_sha256"]
    ):
        return False
    (folder / (item["stem"] + ".png")).write_bytes(image)
    (folder / (item["stem"] + ".vesta")).write_bytes(model)
    item.update(
        viewport=tuple(size),
        crop=crop,
        png_sha256=old["png_sha256"],
        vesta_sha256=old["vesta_sha256"],
        view_proof=old["view_proof"],
    )
    return True


def record_view(folder, item):
    item["png_sha256"] = digest(folder / (item["stem"] + ".png"))
    item["vesta_sha256"] = digest(folder / (item["stem"] + ".vesta"))
    item["view_proof"] = key(
        item["view_key"],
        item["viewport"],
        item["crop"],
        item["png_sha256"],
        item["vesta_sha256"],
    )


def layout_key(page):
    return key(
        page["figure"],
        page["page_mm"],
        page["letter_pt"],
        page["label_pt"],
        [(p["label"], p["boxes_mm"]) for p in page["panels"]],
    )


def plate_key(page, renderer, faces, template, dimensions, width, slide):
    return key(
        "plate-3",
        renderer,
        faces,
        template,
        dimensions,
        width,
        sha256(slide).hexdigest(),
        [p["png_sha256"] for p in page["panels"]],
    )


def export_plates(
    deck, folder, pages, previous, template, width_px, *, renderer="powerpoint"
):
    """Derive keys from generated slides and ordered model images, not captions."""
    from zipfile import ZipFile

    from figure_panels import _windows_export
    from origin_package import P, R, relationships, xml

    base = digest(template) if template else None
    changed = []
    faces = None
    face_key = None
    if renderer == "direct":
        from vesta_plate import export, fonts

        faces = fonts()
        face_key = [sha256(f.buffer).hexdigest() for f in faces]
    with ZipFile(deck) as z:
        main = xml(z, "ppt/presentation.xml")
        bounds = main.find(P + "sldSz")
        dimensions = [bounds.get(k) for k in ("cx", "cy")]
        targets = relationships(z, "ppt/presentation.xml")
        slides = list(main.find(P + "sldIdLst"))
        for page in pages:
            number = page["slide"]
            part, _ = targets[slides[number - 1].get(R + "id")]
            identity = plate_key(
                page, renderer, face_key, base, dimensions, width_px, z.read(part)
            )
            page["plate_key"] = identity
            page["layout_key"] = layout_key(page)
            match = previous.get(identity)
            page["renderer"] = renderer
            page["width_px"] = width_px
            data = pdf = None
            if match:
                root, old = match
                if type(old.get("slide")) is int:
                    data = _read(
                        root, f"page-{old['slide']}.png", old.get("plate_sha256")
                    )
                    if renderer == "direct":
                        pdf = _read(
                            root, f"page-{old['slide']}.pdf", old.get("pdf_sha256")
                        )
                        if not pdf:
                            data = None
            page["plate_reused"] = bool(data)
            if data:
                (folder / f"page-{number}.png").write_bytes(data)
                if pdf:
                    (folder / f"page-{number}.pdf").write_bytes(pdf)
            else:
                changed.append(number)
    if renderer == "direct":
        for page in pages:
            if not page["plate_reused"]:
                export(page, folder, width_px, faces)
            page["pdf_sha256"] = digest(folder / f"page-{page['slide']}.pdf")
    elif changed:
        _windows_export(deck, folder, width_px, slides=changed)
    for page in pages:
        page["plate_sha256"] = digest(folder / f"page-{page['slide']}.png")
    return len(pages) - len(changed)
