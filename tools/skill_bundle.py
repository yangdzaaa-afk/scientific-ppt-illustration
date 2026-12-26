# SPDX-License-Identifier: MIT
"""Verify an installed skill set or build a portable ZIP from release hashes."""
import argparse
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
MAIN = "scientific-ppt-illustration"
PACKAGES = (MAIN, "word-manuscript-si-crossrefs", "originpro-spectra-grouped-curves")


def files(root):
    records = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf8").splitlines():
        digest, name = line.split("  ", 1)
        if name.split("/", 1)[0] not in PACKAGES:
            continue
        if ".." in PurePosixPath(name).parts or "\\" in name or ":" in name or name in records:
            raise ValueError(f"Unsafe release path: {name}")
        records[name] = digest
    required = {f"{folder}/SKILL.md" for folder in PACKAGES} | {f"{MAIN}/scripts/scientific_ppt.py"}
    if not required <= records.keys():
        raise ValueError(f"Incomplete release manifest: {sorted(required - records.keys())}")
    return records


def checked(root, name, expected):
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing or external file: {name}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        data = data.replace(b"\r\n", b"\n")
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Changed file: {name}")
    return data


def verify(destination, records):
    destination = destination.expanduser()
    missing = [name for name in PACKAGES if not (destination/name/"SKILL.md").is_file()]
    if missing:
        raise ValueError("Incomplete installation. Install these sibling directories alongside the main skill: "
                         + ", ".join(missing))
    for name, digest in records.items():
        checked(destination, name, digest)


def bundle(root, target, records):
    if target.suffix.lower() != ".zip" or target.exists():
        raise ValueError("Choose a new ZIP file")
    with TemporaryDirectory(dir=target.parent) as folder:
        temp = Path(folder)/"release.zip"
        with ZipFile(temp, "x", compression=ZIP_DEFLATED, compresslevel=1) as out:
            for name, digest in records.items():
                out.writestr(name, checked(root, name, digest))
        with ZipFile(temp) as z:
            if z.testzip() or set(z.namelist()) != set(records):
                raise ValueError("ZIP verification failed")
        import os
        os.link(temp, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", type=Path, metavar="SKILLS_DIRECTORY")
    mode.add_argument("--zip", type=Path, metavar="NEW_ARCHIVE")
    args = parser.parse_args()
    try:
        records = files(ROOT)
        if args.check:
            verify(args.check, records)
        else:
            bundle(ROOT, args.zip, records)
        print(f"Verified {len(records)} files across {len(PACKAGES)} skill directories")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
