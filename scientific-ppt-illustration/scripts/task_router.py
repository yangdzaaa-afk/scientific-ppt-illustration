# SPDX-License-Identifier: MIT
"""Fast main entry router for Scientific PPT Illustration tasks."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_capabilities import query, read_catalog, route_task  # noqa: E402


def route(text: str) -> dict:
    result = route_task(text)
    result['query'] = text
    if result['route'] == 'scientific_ppt_illustration':
        matches = query(read_catalog(), text=text)
        result['matches'] = [
            {'id': row['id'], 'name': row['name'], 'entry': row.get('entry'),
             'implementation_status': row.get('implementation_status')}
            for row in matches[:8]
        ]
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
