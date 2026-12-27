# SPDX-License-Identifier: MIT
"""Turn explicit author instructions into evidence-backed, reusable Word rules."""

import hashlib
import ipaddress
import json
import re
import socket
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from lxml import html
from manuscript_constraints import context_line, parse

LIMIT = 12_000_000
GUIDE = re.compile(
    r"submission guidelines|author guidelines|instructions (?:to|for) authors|"
    r"guide for authors|manuscript preparation|投稿指南|作者须知|投稿须知",
    re.IGNORECASE,
)


def _url(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.username
        or p.password
        or not p.hostname
        or p.port not in (None, 443)
    ):
        raise ValueError("Expected a public HTTPS publisher address")
    if any(
        not ipaddress.ip_address(a[4][0]).is_global
        for a in socket.getaddrinfo(p.hostname, 443)
    ):
        raise ValueError("Not a public address")
    return url


def fetch(url):
    import requests

    for _ in range(5):
        with requests.get(
            _url(url),
            allow_redirects=False,
            stream=True,
            timeout=(6, 15),
            headers={"User-Agent": "ScientificPPT/1.0 (guideline retrieval)"},
        ) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["Location"])
                continue
            r.raise_for_status()
            data = bytearray()
            for block in r.iter_content(65536):
                data.extend(block)
                if len(data) > LIMIT:
                    raise ValueError("Guideline exceeds size limit")
            return url, bytes(data)
    raise ValueError("Too many redirects")


def discover(name):
    """Use exact OpenAlex source name or ISSN, then follow the journal's own links."""
    if name.casefold() in {"jacs", "journal of the american chemical society"}:
        return "https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat"
    _, payload = fetch(
        "https://api.openalex.org/sources?search=" + quote(name, safe="")
    )
    matches = {
        s["homepage_url"]
        for s in json.loads(payload)["results"]
        if s.get("homepage_url")
        and (
            name.casefold() == s["display_name"].casefold()
            or name in (s.get("issn") or [])
        )
    }
    if len(matches) != 1:
        raise ValueError(
            "Journal not unique. Use a publisher guide URL or a local guide."
        )
    home, raw = fetch(matches.pop().replace("http://", "https://", 1))
    page = html.fromstring(raw.decode("utf-8", "replace"))
    links = {
        urljoin(home, a.get("href")).split("#")[0]
        for a in page.xpath("//a[@href]")
        if GUIDE.search(" ".join(a.text_content().split()))
    }
    if len(links) != 1:
        raise ValueError(
            f"Review author guide candidates for {home}: {sorted(links)[:10]}"
        )
    link = links.pop()
    return "https://" + link[7:] if link.startswith("http://") else link


def _table_lines(rows, heading):
    if not rows:
        return
    headers = rows[0]
    for idx, row in enumerate(rows):
        if idx and len(headers) == len(row) and len(row) > 1:
            for column, cell in zip(headers[1:], row[1:]):
                yield context_line(heading, context_line(row[0], context_line(column, cell)))
        else:
            yield context_line(heading, " ".join(row))


def extract(raw, suffix):
    lines, heading = [], ""
    if raw.startswith(b"%PDF-"):
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            return "\n".join(" ".join(block[4].split()) for page in pdf
                             for block in page.get_text("blocks", sort=True) if block[6] == 0)
    if suffix == ".docx":
        from io import BytesIO

        from docx import Document
        from docx.table import Table

        doc = Document(BytesIO(raw))
        for item in doc.iter_inner_content():
            if isinstance(item, Table):
                lines.extend(_table_lines([[c.text for c in r.cells] for r in item.rows], heading))
                continue
            if (item.style.name or "").casefold().startswith(("heading", "标题")):
                heading = item.text
            lines.append(context_line(heading, item.text))
        return "\n".join(lines)
    if suffix in {".txt", ".md"}:
        return raw.decode("utf-8-sig")
    root = html.fromstring(raw.decode("utf-8", "replace"))
    for n in root.xpath("//script|//style|//nav|//footer|//noscript"):
        n.drop_tree()
    for n in root.xpath("//p|//li[not(.//p)]|//table|//h1|//h2|//h3|//h4|//h5|//h6"):
        if n.xpath("ancestor::table"):
            continue
        if n.tag == "table":
            rows = [[" ".join(c.text_content().split()) for c in row.xpath("./th|./td")]
                    for row in n.xpath(".//tr")]
            lines.extend(_table_lines(rows, heading))
            continue
        line = " ".join(n.text_content().split())
        if n.tag.startswith("h"):
            heading = line
        lines.append(context_line(heading, line))
    return "\n".join(lines)


def generate(source, output):
    source, output = Path(source), Path(output)
    if output.suffix.lower() != ".json" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new JSON profile")
    raw = source.read_bytes()
    name, origin, suffix = source.stem, source.name, source.suffix.lower()
    if suffix == ".json":
        cfg = json.loads(raw.decode("utf-8-sig"))
        name = cfg["journal"].strip()
        if not name:
            raise ValueError("Expected a journal title")
        if cfg.get("library") is True:
            from journal_library import library_spec

            spec = library_spec(
                name, exact_name=True,
                stage=cfg.get("stage"),
                part=cfg.get("part"),
                article_type=cfg.get("article_type"),
                template=cfg.get("template"),
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf8") as f:
                json.dump(spec, f, indent=2, ensure_ascii=False)
            provenance = spec["provenance"]
            return {
                "roles": {},
                "pending": provenance.get("pending", []),
                "source": provenance.get("url"),
                "rules": len(spec["constraints"]),
                "policies": len(spec["policies"]),
                "checked": provenance.get("checked"),
                "offline": True,
                "review_required": True,
                "usable": bool(spec["constraints"]),
            }
        origin = cfg.get("url")
        if "text" in cfg:
            raw, suffix = cfg["text"].encode(), ".txt"
        else:
            origin, raw = fetch(origin or discover(name))
            suffix = Path(urlsplit(origin).path).suffix.lower()
    if len(raw) > LIMIT:
        raise ValueError("Guideline exceeds size limit")
    roles, evidence, review = parse(extract(raw, suffix))
    result = {
        "schema": "scientific-manuscript-spec-v1",
        "name": name,
        "roles": roles,
        "constraints": [{k: v for k, v in row.items() if k != "quote"} for row in evidence],
        "provenance": {
            "source": origin,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "retrieved": datetime.now(UTC).isoformat(),
            "evidence": evidence,
            "review": review,
            "review_required": True,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return {
        "roles": roles,
        "pending": review,
        "source": origin,
        "review_required": True,
        "usable": any(r["strength"] in {"required", "recommended", "prohibited"}
                      and r["kind"] != "unspecified" and not r.get("conflict") for r in evidence),
    }
