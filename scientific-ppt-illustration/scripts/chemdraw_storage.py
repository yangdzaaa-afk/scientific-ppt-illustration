# SPDX-License-Identifier: MIT
"""Serialize a single ChemDraw drawing into an embedded CFB v3 storage."""

from struct import pack
from uuid import UUID

PROG_ID = 'ChemDraw.Document.6.0'
CLASS_ID = UUID('41ba6d21-a02e-11ce-8fd9-0020afd1f20c')
CDX_HEADER = b'VjCD0100\x04\x03\x02\x01'
_FREE, _END, _FAT = 0xffffffff, 0xfffffffe, 0xfffffffd


def _ansi(text):
    data = text.encode('ascii') + b'\0'
    return pack('<I', len(data)) + data


# MS-OLEDS CompObjStream, OleStream and Office object info. The CDX lives
# directly in CONTENTS (no filename, external moniker, package or wrapper).
CONTROL_STREAMS = {
    '\x01Ole': pack('<5I', 0x02000001, 8, 0, 0, 0),
    '\x01CompObj': (pack('<3I', 0xfffe0001, 0xa03, _FREE) + CLASS_ID.bytes_le
                     + _ansi('CS ChemDraw Drawing') + _ansi('ChemDraw Interchange Format')
                     + _ansi(PROG_ID) + pack('<4I', 0x71b239f4, 0, 0, 0)),
    '\x03ObjInfo': pack('<3H', 0, 3, 13),
}


def _entry(name, first, length, *, left=_FREE, right=_FREE, root=False, red=False):
    raw = (name + '\0').encode('utf-16le')
    return pack('<64sHBBIII16sIQQIQ', raw, len(raw), 5 if root else 2, int(not red),
                left, right, 2 if root else _FREE, CLASS_ID.bytes_le if root else b'',
                0, 0, 0, first, length)


def _append(chain, blocks, data, unit):
    start = len(blocks)
    for offset in range(0, len(data), unit):
        blocks.append(data[offset:offset+unit].ljust(unit, b'\0'))
        chain.append(len(blocks))
    chain[-1] = _END
    return start


def _table(entries):
    return pack(f'<{len(entries)}I', *entries).ljust(((len(entries)+127)//128)*512, b'\xff')


def drawing_storage(cdx):
    """Build only the four streams of this class. No external storage template."""
    if not isinstance(cdx, bytes) or not cdx.startswith(CDX_HEADER) or not 32 <= len(cdx) <= 2**20:
        raise ValueError('expected a bounded binary ChemDraw document')
    mini_fat, mini, fat, sectors = [], [], [], []
    streams = {**CONTROL_STREAMS, 'CONTENTS': cdx}
    starts = {}
    for name, data in streams.items():
        if len(data) < 4096:
            starts[name] = _append(mini_fat, mini, data, 64)
        else:
            starts[name] = _append(fat, sectors, data, 512)
    mini_start = _append(fat, sectors, b''.join(mini), 512)
    mini_table = _append(fat, sectors, _table(mini_fat), 512)
    # CFB comparison sorts by name length first, then uppercase code units.
    directory = [_entry('Root Entry', mini_start, len(mini)*64, root=True)]
    links = ({}, dict(left=1, right=3), dict(right=4), dict(red=True))
    for (name, data), kwargs in zip(streams.items(), links, strict=True):
        directory.append(_entry(name, starts[name], len(data), **kwargs))
    directory_start = _append(fat, sectors, b''.join(directory), 512)
    # One FAT sector addresses 128 sectors, including itself.
    count = (len(fat)+126)//127
    difat = list(range(len(fat), len(fat)+count))
    fat.extend([_FAT]*count)
    header = pack('<8s16x5H6x9I109I', bytes.fromhex('d0cf11e0a1b11ae1'),
                  0x3e, 3, 0xfffe, 9, 6, 0, count, directory_start, 0, 4096,
                  mini_table, 1, _END, 0, *difat, *([_FREE]*(109-count)))
    return header + b''.join(sectors) + _table(fat)
