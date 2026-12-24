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


def extract(raw, suffix):
    if raw.startswith(b"%PDF-"):
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            return "\n".join(page.get_text() for page in pdf)
    if suffix == ".docx":
        from io import BytesIO

        from docx import Document

        doc = Document(BytesIO(raw))
        return "\n".join(
            [p.text for p in doc.paragraphs]
            + [
                " ".join(c.text for c in row.cells)
                for t in doc.tables
                for row in t.rows
            ]
        )
    if suffix in {".txt", ".md"}:
        return raw.decode("utf-8-sig")
    root = html.fromstring(raw.decode("utf-8", "replace"))
    for n in root.xpath("//script|//style|//nav|//footer|//noscript"):
        n.drop_tree()
    return "\n".join(
        " ".join(n.text_content().split())
        for n in root.xpath("//p|//li[not(.//p)]|//tr[not(.//p)]|//h2|//h3")
    )


def parse(text):
    evidence, review, candidates = [], [], {}
    for line in dict.fromkeys(
        re.split(r"[\r\n]+|(?<=[。；])|(?<=\.)\s+(?=[A-Z])", text)
    ):
        line = " ".join(line.split())
        if not line or len(line) > 1500:
            continue
        fields = {}
        fonts = re.findall(
            r"\b(?:Times New Roman|Times|Calibri|Arial|Helvetica|Cambria|Georgia|Verdana|Garamond|Courier New|Symbol)\b|宋体|黑体|仿宋",
            line,
            re.IGNORECASE,
        )
        if any(f.casefold() == "symbol" for f in fonts):
            review.append(line)
            continue
        if fonts and (
            all(f.casefold() != "times" for f in fonts)
            or re.search(r"\bfont|typeface|正文|字体", line, re.IGNORECASE)
        ):
            fields["font_candidates"] = [list(dict.fromkeys(fonts))]
        sizes = re.findall(
            r"(?<![\d.])(\d{1,2}(?:\.5)?)\s*[- ]?(?:pt\b|points?\b|磅)",
            line,
            re.IGNORECASE,
        )
        if sizes:
            fields["size_pt"] = [float(v) for v in sizes if 5 <= float(v) <= 48]
        spacing = [
            v
            for pat, v in (
                (r"double[- ]spac|double line spacing|双倍行距", 2),
                (r"1\.5\s*(?:倍|lines?|spacing|or double)", 1.5),
                (r"single[- ]spac|单倍行距", 1),
            )
            if re.search(pat, line, re.IGNORECASE)
        ]
        if spacing:
            fields["line_spacing"] = spacing
        if not fields:
            continue
        if re.search(
            r"\b(?:not|never|if|unless|except|may|optional|preferably|can)\b|recommend|suggest|"
            r"avoid|at least|minimum|maximum|between|e\.g\.|不得|至少|不超过|不可|例如|建议|不宜|可选|禁止|"
            r"不使用|不要|若|推荐|无需|不要求|至多|一般|可用|可使用|可采用|或|"
            r"\d\s*[-–~至]\s*\d|artwork|axis|illustration|figure lettering|脚注|图内|图中|坐标轴",
            line,
            re.IGNORECASE,
        ):
            review.append(line)
            continue
        roles = [
            r
            for pat, r in (
                ("abstract|摘要", "abstract"),
                ("figure caption|图注", "Figure"),
                ("table caption|表题", "Table"),
                ("title|标题", "title"),
                ("headings?|章标题", "heading1"),
                ("references|参考文献", "reference_item"),
                ("body text|正文|main text", "body"),
            )
            if re.search(pat, line, re.IGNORECASE)
        ]
        if (
            len(roles) > 1
            or len(set(fonts)) > 1
            or (
                not roles
                and (
                    re.search(
                        "figure|table|legend|footnote|表格|图例", line, re.IGNORECASE
                    )
                    or not re.search(
                        r"manuscript|document|text|font|spacing|spaced|全文|字体|行距",
                        line,
                        re.IGNORECASE,
                    )
                )
            )
        ):
            review.append(line)
            continue
        role = roles[0] if roles else "body"
        for key, values in fields.items():
            for value in values:
                evidence.append(
                    {"role": role, "property": key, "value": value, "quote": line}
                )
                candidates.setdefault((role, key), {})[str(value)] = value
    rules = {}
    for (role, key), choices in candidates.items():
        if len(choices) == 1:
            rules.setdefault(role, {})[key] = next(iter(choices.values()))
        else:
            review.append(
                {"role": role, "conflict": key, "options": list(choices.values())}
            )
    return rules, evidence, review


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
        "usable": bool(roles),
    }
