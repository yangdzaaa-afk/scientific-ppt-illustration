# SPDX-License-Identifier: MIT
"""Copy unchanged Office package streams without paying for a second deflate."""

from copy import copy
from zipfile import ZIP64_LIMIT, ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

BLOCK = 1024 * 1024


def _copy_stream(source, dest, info, *, verified):
    """Bounded CPython fast path. Let zipfile handle every unusual entry."""
    if (
        info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
        or info.flag_bits & ~0x806
        or info.extra
        or info.file_size < 16384
        or max(info.file_size, info.compress_size) >= ZIP64_LIMIT
        or not all(
            hasattr(dest, key) for key in ("fp", "filelist", "NameToInfo", "start_dir")
        )
        or not hasattr(info, "FileHeader")
        or not getattr(source, "fp", None)
        or not source.fp.seekable()
        or not dest.fp.seekable()
    ):
        return False
    # Opening through zipfile verifies the local name, flags and entry bounds.
    # ZipExtFile's offset is optional. No assumptions about local header sizes.
    with source.open(info) as payload:
        start = getattr(payload, "_orig_compress_start", None)
        if (
            not isinstance(start, int)
            or start <= info.header_offset
            or start + info.compress_size > getattr(source, "start_dir", 0)
        ):
            return False
        if not verified:
            while payload.read(BLOCK):
                pass
    target = copy(info)
    target.header_offset = dest.start_dir
    header = target.FileHeader(zip64=False)
    dest.fp.seek(dest.start_dir)
    dest.fp.write(header)
    source.fp.seek(start)
    remaining = info.compress_size
    while remaining:
        block = source.fp.read(min(BLOCK, remaining))
        if not block:
            raise BadZipFile("Incomplete compressed Office member: " + info.filename)
        dest.fp.write(block)
        remaining -= len(block)
    dest.start_dir = dest.fp.tell()
    # The standard writer still builds the central directory and end records.
    dest.filelist.append(target)
    dest.NameToInfo[target.filename] = target
    return True


def _replacement(info, data):
    item = copy(info)
    # Already-compressed microscopy images and rendered plates barely shrink
    # on a second deflate. Keep highly compressible artwork on its old path.
    if (
        len(data) >= 65536
        and item.filename.startswith(("word/media/", "ppt/media/"))
        and item.filename.lower().endswith((".png", ".jpg", ".jpeg"))
        and data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
        and item.compress_type == ZIP_DEFLATED
        and item.compress_size >= item.file_size * 0.97
    ):
        item.compress_type = ZIP_STORED
    return item


def rewrite(source, output, changes, *, verified=False):
    """Use a fresh private output. Never append stale copies of replaced parts.

    source is an open ZipFile used exclusively in this call. Pass verified only
    after an independent full CRC pass on this exact snapshot. The default
    checks every copied stream, including images and embeddings.
    """
    names = set(source.namelist())
    if len(names) != len(source.infolist()):
        raise ValueError("Duplicate Office package parts")
    with ZipFile(output, "w") as dest:
        dest.comment = source.comment
        for info in source.infolist():
            name = info.filename
            if name in changes:
                dest.writestr(_replacement(info, changes[name]), changes[name])
            elif not _copy_stream(source, dest, info, verified=verified):
                dest.writestr(copy(info), source.read(info))
        for name in sorted(changes.keys() - names):
            dest.writestr(name, changes[name])
