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
