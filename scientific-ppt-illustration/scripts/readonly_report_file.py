# SPDX-License-Identifier: MIT
"""Explicit, optional full evidence from a successful host-free, read-only CLI call."""
import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


def new_target(path):
    path = Path(path).absolute()
    if (path.suffix.lower() != ".json" or path.exists() or path.is_symlink()
            or not path.parent.is_dir()):
        raise ValueError("--audit-json requires a new .json in an existing directory; never overwrite")
    return path


def save(path, report):
    path = new_target(path)
    data = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".audit-", delete=False) as f:
            temp = Path(f.name)
            f.write(data)
        # Race-safe no-replace publication, including against a new symlink.
        os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return {"path": str(path), "sha256": sha256(data).hexdigest(), "bytes": len(data),
            "scope": "full result_1.metadata.report from this read-only run"}
