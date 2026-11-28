# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Preview publication and user-output protection regressions."""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "render_pptx.py"
SPEC = importlib.util.spec_from_file_location("render_pptx", SCRIPT)
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "test.pptx"
        self.source.write_bytes(b"input belongs to user")
        self.destination = self.root / "preview"

    def _convert(self, command, **kwargs):
        if "--convert-to" in command:
            folder = Path(command[command.index("--outdir") + 1])
            (folder / "test.pdf").write_bytes(b"fake pdf")
        else:
            prefix = Path(command[-1])
            prefix.with_name(prefix.name + "-1.png").write_bytes(b"fake png")
            prefix.with_name(prefix.name + "-2.png").write_bytes(b"fake png 2")
        return subprocess.CompletedProcess(command, 0, "", "")

    def _render(self, side_effect=None, **kwargs):
        with patch.object(renderer.shutil, "which", side_effect=lambda name: "/mock/" + name), \
             patch.object(renderer.subprocess, "run", side_effect=side_effect or self._convert):
            return renderer.render(self.source, self.destination, **kwargs)

    def test_success_publishes_manifest_and_only_current_pages(self):
        result = self._render(dpi=200)
        self.assertEqual(result["page_count"], 2)
        self.assertEqual(result["dpi"], 200)
        self.assertFalse(result["powerpoint_verified"])
        self.assertEqual(result["source"], str(self.source.resolve()))
        self.assertEqual(set(p.name for p in self.destination.iterdir()),
                         {"slide-1.png", "slide-2.png", "render-manifest.json"})
        manifest = json.loads((self.destination / "render-manifest.json").read_text())
        self.assertEqual(manifest["pages"], ["slide-1.png", "slide-2.png"])
        self.assertEqual(self.source.read_bytes(), b"input belongs to user")
        self.assertFalse(list(self.root.glob(".pptx-preview-*")))

    def test_existing_empty_directory_is_preserved(self):
        self.destination.mkdir()
        inode = self.destination.stat().st_ino
        self._render()
        self.assertEqual(self.destination.stat().st_ino, inode)

    def test_existing_preview_is_never_overwritten_or_cleaned(self):
        self.destination.mkdir()
        old = self.destination / "slide-3.png"
        old.write_bytes(b"old output")
        with patch.object(renderer.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "必须为空"):
                renderer.render(self.source, self.destination)
            run.assert_not_called()
        self.assertEqual(old.read_bytes(), b"old output")
        self.assertEqual(list(self.destination.iterdir()), [old])

    def test_renderer_failure_leaves_existing_empty_directory_empty(self):
        self.destination.mkdir()
        def fail(command, **kwargs):
            if "--convert-to" in command:
                return self._convert(command, **kwargs)
            Path(command[-1] + "-1.png").write_bytes(b"partial png")
            raise subprocess.CalledProcessError(1, command, stderr="conversion failed")
        with self.assertRaises(subprocess.CalledProcessError):
            self._render(side_effect=fail)
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertFalse(list(self.root.glob(".pptx-preview-*")))

    def test_missing_or_wrong_input_and_invalid_dpi_do_not_create_output(self):
        for source in ("", self.root / "missing.pptx", self.root / "wrong.txt"):
            if isinstance(source, Path) and source.name == "wrong.txt":
                source.touch()
            with self.subTest(source=source), self.assertRaises(ValueError):
                renderer.render(source, self.destination)
        for dpi in (0, -10, 1.5, True):
            with self.subTest(dpi=dpi), self.assertRaises(ValueError):
                renderer.render(self.source, self.destination, dpi=dpi)
        self.assertFalse(self.destination.exists())

    def test_publication_failure_rolls_back_its_files(self):
        self.destination.mkdir()
        inode = self.destination.stat().st_ino
        with patch.object(renderer.shutil, "copyfileobj", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self._render()
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(self.destination.stat().st_ino, inode)
        self.assertFalse(list(self.root.glob(".pptx-preview-*")))

    def test_converter_producing_no_pages_does_not_publish(self):
        def no_pages(command, **kwargs):
            if "--convert-to" in command:
                return self._convert(command, **kwargs)
            return subprocess.CompletedProcess(command, 0, "", "")
        with self.assertRaisesRegex(RuntimeError, "预览页"):
            self._render(side_effect=no_pages)
        self.assertFalse(self.destination.exists())

    def test_changed_output_directory_during_render_is_preserved(self):
        def add_user_file(command, **kwargs):
            completed = self._convert(command, **kwargs)
            if "--convert-to" not in command:
                self.destination.mkdir()
                (self.destination / "user.txt").write_text("keep")
            return completed
        with self.assertRaisesRegex(ValueError, "必须为空"):
            self._render(side_effect=add_user_file)
        self.assertEqual((self.destination / "user.txt").read_text(), "keep")
        self.assertEqual(len(list(self.destination.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
