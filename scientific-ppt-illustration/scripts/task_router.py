# SPDX-License-Identifier: MIT
"""Fast main entry router for Scientific PPT Illustration tasks."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_capabilities import _summary, query, read_catalog, route_task  # noqa: E402


def route(text: str) -> dict:
    result = route_task(text)
    result['query'] = text
    if result['route'] in {'scientific_ppt_illustration', 'reference_figure_reconstruction'}:
        matches = query(read_catalog(), text=text)
        result['matches'] = []
        for row in matches[:8]:
            match = _summary(row, text.casefold().split())
            if not match.get("entry"):
                command = match.get("command", "").split()
                if len(command) > 1 and command[1].endswith(".py"):
                    match["entry"] = command[1]
                elif match.get("implementation"):
                    match["entry"] = match["implementation"][0]
            result["matches"].append({key: match[key] for key in (
                "id", "name", "entry", "command", "doc", "implementation_status"
            ) if key in match})
    else:
        result['matches'] = []
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', help='natural-language scientific drawing request')
    args = parser.parse_args(argv)
    print(json.dumps(route(args.request), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
