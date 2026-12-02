# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Editable chemical-formula text runs for native PowerPoint DrawingML.

The parser deliberately separates label typography from molecular geometry.
Use explicit ``_`` and ``^`` markup when a number is a charge rather than a
stoichiometric subscript (for example ``SO_4^2-`` or ``Fe^3+``).
"""
from __future__ import annotations

from dataclasses import dataclass
from numbers import Real


SUBSCRIPT_CHARS = str.maketrans('₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎', '0123456789+-=()')
SUPERSCRIPT_CHARS = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾', '0123456789+-=()')


@dataclass(frozen=True)
class FormulaRun:
    text: str
    baseline: int | None = None
    scale: float = 1.0


def _braced(text: str, start: int) -> tuple[str, int]:
    if start >= len(text) or text[start] != '{':
        return text[start:start + 1], start + 1
    end = text.find('}', start + 1)
    if end < 0:
        raise ValueError('化学式标记缺少闭合 }')
    if end == start + 1:
        raise ValueError('化学式上下标不能为空')
    return text[start + 1:end], end + 1


def formula_runs(formula: str, *, auto_subscripts: bool = True,
                 subscript_baseline: int = -25000,
                 superscript_baseline: int = 30000,
                 script_scale: float = 0.82) -> list[FormulaRun]:
    """Split a formula into editable runs with native baseline attributes.

    Plain digit sequences following a symbol or closing parenthesis become
    subscripts when ``auto_subscripts`` is true. Explicit markup is preferred
    for charges: ``CO_2``, ``*N(CH_3)_2``, ``Fe^3+`` and ``+e^-``.
    """
    if not isinstance(formula, str) or not formula:
        raise ValueError('化学式必须为非空字符串')
    if not isinstance(script_scale, Real) or not 0 < script_scale <= 1:
        raise ValueError('script_scale 必须在 (0, 1] 内')
    result: list[FormulaRun] = []

    def append(text: str, baseline: int | None = None, scale: float = 1.0) -> None:
        if not text:
            return
        if result and result[-1].baseline == baseline and result[-1].scale == scale:
            result[-1] = FormulaRun(result[-1].text + text, baseline, scale)
        else:
            result.append(FormulaRun(text, baseline, scale))

    i = 0
    previous = ''
    while i < len(formula):
        char = formula[i]
        if char in '_^':
            value, i = _braced(formula, i + 1)
            if char == '^' and i < len(formula) and formula[i] in '+-':
                value += formula[i]
                i += 1
            append(value, subscript_baseline if char == '_' else superscript_baseline, script_scale)
            previous = value[-1:]
            continue
        if char in '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎':
            value = char.translate(SUBSCRIPT_CHARS)
            append(value, subscript_baseline, script_scale)
            previous = char
            i += 1
            continue
        if char in '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾':
            value = char.translate(SUPERSCRIPT_CHARS)
            append(value, superscript_baseline, script_scale)
            previous = char
            i += 1
            continue
        if auto_subscripts and char.isdigit() and previous not in ('', '^'):
            end = i + 1
            while end < len(formula) and formula[end].isdigit():
                end += 1
            append(formula[i:end], subscript_baseline, script_scale)
            previous = formula[end - 1]
            i = end
            continue
        append(char)
        previous = char
        i += 1
    return result


def add_formula_runs(text_frame, formula: str, *, size_pt: float,
                     font_name: str = 'Arial', color=None, bold: bool = False,
                     auto_subscripts: bool = True) -> list:
    """Populate a python-pptx text frame with editable formula runs."""
    if size_pt <= 0:
        raise ValueError('size_pt 必须为正')
    text_frame.clear()
    paragraph = text_frame.paragraphs[0]
    runs = []
    for spec in formula_runs(formula, auto_subscripts=auto_subscripts):
        run = paragraph.add_run()
        run.text = spec.text
        run.font.name = font_name
        run.font.size = __import__('pptx.util', fromlist=['Pt']).Pt(size_pt * spec.scale)
        run.font.bold = bold
        if color is not None:
            run.font.color.rgb = color
        if spec.baseline is not None:
            run._r.get_or_add_rPr().set('baseline', str(spec.baseline))
        runs.append(run)
    return runs
