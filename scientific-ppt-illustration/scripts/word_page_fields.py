# SPDX-License-Identifier: MIT
"""Check whether an ordinary saved Word footer independently supplies a PAGE field."""
import re
from word_story_fields import _UNSET, walk_fields

_PAGE=re.compile(r"^\s*PAGE(?=\s|\\|$)",re.I)


def has_standalone_page(story):
    """Never infer a printed page value from a nested operand or its cached digits.

    True means there is a saved, independently placed PAGE field, not that its
    cache is up to date. False permits adding one; an uncertain range must not.
    """
    found=False
    uncertain=False

    def scope_error(reason):
        raise ValueError("page_field_scope: "+reason+"；不能确认已有独立页码，不刷新或追加重复域。")

    def record(code,location,provisional):
        nonlocal found,uncertain
        if location=="operand":
            return
        if _PAGE.match(code):
            if location=="top" and not provisional:
                found=True
            else:
                uncertain=True
        elif (token:=code.lstrip().split(maxsplit=1)) and _UNSET in token[0] and (
                "PAGE".startswith(token[0].split(_UNSET,1)[0].upper())):
            uncertain=True  # do not synthesize an operator name across a nested field

    walk_fields(story,record,scope_error,limit=5)
    if uncertain and not found:
        scope_error("页码可能属于其他域的结果、修订、兼容分支或独立文本框")
    return found
