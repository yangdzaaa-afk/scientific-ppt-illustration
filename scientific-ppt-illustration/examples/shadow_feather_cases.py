# SPDX-License-Identifier: MIT
"""Three same-source concepts, two gap/background variants each."""
from planar_shadow_cases import cases as planar_cases
from planar_shadows import ShadowLight


def cases():
    result = []
    for source in planar_cases():
        case = dict(source)
        case['light'] = ShadowLight((source['light'].directions[1],))
        case['radius_page_px'] = 1.2
        case['subtitle'] = source['subtitle'].split(';')[0] + '; one fixed directional light'
        result.append(case)
    return tuple(result)
