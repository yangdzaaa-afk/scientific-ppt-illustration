# SPDX-License-Identifier: MIT
"""R11 fixed-source comparisons; no radius/light/camera substitution."""
from dataclasses import replace
from curved_sweep_cases import cases as r11_cases


def cases():
    rows=[]
    for row in r11_cases():
        scale=.5 if row['id'].endswith('-2') else 1.
        # Scale page, positions, radius-on-page and text together for publication.
        rows.append({**row,'page_scale':scale,'page':(1200*scale,675*scale),
            'camera':replace(row['camera'],origin=(870*scale,300*scale),scale=row['camera'].scale*scale)})
    return tuple(rows)


def probe_cases():
    return tuple(row for row in r11_cases() if row['id'] in ('transport-1','fiber-2'))
