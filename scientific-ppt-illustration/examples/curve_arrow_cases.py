# SPDX-License-Identifier: MIT
"""Caller-authored endpoint semantics and already-routed concept examples."""
from curve_arrows import ArrowPort, CurveArrowSpec
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle, RouteResult


def _route(route_id, source_id, target_id, points, terminal, exempt):
    from math import hypot
    length = sum(hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(points, points[1:]))
    return RouteResult(route_id, source_id, target_id, tuple(points), length,
                       max(0, len(points)-2), None, len(points), 0, 0, 0.0, (),
                       terminal, exempt, "placed")


def build_cases():
    """Each case spells out chemistry/device/network endpoints and targets.

    The point arrays represent routes already produced and accepted by a
    RouteResult-producing router. The endpoint directions and target obstacle
    IDs are authored separately; no reaction/network semantics are inferred.
    """
    reaction_blockers = (
        NamedObstacle("catalyst-bed", PolygonRegion(((78,145),(105,145),(105,185),(78,185)))),
        NamedObstacle("product-port", PolygonRegion(((159,148),(176,148),(176,162),(159,162)))),
    )
    reaction_points = ((30,155),(70,132),(110,132),(150,155))
    reaction_terminal = ((150,155),(160,155))
    reaction = CurveArrowSpec(
        _route("reaction-interface-arc", "reactant-port", "product-port", reaction_points,
               reaction_terminal, "product-port"),
        ArrowPort(reaction_points[0], (40,-23)), ArrowPort(reaction_terminal[1], (1,0), "product-port"),
        reaction_blockers, width=1.6, head_length=7, head_width=7.5, clearance=3.5,
        smoothing=3, curve_tolerance=.02, ink="B55834")

    flow_blockers = (
        NamedObstacle("device-housing", PolygonRegion(((60,115),(95,115),(95,155),(60,155)))),
        NamedObstacle("outlet-port", PolygonRegion(((131,118),(148,118),(148,132),(131,132)))),
    )
    flow_points = ((25,125),(62,100),(92,100),(122,125))
    flow_terminal = ((122,125),(132,125))
    device_flow = CurveArrowSpec(
        _route("device-flowline", "inlet-channel", "outlet-port", flow_points,
               flow_terminal, "outlet-port"),
        ArrowPort(flow_points[0], (37,-25)), ArrowPort(flow_terminal[1], (1,0), "outlet-port"),
        flow_blockers, width=1.8, head_length=7.5, head_width=7, clearance=3,
        smoothing=3.2, curve_tolerance=.02, ink="327E9B")

    network_blockers = (
        NamedObstacle("lower-component", PolygonRegion(((75,65),(96,65),(96,86),(75,86)))),
        NamedObstacle("node-B", PolygonRegion(((149,48),(166,48),(166,62),(149,62)))),
    )
    network_points = ((25,55),(60,55),(60,23),(110,23),(110,55),(140,55))
    network_terminal = ((140,55),(150,55))
    network = CurveArrowSpec(
        _route("network-edge-a-to-b", "node-A", "node-B", network_points,
               network_terminal, "node-B"),
        ArrowPort(network_points[0], (1,0)), ArrowPort(network_terminal[1], (1,0), "node-B"),
        network_blockers, width=1.4, head_length=7, head_width=6.5, clearance=4,
        smoothing=3, curve_tolerance=.025, ink="527D4D")

    return (
        {"family":"reaction-arc","title":"Reaction interface arc",
         "description":"Caller-directed arc over a catalyst bed to product port",
         "spec":reaction,"context":{"source_name":"Reactant port","target_name":"Product port",
             "source_box":(12,145,35,20),"target_box":(159,148,17,14),
             "blocker_name":"Catalyst bed","blocker_box":(78,145,27,40)}},
        {"family":"device-flowline","title":"Device flowline","description":"Curved flow arrow around a device housing",
         "spec":device_flow,"context":{"source_name":"Inlet channel","target_name":"Outlet port",
             "source_box":(12,115,24,20),"target_box":(131,118,17,14),
             "blocker_name":"Device housing","blocker_box":(60,115,35,40)}},
        {"family":"network-connection","title":"Network connection","description":"C1 routed connection from node A to node B",
         "spec":network,"context":{"source_name":"Node A","target_name":"Node B",
             "source_box":(14,48,18,14),"target_box":(149,48,17,14),
             "blocker_name":"Lower component","blocker_box":(75,65,21,21)}},
    )
