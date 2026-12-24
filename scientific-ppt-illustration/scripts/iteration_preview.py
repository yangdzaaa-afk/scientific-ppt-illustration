# SPDX-License-Identifier: MIT
"""Cached, one-session previews for iterative PPT figure refinement.

The normal editing loop should render only changed decks and reuse previews for
unchanged sources.  Missing previews are delegated to ``figure_panels`` which
opens one private PowerPoint session for the whole batch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def _normalise(config: Path) -> list[dict]:
    payload = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or set(payload) != {"decks"}:
        raise ValueError("Supply a JSON object containing only a decks list")
    decks = payload["decks"]
    if not isinstance(decks, list) or not decks:
        raise ValueError("Supply one or more decks")
    result = []
    for item in decks:
        if not isinstance(item, dict) or set(item) - {"source", "slides", "width_px", "roundtrip", "label"}:
            raise ValueError("Each deck needs source and optional slides, width_px, roundtrip, label")
        source = (config.parent / item.get("source", "")).resolve()
        if not source.is_file() or source.suffix.lower() != ".pptx":
            raise ValueError(f"Expected an existing PPTX source: {source}")
        slides = item.get("slides")
        if type(item.get("roundtrip", False)) is not bool:
            raise ValueError("roundtrip must be boolean")
        if slides is not None and (not isinstance(slides, list) or not slides or
                                   any(type(value) is not int or value < 1 for value in slides)
                                   or len(set(slides)) != len(slides)):
            raise ValueError("slides must be a list of one-based integers")
        width = item.get("width_px", 1600)
        if type(width) is not int or width < 320:
            raise ValueError("width_px must be an integer >= 320")
        result.append({
            "source": source,
            "slides": slides,
            "width_px": width,
            "roundtrip": bool(item.get("roundtrip", False)),
            "label": str(item.get("label", source.stem)),
        })
    return result


def _renderer():
    identity = {"platform": platform.platform(),
                "exporter": _digest(Path(__file__).with_name("figure_panels.py")),
                "environment": os.environ.get("SPI_PREVIEW_ENV", "")}
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\POWERPNT.EXE") as key:
                path = Path(winreg.QueryValue(key, "").strip('"'))
                identity.update(host=str(path), modified=path.stat().st_mtime_ns, size=path.stat().st_size)
        except OSError:
            identity["host"] = "unresolved"
    return identity


def _key(item: dict) -> str:
    payload = {
        "renderer": _renderer(),
        "sha256": _digest(item["source"]),
        "slides": item["slides"],
        "width_px": item["width_px"],
        "roundtrip": item["roundtrip"],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _files(folder, item):
    """Only accept exactly the requested pages and optional round-trip deck."""
    slides = item["slides"]
    if slides is None:
        from zipfile import ZipFile
        from origin_package import P, xml
        with ZipFile(item["source"]) as package:
            count = len(xml(package, "ppt/presentation.xml").find(P + "sldIdLst"))
        slides = range(1, count + 1)
    names = {f"page-{page}.png" for page in slides}
    if item["roundtrip"]:
        names.add("powerpoint-roundtrip.pptx")
    files = {}
    for name in sorted(names):
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"missing or invalid preview: {name}")
        files[name] = _digest(path)
    return files


def _valid(folder, key, item):
    try:
        index = folder / "preview.json"
        if folder.is_symlink() or folder.resolve() != folder or index.is_symlink():
            return False
        meta = json.loads(index.read_text("utf8"))
        return meta == {"cache_key": key, "files": _files(folder, item)}
    except (ValueError, OSError):
        return False


def _copy_verified(source, destination, key, item):
    if not _valid(source, key, item):
        raise ValueError("cached preview changed during export")
    destination.mkdir()
    for name in [*_files(source, item), "preview.json"]:
        shutil.copyfile(source / name, destination / name)
    if not _valid(destination, key, item):
        raise ValueError("preview copy did not match its manifest")


def preview(config, destination, *, cache_dir=None):
    """Stage all output before publication. Render duplicate jobs once."""
    from figure_panels import preview_batch

    started = perf_counter()
    config = Path(config).resolve(strict=True)
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    decks = _normalise(config)
    cache_root = Path(cache_dir).resolve() if cache_dir else config.parent / ".preview-cache"
    if cache_root.is_relative_to(destination.resolve()):
        raise ValueError("preview cache must be outside the result directory")
    cache_root.mkdir(parents=True, exist_ok=True)
    keys = [_key(item) for item in decks]
    unique = dict(zip(keys, decks))
    missing = {key: item for key, item in unique.items() if not _valid(cache_root / key, key, item)}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".iteration-preview-", dir=destination.parent) as folder:
        stage = Path(folder) / "result"
        stage.mkdir()
        if missing:
            raw_config = Path(folder) / "missing.json"
            raw_config.write_text(json.dumps({"decks": [{
                "source": str(item["source"]),
                **({"slides": item["slides"]} if item["slides"] is not None else {}),
                "width_px": item["width_px"], "roundtrip": item["roundtrip"],
            } for item in missing.values()]}), encoding="utf-8")
            raw_output = Path(folder) / "raw"
            preview_batch(raw_config, raw_output)
            for index, (key, item) in enumerate(missing.items(), 1):
                raw = raw_output / f"deck-{index:02d}"
                if _key(item) != key:
                    raise ValueError("source changed during preview")
                files = _files(raw, item)
                cache = cache_root / key
                if cache.is_symlink() or cache.resolve() != cache:
                    raise ValueError("unexpected cache link")
                cache.mkdir(exist_ok=True)
                with TemporaryDirectory(dir=cache_root) as temp:
                    for name in files:
                        shutil.copyfile(raw / name, Path(temp) / name)
                    (Path(temp) / "preview.json").write_text(
                        json.dumps({"cache_key": key, "files": files}), encoding="utf8")
                    for name in [*files, "preview.json"]:
                        (Path(temp) / name).replace(cache / name)

        report_decks = []
        for index, (item, key) in enumerate(zip(decks, keys), 1):
            target = stage / f"deck-{index:02d}"
            _copy_verified(cache_root / key, target, key, item)
            report_decks.append({
                "directory": target.name, "source": str(item["source"]),
                "label": item["label"], "cache_key": key, "cache_hit": key not in missing,
                "slides": item["slides"], "width_px": item["width_px"],
            })
        report = {
            "schema": "scientific-ppt-iteration-preview-v1", "mode": "iteration",
            "decks": report_decks, "rendered_jobs": len(missing),
            "cache_hits": sum(row["cache_hit"] for row in report_decks),
            "cache_misses": sum(not row["cache_hit"] for row in report_decks),
            "final_visual_review_deferred": True,
            "elapsed_ms": round((perf_counter() - started) * 1000, 1),
        }
        (stage / "preview.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if any(_key(item) != key for item, key in zip(decks, keys)):
            raise ValueError("source changed during preview")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(preview(args.config, args.output, cache_dir=args.cache_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
