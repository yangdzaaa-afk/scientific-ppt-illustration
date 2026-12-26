# SPDX-License-Identifier: MIT
"""Read the stored visibility of radical indices and n-ary limits (not layout)."""
from native_scripts import M, W

_SLOTS = {
    M + "rad": (("deg", "degHide"),),
    M + "nary": (("sub", "subHide"), ("sup", "supHide")),
}


def _has_content(slot):
    # The equation writer leaves omitted limits empty; Office can also leave
    # an empty math run. An unknown child/operator is not proof of emptiness.
    for node in slot:
        if not isinstance(node.tag, str) or node.tag == M + "argPr":
            continue
        if node.tag == M + "r" and all(
            sub.tag in {M + "t", M + "rPr", W + "rPr"} for sub in node
        ) and not any((t.text or "").strip() for t in node.findall(M + "t")):
            continue
        return True
    return False


def visibility_issues(math):
    """Expected expressions never request hiding a nonempty degree or limit.

    Omitted switch => shown; present with no m:val => hidden. Preserve evidence
    separately from the stored expression tree. Do not interpret bad switches
    or discard a nonempty but invisible operand as if its value were absent.
    """
    issues = []
    for index, op in enumerate((n for n in math.iter() if n.tag in _SLOTS), 1):
        props = op.findall(op.tag + "Pr")
        for slot, flag in _SLOTS[op.tag]:
            switches = [n for p in props for n in p.iter(M + flag)]
            if not switches:
                continue
            operands = op.findall(M + slot)
            ok = (len(props) == len(switches) == len(operands) == 1
                  and switches[0].getparent() is props[0]
                  and set(switches[0].attrib) <= {M + "val"} and not len(switches[0]))
            if not ok:
                state = "unverified_setting"
            else:
                val = switches[0].get(M + "val", "1")
                if val in ("0", "false", "off"):
                    continue
                if val in ("1", "true", "on"):
                    if not _has_content(operands[0]):
                        continue
                    state = "hidden_nonempty_argument"
                else:
                    state = "unverified_setting"
            issues.append({"operator": op.tag.removeprefix(M), "operator_index": index,
                           "argument": slot, "property": flag, "state": state})
    return issues
