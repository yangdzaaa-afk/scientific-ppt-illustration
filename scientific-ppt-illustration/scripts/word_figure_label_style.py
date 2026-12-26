# SPDX-License-Identifier: MIT
"""Check native caption identifier runs before using a number to change artwork."""
import re
from manuscript_objects import W, _visible
from word_literal_revision import _run_level, _style_tables

# Include the separator in the proof, but not the caption's descriptive title.
_LABEL=re.compile(r"^\s*(Figure|Fig\.?|图|Scheme)\s*(S?)\s*([0-9]+)\s*(?:[。:：|、]|\.(?![0-9])|$)",re.I)
_ART={W+"drawing",W+"object",W+"pict"}


def _parts(paragraph):
    for n in _visible(paragraph):
        if n.tag==W+"t":yield n.text or "",n.getparent()
        elif n.tag in {W+"tab",W+"br",W+"cr"} and n.getparent().tag==W+"r":yield " ",n.getparent()


def _caption_slots(body,selected):
    # Limit text/style inspection to the same genuine or competing caption
    # slots, not every run of a large manuscript or its bibliography.
    slots={selected}
    for style in body.iter(W+"pStyle"):
        prop=style.getparent();p=prop.getparent()
        if (prop.tag==W+"pPr" and p is not None and p.tag==W+"p"
                and style.get(W+"val","").casefold()=="caption"):
            slots.add(p)
    for n in body.iter(W+"fldSimple",W+"instrText"):
        if re.match(r"\s*SEQ\s+(?:Figure|Scheme)\b",n.get(W+"instr",n.text or ""),re.I):
            p=next(n.iterancestors(W+"p"),None)
            if p is not None:slots.add(p)
    for n in body.iter(*_ART):
        for parent in n.iterancestors():
            if parent is body:break
            slots.update(s for s in (parent.getprevious(),parent.getnext()) if s is not None and s.tag==W+"p")
    return slots


def _possible(chunks,wanted):
    # Saved properties apply to a run, not independently to its digits. An
    # uncertain numeric fragment can block a choice but never select a target.
    states={0}
    for digits,optional in chunks:
        further={i+len(digits) for i in states if wanted.startswith(digits,i)}
        states=(states|further) if optional else further
        if not states:return False
    return len(wanted) in states


def require_label_style(archive,root,selected,number,*,scheme=False):
    """Raw title text alone is insufficient; accept only a stable, ordinary number.

    Uncertain alternate claims can block an edit, never qualify an extra target.
    """
    if len(number)>64:raise ValueError("caption_label_style: unsupported identifier length")
    supplemental=number.startswith("S");digits=number[1:] if supplemental else number
    tables=None
    for p in _caption_slots(root.find(W+"body"),selected):
        text="".join(t for t,_ in _parts(p));m=_LABEL.match(text)
        target=p is selected
        if not m or (m[1].lower()=="scheme")!=scheme:
            if target:raise ValueError("caption_label_style: cannot verify the complete caption identifier")
            continue
        raw=m[3]
        if not target:
            # A mandatory input digit cannot be fabricated from absent glyphs.
            it=iter(raw)
            if (supplemental and not m[2]) or not all(d in it for d in digits):continue
        if len(raw)>512:raise ValueError("caption_label_style: numeric caption exceeds the style-identity check bound")
        if tables is None:
            try:tables=_style_tables(archive)
            except ValueError as exc:raise ValueError("caption_label_style: saved Word style parts cannot establish a definite label") from exc
        uncertain_prefix=False;chunks=[];series_uncertain=False;offset=0
        # A full stop followed by a digit can be a decimal/chapter number. A
        # hidden space in "1. 2" is not reliable evidence of a whole Figure 1.
        check_dot=target and text[m.end()-1:m.end()]=="."
        for fragment,run in _parts(p):
            start,end=offset,offset+len(fragment);offset=end
            if start>=m.end() and not check_dot:break
            if start==end or end<=m.start(1):continue
            try:ordinary=run.tag==W+"r" and _run_level(run,p,tables) is None
            except ValueError:ordinary=False
            if start<m.end():
                uncertain_prefix |= not ordinary
                if start<m.end(2) and end>m.start(2) and not ordinary:series_uncertain=True
                lo,hi=max(start,m.start(3)),min(end,m.end(3))
                if lo<hi:chunks.append((text[lo:hi],not ordinary))
            if check_dot and end>m.end():
                first=fragment[max(0,m.end()-start)]
                if first in "0123456789":uncertain_prefix=True;check_dot=False
                elif ordinary:check_dot=False
        if target and (raw!=digits or bool(m[2])!=supplemental or uncertain_prefix):
            raise ValueError("caption_label_style: 图号含隐藏、上下标、基线偏移或未能确认的字符样式，不能据此换图")
        if not target and uncertain_prefix and (bool(m[2])==supplemental or series_uncertain and not supplemental) and _possible(chunks,digits):
            raise ValueError("caption_label_style: 另一个题注因隐藏/上下标或未证样式也可能指此图号；不选择图片")
