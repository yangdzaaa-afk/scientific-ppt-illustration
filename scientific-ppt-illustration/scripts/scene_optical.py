# SPDX-License-Identifier: MIT
"""Adapt a frozen optical plan into existing Scene nodes; no registry changes."""
from copy import deepcopy
import re

from optical_layers import verify_plan


def plan_node(plan,identity):
    """Return one semantic group of standard native path nodes.

    Caller can compose anchors/opaque inserts before preparing the plan. Values
    are already in final page coordinates; this adapter adds no second frame.
    """
    verify_plan(plan)
    if not isinstance(identity,str) or re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',identity) is None:
        raise ValueError('optical scene identity must be a bounded identifier')
    children=[]
    for layer in plan.layers:
        if len(identity+'_'+layer.role)>128:raise ValueError('optical generated scene identity exceeds 128 characters')
        fill=layer.paint.native() if layer.paint else None
        if isinstance(fill,tuple):fill=list(fill)
        children.append({'id':identity+'_'+layer.role,'type':'path',
            'geometry':{'commands':[list(row) for row in layer.commands]},
            'style':{'fill':deepcopy(fill),'stroke':list(layer.stroke) if layer.stroke else None,'line_width':layer.width},
            'metadata':{'optical_role':layer.role,'optical_source_sha256':plan.source_sha256,
                'optical_plan_sha256':plan.plan_sha256,'display_model':'static visual approximation; native gradients uncalibrated'}})
    return {'id':identity,'type':'group','children':children,
        'metadata':{'optical_source_sha256':plan.source_sha256,'optical_plan_sha256':plan.plan_sha256,
            'anchors':dict(plan.anchors),'cost':dict(plan.cost),'evidence':dict(plan.evidence)}}
