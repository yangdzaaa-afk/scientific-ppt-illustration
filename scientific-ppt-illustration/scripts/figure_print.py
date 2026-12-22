# SPDX-License-Identifier: MIT
"""Export selected scientific PowerPoint figures at their physical print width."""

import json
import math
import posixpath
import sys
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from origin_package import A, P, R, digest, relationships, xml

FORMAT = "figure-print-1"
PRES = "ppt/presentation.xml"


def _selected(z, slides):
    presentation = xml(z, PRES)
    links = relationships(z, PRES)
    rows = [
        (int(node.get("id")), links[node.get(R + "id")][0])
        for node in presentation.find(P + "sldIdLst")
    ]
    if (
        not rows
        or len(set(rows)) != len(rows)
        or len({item[0] for item in rows}) != len(rows)
    ):
        raise ValueError("Expected a presentation with distinct slide IDs")
    if slides is None:
        slides = [
            n
            for n, (_, part) in enumerate(rows, 1)
            if xml(z, part).get("show", "1").lower() not in ("0", "false", "off")
        ]
    else:
        slides = list(slides)
    if (
        not slides
        or any(type(i) is not int or not 1 <= i <= len(rows) for i in slides)
        or len(set(slides)) != len(slides)
    ):
        raise ValueError("Select distinct existing one-based slides")
    size = presentation.find(P + "sldSz")
    w, h = (int(size.get(k)) / 36000 for k in ("cx", "cy"))
    if min(w, h) <= 0:
        raise ValueError("Invalid slide dimensions")
    return [(n, *rows[n - 1]) for n in slides], len(rows), w, h


def _dependencies(z):
    """Hash each part once, even across many pages sharing a master and theme."""
    names = set(z.namelist())
    if len(names) != len(z.namelist()):
        raise ValueError("Duplicate PPTX package parts")
    cached = {}

    def read(part):
        if part in cached:
            return cached[part]
        h = sha256(z.read(part))
        parent, name = posixpath.split(part)
        rels = posixpath.join(parent, "_rels", name + ".rels")
        deps = set()
        reusable = True
        if rels in names:
            h.update(z.read(rels))
            for link in xml(z, rels):
                if link.get("TargetMode") == "External":
                    reusable = False
                    continue
                role = link.get("Type", "").split("/")[-1]
                if part == PRES and role == "slide":
                    continue
                dest = posixpath.normpath(
                    posixpath.join(parent, link.get("Target", ""))
                ).lstrip("/")
                if dest not in names:
                    reusable = False
                    continue
                deps.add(dest)
        cached[part] = (h.hexdigest(), deps, reusable)
        return cached[part]

    def fingerprint(number, slide, width, author, restore):
        todo = {PRES, "[Content_Types].xml", slide}
        values = {}
        while todo:
            path = todo.pop()
            if path in values:
                continue
            values[path], deps, ok = read(path)
            if not ok:
                return None
            todo.update(deps - values.keys())
        if any(
            f.get("type", "").lower().startswith("datetime")
            for f in xml(z, slide).iter(A + "fld")
        ):
            return None
        return digest(
            json.dumps(
                [FORMAT, number, width, author, restore, values],
                sort_keys=True,
                allow_nan=False,
            ).encode("utf8")
        )

    return fingerprint


def _previous(folder):
    if folder is None:
        return {}
    path = folder / "print.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError("Supply a prior print directory")
    report = json.loads(path.read_text("utf8"))
    if report.get("format") != FORMAT:
        raise ValueError("Unknown print format")
    return {item["slide"]: item for item in report["pages"]}


def _reuse(folder, old, number, key):
    if not folder or not key or old.get("page_key") != key:
        return None
    path = folder / f"page-{number}.pdf"
    if not path.is_file() or path.is_symlink() or path.resolve().parent != folder:
        return None
    expected = old.get("files", {}).get("pdf", {}).get("sha256")
    if not expected:
        return None
    data = path.read_bytes()
    return data if digest(data) == expected else None


def _print_pages(app, source, folder, pages, total):
    deck = app.Presentations.Open(str(source), True, False, False)
    try:
        if deck.Slides.Count != total:
            raise ValueError("PowerPoint changed the slide count")
        for number, slide_id, _ in pages:
            if deck.Slides(number).SlideID != slide_id:
                raise ValueError("PowerPoint changed the requested slide identity")
            deck.PrintOptions.Ranges.ClearAll()
            selected = deck.PrintOptions.Ranges.Add(number, number)
            try:
                # PDF / print intent / slides / include explicit hidden page /
                # ppPrintSlideRange. Never print notes or other slides.
                deck.ExportAsFixedFormat(
                    str(folder / f"{number}.pdf"),
                    2,
                    2,
                    0,
                    1,
                    1,
                    -1,
                    selected,
                    4,
                    "",
                    False,
                    True,
                    False,
                    True,
                    False,
                )
            finally:
                del selected
    finally:
        deck.Close()
        del deck


def print_figures(
    source,
    destination,
    *,
    slides=None,
    width_mm=None,
    formats=("pdf",),
    dpi=600,
    reuse=None,
    restore=True,
    _session_stack=None,
):
    from figure_pdf import deliver, publication_page, restore_pictures
    from office_output import CREATOR, core_properties, username
    from origin_figures import dump

    source = Path(source).resolve(strict=True)
    dest = Path(destination).absolute()
    if not source.is_file() or source.suffix.lower() != ".pptx":
        raise ValueError("Supply a PowerPoint .pptx")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    if type(dpi) is not int or dpi not in (300, 600) or type(restore) is not bool:
        raise ValueError("Choose 300 or 600 dpi and a boolean restore flag")
    formats = [f.strip().lower().replace("tiff", "tif") for f in formats]
    if (
        not formats
        or len(set(formats)) != len(formats)
        or set(formats) - {"pdf", "png", "tif"}
    ):
        raise ValueError("Choose distinct pdf, png and/or tif formats")
    if width_mm is not None and (
        type(width_mm) not in (float, int)
        or not math.isfinite(width_mm)
        or not 1 <= width_mm <= 500
    ):
        raise ValueError("Choose a width in 1..500 mm")
    prior = Path(reuse).resolve(strict=True) if reuse is not None else None
    previous = _previous(prior)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".print-", dir=dest.parent) as tmp:
        root = Path(tmp)
        stage = root / "output"
        stage.mkdir()
        work = root / "slides.pptx"
        # Open only an exact disposable copy and publish atomically after read-back.
        raw = source.read_bytes()
        pin = digest(raw)
        work.write_bytes(raw)
        del raw
        with ZipFile(work) as z:
            selected, total, w, h = _selected(z, slides)
            width = float(width_mm) if width_mm is not None else w
            if (
                set(formats) - {"pdf"}
                and (width * dpi / 25.4) ** 2 * h / w > 70_000_000
            ):
                raise ValueError("Excessive raster dimensions")
            author = (core_properties(z).findtext(CREATOR) or "").strip() or username()
            key_for = _dependencies(z)
            todo = []
            keys = {}
            for n, sid, part in selected:
                # The host always renders at the slide's own dimensions. The
                # final uniform scale can change without another Office launch.
                keys[n] = key_for(n, part, w, author, restore)
                hit = _reuse(prior, previous.get(n, {}), n, keys[n])
                if hit is None:
                    todo.append((n, sid, part))
                else:
                    (root / f"{n}.pdf").write_bytes(hit)
        version = None
        if todo:
            from office_session import powerpoint_session

            if sys.platform != "win32":
                raise RuntimeError("New print pages require Windows desktop PowerPoint")
            with ExitStack() as host:
                sessions = host if _session_stack is None else _session_stack
                app = sessions.enter_context(powerpoint_session())
                version = str(app.Version)
                _print_pages(app, work, root, todo, total)
        changed = {n for n, _, _ in todo}
        results = []
        if digest(work.read_bytes()) != pin:
            raise ValueError("PowerPoint modified its read-only task copy")
        with ZipFile(work) as z:
            for n, sid, part in selected:
                pdf = (root / f"{n}.pdf").read_bytes()
                rescaled = False
                if n in changed:
                    pictures = []
                    if restore:
                        pdf, pictures = restore_pictures(pdf, z, part)
                    pdf = publication_page(pdf, width, author)
                    host_version = version
                else:
                    pictures = previous[n]["pictures"]
                    host_version = previous[n]["powerpoint_version"]
                    if abs(previous[n]["width_mm"] - width) > 0.0001:
                        pdf = publication_page(pdf, width, author)
                        rescaled = True
                metrics = deliver(pdf, stage / f"page-{n}", width, formats, dpi, author)
                if abs(metrics["height_mm"] - width * h / w) > max(
                    0.12, 0.001 * metrics["height_mm"]
                ):
                    raise ValueError("Unexpected PowerPoint page aspect ratio")
                results.append(
                    {
                        "slide": n,
                        "slide_id": sid,
                        "page_key": keys[n],
                        "reused": n not in changed,
                        "rescaled": rescaled,
                        "powerpoint_version": host_version,
                        "pictures": pictures,
                        **metrics,
                    }
                )
        summary = {
            "page_count": len(results),
            "reused": len(results) - len(todo),
            "restored_images": sum(
                pic["status"] == "original"
                for row in results
                for pic in row["pictures"]
            ),
            "powerpoint_sessions": int(bool(todo)),
        }
        dump(
            stage / "print.json",
            {
                "format": FORMAT,
                "source_sha256": pin,
                "source_mm": [w, h],
                "summary": summary,
                "pages": results,
            },
        )
        if digest(source.read_bytes()) != pin:
            raise ValueError("Source PPTX changed during export")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        stage.rename(dest)
    return summary
