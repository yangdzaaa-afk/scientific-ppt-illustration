# SPDX-License-Identifier: MIT
"""Check staged release bytes. Use --write after staging changes, then stage SHA256SUMS."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
NAME = b"SHA256SUMS"


def manifest():
    """Stream Git blobs so checkout CRLF conversion and local files cannot affect release hashes."""
    listing = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT)
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as git:
        for entry in listing.split(b"\0")[:-1]:
            header, path = entry.split(b"\t", 1)
            mode, oid, stage = header.split()
            if stage != b"0" or not mode.startswith(b"100") or any(c in path for c in b"\r\n\\"):
                raise ValueError(f"Unsupported or unmerged entry {path!r}")
            if path == NAME:
                continue
            git.stdin.write(oid + b"\n")
            git.stdin.flush()
            actual, kind, size = git.stdout.readline().split()
            if actual != oid or kind != b"blob":
                raise ValueError(f"Unexpected Git object for {path!r}")
            data = git.stdout.read(int(size))
            if len(data) != int(size) or git.stdout.read(1) != b"\n":
                raise ValueError(f"Incomplete Git blob for {path!r}")
            yield sha256(data).hexdigest().encode() + b"  " + path + b"\n"
    if git.returncode:
        raise RuntimeError("git cat-file failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    expected = b"".join(manifest())
    if args.write:
        (ROOT / NAME.decode()).write_bytes(expected)
    else:
        staged = subprocess.check_output(["git", "show", ":SHA256SUMS"], cwd=ROOT)
        if staged != expected:
            raise SystemExit("Staged SHA256SUMS differs. Run with --write and stage the manifest.")
    print("Generated" if args.write else "Verified", len(expected.splitlines()), "tracked files")
