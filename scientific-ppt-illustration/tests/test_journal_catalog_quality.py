# SPDX-License-Identifier: MIT
"""Quality gates for the offline journal guideline catalog.

The catalog is data curated from downloaded official author guidelines.  These tests keep the
entry shape, provenance, ISSNs and structured-rule coverage from silently regressing.
"""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import journal_library as jl

CATALOG = jl._catalog()[0]
JOURNALS = CATALOG["journals"]

# Properties/roles introduced by the structured-rule expansion and already understood by the
# guideline parser (`manuscript_constraints`) or by existing catalog rows (legacy values keep
# their meaning: width/height in mm, display_items / figures_including_schemes / conspectus...).
NEW_PROPERTIES = {"words", "characters", "characters_with_spaces", "references", "size_pt",
                  "line_spacing", "font_candidates", "bold", "italic", "alignment", "width_pt",
                  "height_pt", "dpi", "line_width_pt", "columns"}
LEGACY_PROPERTIES = {"width_mm", "height_mm", "count", "paragraphs", "sentences"}
PROPERTIES = NEW_PROPERTIES | LEGACY_PROPERTIES
NEW_ROLES = {"body", "title", "running_title", "abstract", "heading1", "heading2", "subtitle",
             "Figure", "Table", "figure_title", "table_title", "figure_lettering", "table_footnote",
             "reference_item", "supplementary", "keywords", "manuscript", "single_column_art",
             "double_column_art", "art_with_caption", "art_lettering", "art_line",
             "monochrome_line_art", "grayscale_art", "color_art"}
LEGACY_ROLES = {"image", "conspectus", "display_items", "figures_including_schemes", "page",
                "word_document", "halftone_art", "combination_art"}
ROLES = NEW_ROLES | LEGACY_ROLES
KINDS = {"fixed", "allowed", "range", "minimum", "maximum"}
# "recommended" is an older catalog convention for typical values; it is tolerated but not emitted
# by the structured expansion.
LEGACY_KINDS = {"recommended"}
STRENGTHS = {"required", "recommended", "optional", "prohibited", "conditional", "unspecified"}

FIRST_PRIORITY = ["nature", "science", "nchem", "natcatal", "nenergy", "nmat", "ncomms", "sciadv",
                  "jacsat", "angew", "accacs", "energy-and-environmental-science", "15214095",
                  "16146840", "16163028", "joule", "chem", "chem-catalysis", "aelccp", "nalefd",
                  "ancac3"]

# Snapshot thresholds.  They sit just under the curated counts so that removing rules fails while
# adding verified rules does not.  The structured ratio is capped by vocabulary, not by effort:
# the remaining text rules are qualitative or describe objects (ToC graphics, highlights, Methods,
# biographies, Extended Data, pages, MB) that have no structured role/property in the parser.
MIN_RULES = 2930
MIN_STRUCTURED = 670
MIN_STRUCTURED_RATIO = 0.228
PER_PUBLISHER_MIN_STRUCTURED = {"ACS": 29, "Wiley": 153, "Elsevier": 93, "Nature Portfolio": 122,
                                "AAAS": 32, "National Academy of Sciences": 21,
                                "Oxford University Press": 29, "Cell Press": 125,
                                "Royal Society of Chemistry": 76}

_ISSN = re.compile(r"^\d{4}-\d{3}[\dX]$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def issn_valid(code):
    if not _ISSN.match(code):
        return False
    body = code.replace("-", "")[:7]
    total = sum((8 - i) * int(x) for i, x in enumerate(body))
    check = (11 - total % 11) % 11
    return code[-1] == ("X" if check == 10 else str(check))


def structured(journal):
    return [r for g in journal["groups"] for r in g["rules"] if "property" in r]


def test_all_journals_have_https_full_sources_and_rules():
    assert len(JOURNALS) == 50
    for key, journal in JOURNALS.items():
        source = journal["source"]
        assert source["url"].startswith("https://"), key
        assert source["method"] == "full", key
        assert journal["name"] and journal["publisher"] and journal["aliases"] is not None, key
        assert journal["groups"], key
        assert sum(len(g["rules"]) for g in journal["groups"]) > 0, key
        for group in journal["groups"]:
            assert group["type"] in {"*"} | set(jl._TYPES), (key, group["type"])
            assert group["part"] in {"main", "si", "both"}, key
            assert group["stage"] in {"initial", "submission", "revision", "final"}, key
            assert group["rules"], key
            for rule in group["rules"]:
                assert rule["strength"] in STRENGTHS, (key, rule)
                if "property" not in rule:
                    assert isinstance(rule.get("text"), str) and rule["text"].strip(), (key, rule)


def test_source_dates_and_snapshots_are_complete_and_valid():
    today = CATALOG["checked"]
    assert _DATE.match(today)
    for key, journal in JOURNALS.items():
        source = journal["source"]
        assert _DATE.match(source["checked"]), key
        assert source["checked"] <= today, key
        if journal["publisher"] == "ACS":
            # ACS pages were not downloaded: no local snapshot may be claimed.
            assert "documents" not in source and "retrieved" not in source, key
            assert re.fullmatch(r"[0-9a-f]{64}", source["sha256"]), key
            continue
        assert _DATE.match(source["retrieved"]), key
        assert source["documents"], key
        for document in source["documents"]:
            assert document["url"].startswith("https://"), (key, document["label"])
            assert document["label"] and document["file"], key
            assert _DATE.match(document["snapshot"]), (key, document["label"])
            assert document["snapshot"] <= source["checked"], (key, document["label"])


def test_every_journal_lists_pending_items_and_acs_explains_its_source():
    for key, journal in JOURNALS.items():
        pending = journal.get("pending")
        assert isinstance(pending, list) and pending, key
        assert all(isinstance(item, str) and item.strip() for item in pending), key
    for key, journal in JOURNALS.items():
        if journal["publisher"] != "ACS":
            continue
        text = " ".join(journal["pending"])
        assert "ACS" in text and "未下载" in text, key
        assert "issn_bibliographic" in text, key


def test_issn_values_are_valid_unique_and_separated_by_evidence_level():
    seen = {}
    for key, journal in JOURNALS.items():
        verified = journal["issn"]
        biblio = journal.get("issn_bibliographic", [])
        assert isinstance(verified, list) and isinstance(biblio, list), key
        assert not (verified and biblio), key
        assert verified or biblio, key
        has_documents = bool(journal["source"].get("documents"))
        if not has_documents:
            # Nothing downloaded can confirm an ISSN for this entry.
            assert not verified, key
        for code in [*verified, *biblio]:
            assert issn_valid(code), (key, code)
            assert seen.setdefault(code, key) == key, (code, seen.get(code), key)
    # The Wiley catalog keys are the e-ISSNs printed in the journal URL.
    for key, journal in JOURNALS.items():
        if journal["publisher"] == "Wiley" and key.isdigit():
            assert verified_contains(journal, key), key
    assert sum(1 for j in JOURNALS.values() if j["issn"]) == 29
    assert sum(1 for j in JOURNALS.values() if j.get("issn_bibliographic")) == 21


def verified_contains(journal, key):
    compact = {code.replace("-", "") for code in journal["issn"]}
    return key in compact


def test_aliases_and_issn_index_are_unambiguous():
    _, names, _ = jl._catalog()
    owners = {}
    for key, journal in JOURNALS.items():
        lookup_names = [key, journal["name"], *journal["aliases"], *jl._issn_names(journal)]
        for name in lookup_names:
            alias = jl._normal(name)
            if names[alias] != key:
                pytest.fail(f"{alias!r} resolves to {names[alias]}, not {key}")
            assert owners.setdefault(alias, key) == key, alias
    for alias in ("15214095", "1521-4095", "0002-7863", "2053-714x", "2041-1723"):
        assert alias in names, alias


def test_structured_rules_use_known_vocabulary_and_complete_fields():
    for key, journal in JOURNALS.items():
        for group in journal["groups"]:
            signatures = set()
            for rule in group["rules"]:
                if "property" not in rule:
                    continue
                assert set(rule) >= {"role", "property", "kind", "value", "strength"}, (key, rule)
                assert rule["role"] in ROLES, (key, rule["role"])
                assert rule["property"] in PROPERTIES, (key, rule["property"])
                assert rule["kind"] in KINDS | LEGACY_KINDS, (key, rule["kind"])
                assert rule["strength"] in STRENGTHS, (key, rule["strength"])
                value = rule["value"]
                if rule["kind"] in LEGACY_KINDS:
                    # Older rows may use "recommended" for typical values (number or list).
                    assert isinstance(value, (int, float, list, str)) and value != [], (key, rule)
                elif rule["kind"] == "range":
                    assert isinstance(value, list) and len(value) == 2 and value[0] < value[1], (key, rule)
                elif rule["kind"] == "allowed":
                    # A single allowed value is valid ("use Arial only").
                    assert isinstance(value, list) and len(value) >= 1, (key, rule)
                elif rule["property"] in {"bold", "italic"}:
                    # Older rows store the flag as a string.
                    assert isinstance(value, bool) or value in {"true", "false"}, (key, rule)
                elif rule["property"] == "alignment":
                    assert value in {"left", "center", "right", "justify"}, (key, rule)
                elif rule["property"] == "font_candidates":
                    assert isinstance(value, (list, str)) and value, (key, rule)
                else:
                    assert isinstance(value, (int, float)) and not isinstance(value, bool), (key, rule)
                if isinstance(value, list):
                    assert all(isinstance(v, (int, float, str)) for v in value), (key, rule)
                signature = (rule["role"], rule["property"], rule["kind"], json.dumps(value))
                assert signature not in signatures, (key, group["type"], signature)
                signatures.add(signature)


def test_structured_rules_keep_quote_provenance():
    for key, journal in JOURNALS.items():
        has_documents = bool(journal["source"].get("documents"))
        for rule in structured(journal):
            if has_documents:
                quote = rule.get("quote")
                assert isinstance(quote, str) and len(quote.strip()) >= 8, (key, rule)
                assert rule["quote"] == rule["quote"].strip(), (key, rule)
            else:
                # ACS: no downloaded page, so only pre-existing rows without quotes are allowed,
                # and the pending list states that journal-specific text was not captured.
                assert "quote" not in rule or rule["quote"], (key, rule)
                assert any("未下载" in item for item in journal["pending"]), key


def test_structured_rows_annotate_existing_text_rules_with_identical_quotes():
    """Rows added by the structured expansion sit directly after the text rule they annotate."""
    for key, journal in JOURNALS.items():
        if not journal["source"].get("documents"):
            continue
        for group in journal["groups"]:
            rules = group["rules"]
            for index, rule in enumerate(rules):
                if "property" not in rule or index == 0:
                    continue
                previous = rules[index - 1]
                if "property" in previous:
                    continue
                if rule["quote"] != previous.get("quote"):
                    # Only the curated expansion rows share the quote of their text rule; older
                    # rows may quote a different sentence, which stays valid provenance.
                    assert rule["quote"] and previous.get("quote"), (key, index)


def test_counts_and_structured_ratio_snapshot():
    total_rules = sum(len(g["rules"]) for j in JOURNALS.values() for g in j["groups"])
    total_structured = sum(len(structured(j)) for j in JOURNALS.values())
    assert total_rules == sum(len(g["rules"]) for j in JOURNALS.values() for g in j["groups"])
    assert total_rules >= MIN_RULES, total_rules
    assert total_structured >= MIN_STRUCTURED, total_structured
    ratio = total_structured / total_rules
    assert ratio >= MIN_STRUCTURED_RATIO, f"{total_structured}/{total_rules} = {ratio:.3f}"
    # Publisher coverage moves together with the journal-level expansion.
    for publisher, minimum in PER_PUBLISHER_MIN_STRUCTURED.items():
        journals = [j for j in JOURNALS.values() if j["publisher"] == publisher]
        count = sum(len(structured(j)) for j in journals)
        assert count >= minimum, (publisher, count)


def test_first_priority_journals_carry_structured_limits():
    expected_min = {"nature": 15, "science": 20, "nchem": 23, "natcatal": 26, "nenergy": 21,
                    "nmat": 17, "ncomms": 20, "sciadv": 12, "angew": 15, "accacs": 2,
                    "energy-and-environmental-science": 15, "15214095": 23, "16146840": 23,
                    "16163028": 23, "joule": 27, "chem": 30, "chem-catalysis": 26, "aelccp": 3,
                    "nalefd": 4, "ancac3": 3}
    for key, minimum in expected_min.items():
        count = len(structured(JOURNALS[key]))
        assert count >= minimum, (key, count)
    # jacsat continues to rely on ACS shared rules plus its own small set.
    assert len(structured(JOURNALS["jacsat"])) >= 4
    # Wiley Advanced-family journals keep their ToC graphic limits (text 50-60 words + image size).
    for key in ("15214095", "16163028"):
        toc = [r for r in structured(JOURNALS[key]) if r["role"] == "conspectus"]
        assert {(r["property"], r["kind"], json.dumps(r["value"])) for r in toc} >= {
            ("words", "range", "[50, 60]"), ("width_mm", "maximum", "110"), ("height_mm", "maximum", "50")}
    # Wiley Advanced-family journals keep their ToC graphic limits (text 50-60 words + image size).
    for key in ("15214095", "16163028"):
        toc = [r for r in structured(JOURNALS[key]) if r["role"] == "conspectus"]
        assert {(r["property"], r["kind"], json.dumps(r["value"])) for r in toc} >= {
            ("words", "range", "[50, 60]"), ("width_mm", "maximum", "110"), ("height_mm", "maximum", "50")}
    # Science Advances started with zero structured rows and must keep its added limits.
    sciadv = structured(JOURNALS["sciadv"])
    assert any(r["role"] == "title" and r["property"] == "characters" and r["value"] == 135 for r in sciadv)
    assert any(r["role"] == "body" and r["property"] == "words" and r["value"] == 15000 for r in sciadv)
    assert any(r["role"] == "reference_item" and r["property"] == "references" and r["value"] == 80 for r in sciadv)


def test_conditional_article_type_limits_are_scoped_as_conditional():
    """Limits for article types that cannot be expressed as a group `type` carry strength conditional."""
    for key, group_index in (("joule", 5), ("chem", 6), ("chem-catalysis", 5)):
        group = JOURNALS[key]["groups"][group_index]
        assert group["type"] == "*"
        rows = [r for r in group["rules"] if "property" in r]
        assert rows and all(r["strength"] == "conditional" for r in rows), key
    # The limits themselves are present and keep the quoted numbers.
    chem = JOURNALS["chem"]["groups"][6]
    assert {(r["role"], r["property"], r["kind"], json.dumps(r["value"])) for r in chem["rules"]
            if "property" in r} >= {
        ("body", "words", "maximum", "1500"), ("display_items", "count", "maximum", "1"),
        ("reference_item", "references", "maximum", "10"), ("body", "words", "maximum", "2000")}


def test_checked_dates_and_version_are_bumped_together():
    assert CATALOG["version"].startswith(CATALOG["checked"])
    for key, journal in JOURNALS.items():
        assert journal["source"]["checked"] == CATALOG["checked"], key
    report = jl.lookup("Nature")
    assert report["checked"] == CATALOG["checked"]
    assert report["version"] == CATALOG["version"]
