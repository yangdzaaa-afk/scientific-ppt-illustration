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
        if slides is not None and (not isinstance(slides, list) or
                                   any(type(value) is not int for value in slides)):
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


def _key(item: dict) -> str:
    payload = {
        "sha256": _digest(item["source"]),
        "slides": item["slides"],
        "width_px": item["width_px"],
        "roundtrip": item["roundtrip"],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _copy_tree(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    for child in source.iterdir():
        target = destination / child.name
        if child.is_dir():
            shutil.copytree(child, target)
        else:
            shutil.copy2(child, target)


def preview(config, destination, *, cache_dir=None):
    """Preview changed candidates once and reuse valid cached candidates."""
    from figure_panels import preview_batch

    started = perf_counter()
    config = Path(config).resolve(strict=True)
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    decks = _normalise(config)
    cache_root = Path(cache_dir).resolve() if cache_dir else config.parent / ".preview-cache"
    cache_root.mkdir(parents=True, exist_ok=True)
    entries = []
    missing = []
    for index, item in enumerate(decks, 1):
        key = _key(item)
        cache = cache_root / key
        cached_report = cache / "preview.json"
        if cached_report.is_file() and any(cache.glob("page-*.png")):
            entries.append((index, item, key, cache, True))
        else:
            entries.append((index, item, key, cache, False))
            missing.append((index, item, key, cache))

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".iteration-preview-", dir=destination.parent) as folder:
        raw_config = Path(folder) / "missing.json"
        raw_config.write_text(json.dumps({
            "decks": [{
                "source": str(item["source"]),
                **({"slides": item["slides"]} if item["slides"] is not None else {}),
                "width_px": item["width_px"],
                "roundtrip": item["roundtrip"],
            } for _, item, _, _ in missing]}, ensure_ascii=False), encoding="utf-8")
        raw_output = Path(folder) / "raw"
        if missing:
            preview_batch(raw_config, raw_output)
            for raw_index, (_, _, _, cache) in enumerate(missing, 1):
                _copy_tree(raw_output / f"deck-{raw_index:02d}", cache)
                (cache / "preview.json").write_text(json.dumps({"cache_key": missing[raw_index - 1][2]}, indent=2), encoding="utf-8")

        report_decks = []
        for index, item, key, cache, was_cached in entries:
            target = destination / f"deck-{index:02d}"
            _copy_tree(cache, target)
            report_decks.append({
                "directory": target.name,
                "source": str(item["source"]),
                "label": item["label"],
                "cache_key": key,
                "cache_hit": was_cached,
                "slides": item["slides"],
                "width_px": item["width_px"],
            })
        report = {
            "schema": "scientific-ppt-iteration-preview-v1",
            "mode": "iteration",
            "decks": report_decks,
            "cache_hits": sum(row["cache_hit"] for row in report_decks),
            "cache_misses": sum(not row["cache_hit"] for row in report_decks),
            "final_visual_review_deferred": True,
            "elapsed_ms": round((perf_counter() - started) * 1000, 1),
        }
        (destination / "preview.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
