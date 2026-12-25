# SPDX-License-Identifier: MIT
"""Offline journal catalog: identity lookup, scoping and provenance."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import journal_guidelines
import journal_library as jl


def test_lookup_by_chinese_request_and_aliases():
    report = jl.lookup("按照 JACS 的投稿要求整理这篇论文")
    assert report["id"] == "jacsat"
    assert report["article_type"] == "Article"
    assert report["stage"] == "initial" and report["part"] == "main"
    assert report["checked"] == jl._catalog()[0]["checked"]
    spacing = [
        r for r in report["rules"]
        if r.get("role") == "body" and r.get("property") == "line_spacing"
    ]
    assert spacing and spacing[0]["kind"] == "allowed"
    assert {r["scope"] for r in report["rules"]} <= {"publisher", "journal"}
    assert jl.lookup("美国化学会志")["id"] == "jacsat"
    assert jl.profile("按照 JACS 的投稿要求整理这篇论文") == "jacs_article"


@pytest.mark.parametrize(
    "text",
    ["整理这篇论文", "JACS 和 Science", "do not use JACS", "投稿指南"],
)
def test_ambiguous_or_negated_requests_do_not_guess(text):
    assert jl.lookup(text) is None


def test_scope_filters_rules_and_reports_pending():
    report = jl.lookup("JACS", article_type="Communication", part="si")
    assert report is not None
    assert report["article_type"] == "Communication" and report["part"] == "si"
    assert all(r.get("scope") != "journal" for r in report["rules"])
    assert any("没有适用" in item for item in report["pending"])
    assert jl.lookup("JACS", article_type="Review") is None or jl.lookup(
        "JACS", article_type="Review"
    )["article_type"] == "Review"
    with pytest.raises(ValueError):
        jl.lookup("JACS", stage="draft")


def test_library_spec_and_offline_generation(tmp_path):
    spec = jl.library_spec("JACS")
    assert spec["schema"] == "scientific-manuscript-spec-v1"
    assert spec["provenance"]["journal_id"] == "jacsat"
    assert spec["provenance"]["url"].startswith("https://")
    assert spec["constraints"] and spec["policies"]

    config = tmp_path / "request.json"
    config.write_text(
        json.dumps({"journal": "JACS", "library": True, "part": "main"}, ensure_ascii=False),
        encoding="utf-8",
    )
    output = tmp_path / "spec.json"
    report = journal_guidelines.generate(config, output)
    assert report["offline"] is True and report["review_required"] is True
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["name"] == "Journal of the American Chemical Society"
    assert written["provenance"]["library_version"] == jl._catalog()[0]["version"]


def test_catalog_has_unique_aliases_and_provenance():
    catalog = jl._catalog()[0]
    assert catalog["version"] and catalog["checked"]
    seen = {}
    for key, journal in catalog["journals"].items():
        assert journal["name"] and journal["publisher"]
        assert journal["source"]["url"].startswith("https://")
        assert journal["source"]["method"] in {"full", "indexed"}
        for name in (key, journal["name"], *journal["aliases"]):
            normalized = jl._normal(name)
            assert seen.setdefault(normalized, key) == key, name
        for group in journal["groups"]:
            assert group["stage"] in {"initial", "submission", "revision", "final"}
            assert group["part"] in {"main", "si", "both"}
            for rule in group["rules"]:
                assert rule["strength"] in {"required", "recommended", "optional", "prohibited", "conditional", "unspecified"}
    for publisher in catalog["publishers"].values():
        for group in publisher["groups"]:
            for rule in group["rules"]:
                assert rule["strength"] in {"required", "recommended", "optional", "prohibited", "conditional", "unspecified"}


def test_compare_reports_changed_rules():
    old = jl._catalog()[0]
    new = copy.deepcopy(old)
    new["journals"]["jacsat"]["aliases"] = ["JACS"]
    group = new["journals"]["jacsat"]["groups"][1]
    group["rules"] = group["rules"][:1]
    changes = jl.compare(old, new)
    assert "jacsat" in changes
    assert changes["jacsat"]["removed"], changes["jacsat"]
    assert changes["jacsat"]["source_changed"] is False


def test_catalog_path_is_local():
    assert Path(jl.CATALOG).exists()


def test_library_carries_structured_limits_and_new_roles():
    from manuscript_spec import load_spec

    nature = jl.library_spec("Nature")
    title = next(r for r in nature["constraints"]
                 if r["role"] == "title" and r["property"] == "characters_with_spaces")
    assert (title["kind"], title["value"], title["strength"]) == ("maximum", 75, "required")
    assert title["unit"] == "characters_with_spaces"
    assert title["source"].startswith("https://")
    # Nature's guideline only recommends body typography: no profile is authorized.
    assert jl.profile("按照 Nature 的投稿要求整理") is None
    # Requests that do not name a journal never resolve a profile.
    assert jl.profile("整理这篇论文") is None
    assert load_spec(nature)["name"] in {"Nature", "nature"}

    jacs = jl.library_spec("JACS")
    spacing = next(r for r in jacs["constraints"] if r["property"] == "line_spacing")
    assert (spacing["kind"], spacing["value"], spacing["values"]) == ("allowed", [1.5, 2], [1.5, 2])
    assert spacing["unit"] == "multiple" and spacing["source"].startswith("https://")
    assert all("text" not in row for row in jacs["constraints"])


def test_lookup_matches_hyphenated_and_compact_issn():
    report = jl.lookup("15214095")
    assert report["id"] == "15214095"
    assert report["issn"] == ["1521-4095"]
    assert report["article_type"] == "Research Article"
    assert jl.lookup("按 1521-4095 的投稿要求整理这篇论文")["id"] == "15214095"
    assert jl.lookup("Adv Mater")["id"] == "15214095"
    assert jl.lookup("按 2041-1723 整理")["id"] == "ncomms"
    assert jl.lookup("按 2053-714x 整理")["id"] == "nsr"
    # ACS journals keep bibliographic ISSNs because their pages were not downloaded.
    jacs = jl.lookup("0002-7863")
    assert jacs["id"] == "jacsat" and jacs["issn"] == ["0002-7863", "1520-5126"]
    assert jl.lookup("按 0028-0836 的格式整理")["id"] == "nature"
    assert jl.lookup("14764687")["id"] == "nature"
    # Two journals' ISSNs stay ambiguous, and a negated ISSN is ignored.
    assert jl.lookup("1521-4095 和 1613-6829") is None
    assert jl.lookup("不要按 1521-4095 整理") is None


def test_issn_index_rejects_duplicate_codes(tmp_path):
    catalog = copy.deepcopy(jl._catalog()[0])
    catalog["journals"]["nature"]["issn"] = [*catalog["journals"]["nature"]["issn"], "1521-4095"]
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="Ambiguous journal alias"):
        jl._read(path, path.stat().st_mtime_ns, path.stat().st_size)


def test_acs_entries_explain_shared_rules_and_missing_snapshots():
    for key, journal in jl._catalog()[0]["journals"].items():
        if journal["publisher"] != "ACS":
            continue
        assert journal["pending"] and any("未下载" in item for item in journal["pending"])
        assert "documents" not in journal["source"] and journal["source"]["checked"]
        report = jl.lookup(journal["name"], article_type=journal["default_type"])
        # Source caveats come first; a scope gap may follow when the default type has no group.
        assert report["pending"][:len(journal["pending"])] == journal["pending"]
        # Shared ACS figure/SI rules always reach this journal's scope; journal-specific rows
        # join them when the default type has a dedicated group.
        scopes = {r["scope"] for r in report["rules"]}
        assert report["rules"] and scopes <= {"publisher", "journal"} and "publisher" in scopes


def test_expanded_structured_limits_reach_library_spec():
    sciadv = jl.library_spec("Science Advances")
    rows = {(r["role"], r["property"], r["kind"], json.dumps(r["value"])) for r in sciadv["constraints"]}
    assert ("title", "characters", "maximum", "135") in rows
    assert ("body", "words", "maximum", "15000") in rows
    assert ("running_title", "characters", "maximum", "50") in rows
    assert all(r["source"].startswith("https://") for r in sciadv["constraints"])
    # Article-type limits stored in a shared "*" group stay conditional policies, never
    # enforceable constraints for an unrelated article type.
    joule = jl.library_spec("Joule")
    conditional = [r for r in joule["policies"] if r.get("strength") == "conditional"]
    assert any(r["role"] == "body" and r["property"] == "words" and r["value"] == 1500 for r in conditional)
    assert not any(r.get("strength") == "conditional" for r in joule["constraints"])


def test_expanded_rows_keep_strength_of_annotated_rule():
    report = jl.lookup("Advanced Materials")
    figure_rows = [r for r in report["rules"]
                   if r.get("role") == "figure_lettering" and r.get("property") == "font_candidates"]
    assert figure_rows and all(r["strength"] in {"required", "recommended"} for r in figure_rows)
    wiley = jl.library_spec("Advanced Materials")
    line = next(r for r in wiley["policies"]
                if r.get("role") == "art_line" and r.get("property") == "dpi")
    assert (line["kind"], line["value"], line["unit"]) == ("minimum", 1200, "dpi")
    assert line["quote"].endswith("at least 1200 dpi")


def test_lookup_matches_hyphenated_and_compact_issn():
    report = jl.lookup("15214095")
    assert report["id"] == "15214095"
    assert report["issn"] == ["1521-4095"]
    assert report["article_type"] == "Research Article"
    assert jl.lookup("按 1521-4095 的投稿要求整理这篇论文")["id"] == "15214095"
    assert jl.lookup("Adv Mater")["id"] == "15214095"
    assert jl.lookup("按 2041-1723 整理")["id"] == "ncomms"
    assert jl.lookup("按 2053-714x 整理")["id"] == "nsr"
    # ACS journals keep bibliographic ISSNs because their pages were not downloaded.
    jacs = jl.lookup("0002-7863")
    assert jacs["id"] == "jacsat" and jacs["issn"] == ["0002-7863", "1520-5126"]
    assert jl.lookup("按 0028-0836 的格式整理")["id"] == "nature"
    assert jl.lookup("14764687")["id"] == "nature"
    # Two journals' ISSNs stay ambiguous, and a negated ISSN is ignored.
    assert jl.lookup("1521-4095 和 1613-6829") is None
    assert jl.lookup("不要按 1521-4095 整理") is None


def test_issn_index_rejects_duplicate_codes(tmp_path):
    catalog = copy.deepcopy(jl._catalog()[0])
    catalog["journals"]["nature"]["issn"] = [*catalog["journals"]["nature"]["issn"], "1521-4095"]
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="Ambiguous journal alias"):
        jl._read(path, path.stat().st_mtime_ns, path.stat().st_size)


def test_acs_entries_explain_shared_rules_and_missing_snapshots():
    for key, journal in jl._catalog()[0]["journals"].items():
        if journal["publisher"] != "ACS":
            continue
        assert journal["pending"] and any("未下载" in item for item in journal["pending"])
        assert "documents" not in journal["source"] and journal["source"]["checked"]
        report = jl.lookup(journal["name"], article_type=journal["default_type"])
        # Source caveats come first; a scope gap may follow when the default type has no group.
        assert report["pending"][:len(journal["pending"])] == journal["pending"]
        # Shared ACS figure/SI rules always reach this journal's scope; journal-specific rows
        # join them when the default type has a dedicated group.
        scopes = {r["scope"] for r in report["rules"]}
        assert report["rules"] and scopes <= {"publisher", "journal"} and "publisher" in scopes


def test_expanded_structured_limits_reach_library_spec():
    sciadv = jl.library_spec("Science Advances")
    rows = {(r["role"], r["property"], r["kind"], json.dumps(r["value"])) for r in sciadv["constraints"]}
    assert ("title", "characters", "maximum", "135") in rows
    assert ("body", "words", "maximum", "15000") in rows
    assert ("running_title", "characters", "maximum", "50") in rows
    assert all(r["source"].startswith("https://") for r in sciadv["constraints"])
    # Article-type limits stored in a shared "*" group stay conditional policies, never
    # enforceable constraints for an unrelated article type.
    joule = jl.library_spec("Joule")
    conditional = [r for r in joule["policies"] if r.get("strength") == "conditional"]
    assert any(r["role"] == "body" and r["property"] == "words" and r["value"] == 1500 for r in conditional)
    assert not any(r.get("strength") == "conditional" for r in joule["constraints"])


def test_expanded_rows_keep_strength_of_annotated_rule():
    report = jl.lookup("Advanced Materials")
    figure_rows = [r for r in report["rules"]
                   if r.get("role") == "figure_lettering" and r.get("property") == "font_candidates"]
    assert figure_rows and all(r["strength"] in {"required", "recommended"} for r in figure_rows)
    wiley = jl.library_spec("Advanced Materials")
    line = next(r for r in wiley["policies"]
                if r.get("role") == "art_line" and r.get("property") == "dpi")
    assert (line["kind"], line["value"], line["unit"]) == ("minimum", 1200, "dpi")
    assert line["quote"].endswith("at least 1200 dpi")
