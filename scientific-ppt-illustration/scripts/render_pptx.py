# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Render an isolated LibreOffice preview without overwriting existing output."""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def _executable(explicit, candidates):
    for candidate in ([explicit] if explicit else candidates):
        resolved = shutil.which(str(candidate))
        if resolved:
            return resolved
    raise ValueError("找不到可执行文件：" + str(explicit or "/".join(candidates)))


def _require_empty(destination):
    if destination.exists():
        if not destination.is_dir():
            raise ValueError("预览输出路径不是目录：" + str(destination))
        if any(destination.iterdir()):
            raise ValueError("预览目录必须为空，请指定新的目录：" + str(destination))


def _publish(staged, destination):
    """Publish only completed output; preserve any pre-existing empty directory."""
    _require_empty(destination)
    if not destination.exists():
        # Staging is on the same filesystem as the destination.
        staged.rename(destination)
        return
    created = []
    try:
        for source in sorted(staged.iterdir()):
            target = destination / source.name
            # Exclusive creation protects files added by another process meanwhile.
            with target.open("xb") as output:
                created.append(target)
                with source.open("rb") as content:
                    shutil.copyfileobj(content, output)
    except BaseException:
        for target in created:
            target.unlink(missing_ok=True)
        raise


def render(pptx, out_dir, dpi=160, libreoffice=None, pdftoppm=None):
    """Return the manifest after rendering into a new or empty output directory."""
    source = Path(pptx).expanduser().resolve()
    destination = Path(out_dir).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".pptx":
        raise ValueError("输入必须是存在的 .pptx 文件：" + str(source))
    if isinstance(dpi, bool) or not isinstance(dpi, int) or dpi <= 0:
        raise ValueError("dpi 必须为正整数")
    _require_empty(destination)
    lo = _executable(libreoffice, ("libreoffice", "soffice"))
    ppm = _executable(pdftoppm, ("pdftoppm",))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".pptx-preview-", dir=destination.parent
    ) as temporary:
        temporary = Path(temporary)
        converted = temporary / "converted"
        converted.mkdir()
        staged = temporary / "pages"
        staged.mkdir()
        profile = (temporary / "profile").as_uri()
        subprocess.run(
            [lo, "-env:UserInstallation=" + profile, "--headless", "--convert-to",
             "pdf", "--outdir", str(converted), str(source)],
            check=True, timeout=120, capture_output=True, text=True,
        )
        pdf = converted / (source.stem + ".pdf")
        if not pdf.is_file():
            raise RuntimeError("LibreOffice 未生成 PDF")
        subprocess.run(
            [ppm, "-r", str(dpi), "-png", str(pdf), str(staged / "slide")],
            check=True, timeout=120, capture_output=True, text=True,
        )
        numbered = []
        for page in staged.iterdir():
            match = re.fullmatch(r"slide-(\d+)\.png", page.name)
            if match and page.is_file() and page.stat().st_size:
                numbered.append((int(match[1]), page.name))
        numbered.sort()
        if not numbered or [n for n, _ in numbered] != list(range(1, len(numbered) + 1)):
            raise RuntimeError("未生成完整、连续的预览页")
        manifest = {
            "source": str(source),
            "renderer": "LibreOffice + pdftoppm",
            "executables": {"libreoffice": lo, "pdftoppm": ppm},
            "dpi": dpi,
            "page_count": len(numbered),
            "pages": [name for _, name in numbered],
            "powerpoint_verified": False,
            "limitations": "LibreOffice preview; native 3D appearance may differ from PowerPoint.",
        }
        (staged / "render-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        _publish(staged, destination)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx")
    parser.add_argument("--out-dir", required=True, help="新目录或现有空目录；不会覆盖已有文件")
    parser.add_argument("--dpi", type=int, default=160)
    parser.add_argument("--libreoffice", help="LibreOffice/soffice 可执行文件路径")
    parser.add_argument("--pdftoppm", help="pdftoppm 可执行文件路径")
    args = parser.parse_args(argv)
    try:
        manifest = render(args.pptx, args.out_dir, args.dpi, args.libreoffice, args.pdftoppm)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or getattr(error, "stdout", None)
        parser.exit(1, str(error) + ("\n" + str(detail).strip() if detail else "") + "\n")
    print("Preview:", Path(args.out_dir).resolve(),
          f"({manifest['page_count']} pages, LibreOffice, not PowerPoint)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
