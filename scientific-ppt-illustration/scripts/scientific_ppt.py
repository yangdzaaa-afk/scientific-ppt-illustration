# SPDX-License-Identifier: MIT
"""Unified, lightweight entry point for planning a scientific figure task.

This command combines advisory routing and capability discovery in one process.
It does not import Office, Origin, VESTA, RDKit or optional 3-D backends.  The
returned plan is an aid for the agent and does not prevent using another
existing capability after reviewing the complete catalog.
"""

from __future__ import annotations

import argparse
import json

from cli_runtime import configure_utf8_output
from query_capabilities import _summary, discover, read_catalog
from task_router import route


def plan_request(request: str, *, limit: int = 8) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ValueError("request must be nonempty text")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    records = read_catalog()
    routed = route(request)
    matches = discover(records, request)
    capabilities = [_summary(row, request.casefold().split()) for row in matches[:limit]]
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": request,
        "advisory": True,
        "route": routed,
        "capabilities": capabilities,
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args(argv)
    print(json.dumps(plan_request(args.request, limit=args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
