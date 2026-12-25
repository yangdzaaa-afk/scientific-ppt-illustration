# SPDX-License-Identifier: MIT
"""Lossless digit/subscript/charge input for material identification, not rendering."""
import re
import unicodedata

_DIGITS = '0123456789'
_SUB = '₀₁₂₃₄₅₆₇₈₉'
_SUP = '⁰¹²³⁴⁵⁶⁷⁸⁹'
_SIGNS = '+-−'
_SUP_SIGNS = '⁺⁻⁻'


def script_chars(text, role):
    if role == 'subscript':
        return text.translate(str.maketrans(_DIGITS, _SUB))
    if role == 'superscript':
        return text.translate(str.maketrans(_DIGITS + _SIGNS, _SUP + _SUP_SIGNS))
    return text


def chemical_text(value):
    """Protect explicit charge magnitudes before compatibility folding.

    Preserve count+charge in a single-element ion as M2^+ instead of M^2+.
    Nonchemical superscripts and isotope prefixes are not interpreted as valences.
    """
    if value.isascii() and not any(mark in value for mark in ('<', '^{', '_{')):
        return value
    value = re.sub(r'<(sub|sup)\b[^>]*>(.*?)</\1>', lambda m: script_chars(
        m[2], 'subscript' if m[1].lower() == 'sub' else 'superscript'), value, flags=re.I)
    value = re.sub(r'([_^])\{([^{}]+)\}', lambda m: script_chars(
        m[2], 'superscript' if m[1] == '^' else 'subscript'), value)
    value = re.sub(r'(?<=[A-Za-z0-9)₀-₉])([' + _SUP + r']+)([⁺⁻+−-])',
                   lambda m: '^' + unicodedata.normalize('NFKC', m[0]), value)
    value = re.sub(r'(?<![A-Za-z0-9])([A-Z][a-z]?)([' + _SUB + r']+)([⁺⁻+−-])',
                   lambda m: m[1] + unicodedata.normalize('NFKC', m[2]) + '^' + m[3], value)
    # Isotope-like superposed mass numbers are *not* atom counts. Keep a
    # boundary marker even when this parser cannot interpret the isotope.
    value = re.sub('[' + _SUP + ']+', lambda m: '^' + unicodedata.normalize('NFKC', m[0]), value)
    return unicodedata.normalize('NFKC', value).replace('⋅', '·')


def drawing_identity_text(body, namespace):
    """Read authored DrawingML baselines without changing the plain-text view."""
    paragraphs = []
    for paragraph in body.findall(f'.//{namespace}p'):
        parts = []
        for run in paragraph:
            t = run.find(namespace + 't')
            if t is None:
                if run.tag == namespace + 'br':
                    parts.append('\n')
                continue
            props = run.find(namespace + 'rPr')
            try:
                baseline = int(props.get('baseline', '0')) if props is not None else 0
            except ValueError:
                baseline = 0
            text = t.text or ''
            parts.append(script_chars(text, 'superscript' if baseline > 0 else 'subscript')
                         if baseline else text)
        paragraphs.append(''.join(parts))
    return '\n'.join(paragraphs)
