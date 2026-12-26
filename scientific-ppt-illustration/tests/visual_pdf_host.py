# SPDX-License-Identifier: MIT
"""Render synthetic test decks with an opt-in private PowerPoint or LibreOffice."""
import os
import shutil
import subprocess
import sys

import pytest


def render_pdfs(folder, decks):
    if sys.platform == "win32" and os.environ.get("SPI_TEST_PRIVATE_POWERPOINT") == "1":
        from office_session import powerpoint_session

        with powerpoint_session() as app:
            for deck in decks:
                target = folder / (deck.stem + ".pdf")
                if target.exists():
                    raise FileExistsError(target)
                doc = app.Presentations.Open(str(deck), True, False, False)
                try:
                    doc.SaveAs(str(target), 32)  # ppSaveAsPDF
                finally:
                    doc.Close()
                    doc = None
        return

    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        pytest.skip("Requires LibreOffice or opt-in private Windows PowerPoint")
    subprocess.run(
        [binary, "-env:UserInstallation=" + (folder / "profile").as_uri(),
         "--headless", "--convert-to", "pdf", "--outdir", str(folder), *map(str, decks)],
        check=True, capture_output=True, timeout=90,
    )
