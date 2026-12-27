# SPDX-License-Identifier: MIT
"""Resolve a bounded, explicit SVG family list to one native Latin typeface.

Keep a single declared name verbatim, even if it exists only on the recipient's
computer. In a stack use source order, not the host's substitute for an absent
named family. This is family selection, not CSS shaping or a glyph-level oracle.
"""
import re
from functools import lru_cache
from shutil import which
from subprocess import run, TimeoutExpired
import sys

_GENERIC = {'serif', 'sans-serif', 'monospace'}
_OTHER_GENERIC = {'cursive', 'fantasy', 'system-ui', 'ui-serif', 'ui-sans-serif',
                  'ui-monospace', 'ui-rounded', 'emoji', 'math', 'fangsong'}
_NAME = re.compile(r'[\w][\w .-]{0,99}\Z', re.UNICODE)


def _stack(css):
    if len(css) > 512:
        raise ValueError('SVG font-family list exceeds budget')
    out = []
    for raw in css.split(','):
        name = raw.strip()
        quoted = name.startswith(('"', "'"))
        if quoted:
            if len(name) < 2 or name[-1] != name[0]:
                raise ValueError('SVG font-family quote is unbalanced')
            name = name[1:-1].strip()
        if not quoted and name.casefold() in _OTHER_GENERIC:
            raise ValueError('Unsupported SVG generic font family; declare a named alternative')
        if not _NAME.fullmatch(name):
            raise ValueError('SVG font-family requires simple family names')
        out.append((name, not quoted and name.casefold() in _GENERIC))
    if len(out) > 8:
        raise ValueError('SVG font-family list exceeds eight candidates')
    return out


@lru_cache(maxsize=3)
def _generic(name):
    if name not in _GENERIC or not sys.platform.startswith('linux') or not which('fc-match'):
        raise ValueError('SVG generic font family cannot be resolved on this host; specify a named family')
    try:
        result = run(['fc-match', '-f', '%{family[0]}', name], capture_output=True,
                     text=True, timeout=3, check=False)
    except (OSError, TimeoutExpired) as exc:
        raise ValueError('Cannot resolve declared SVG generic family') from exc
    family = result.stdout.strip()
    if result.returncode or not _NAME.fullmatch(family):
        raise ValueError('SVG generic font resolution returned no concrete family')
    return family


def font_binding(css):
    choices = _stack(css)
    requested = [name for name, _ in choices]
    if len(choices) == 1 and not choices[0][1]:
        return requested[0], dict(requested=requested, written=requested[0],
                                  status='declared_name_not_probed')
    from font_metrics import FontFamilyUnavailable, resolve_font
    for index, (name, generic) in enumerate(choices):
        family = _generic(name.casefold()) if generic else name
        try:
            face = resolve_font(family)
        except FontFamilyUnavailable:
            continue
        written = face.family
        status = 'host_generic' if generic else ('selected_fallback' if index else 'named')
        return written, dict(requested=requested, written=written, status=status)
    raise ValueError('None of the declared SVG font families is installed; supply an available fallback')
