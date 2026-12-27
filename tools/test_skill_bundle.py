# SPDX-License-Identifier: MIT
from hashlib import sha256
from zipfile import ZipFile
import pytest
from skill_bundle import MAIN, PACKAGES, bundle, files, verify


def test_portable_bundle_and_old_install(tmp_path):
    root = tmp_path/"release tree"
    names = [f"{MAIN}/scripts/scientific_ppt.py", *(f"{n}/SKILL.md" for n in PACKAGES)]
    for name in names:
        (root/name).parent.mkdir(parents=True, exist_ok=True)
        (root/name).write_bytes(b"ok\r\n")
    (root/MAIN/"untracked").write_bytes(b"private")
    digest = sha256(b"ok\n").hexdigest()
    (root/"SHA256SUMS").write_text("".join(f"{digest}  {n}\n" for n in names))
    items = files(root)
    target = tmp_path/"skills.zip"
    bundle(root, target, items)
    with pytest.raises(ValueError):
        bundle(root, target, items)
    dest = tmp_path/"路径 with spaces"
    with ZipFile(target) as z:
        assert set(z.namelist()) == set(names)
        z.extractall(dest, names[:2])
        with pytest.raises(ValueError, match=PACKAGES[1]):
            verify(dest, items)
        z.extractall(dest, names[2:])
    verify(dest, items)
    (dest/names[0]).write_bytes(b"local change")
    with pytest.raises(ValueError, match="Changed file"):
        verify(dest, items)
    with pytest.raises(ValueError):
        bundle(dest, tmp_path/"bad.zip", items)
    assert not (tmp_path/"bad.zip").exists()


def test_installed_entry_names_and_shared_runner():
    import re
    from skill_bundle import ROOT

    labels = set()
    for name in PACKAGES:
        folder = ROOT / name
        skill = (folder / "SKILL.md").read_text(encoding="utf8")
        front = skill.split("---", 2)[1]
        assert re.search(r"^name: " + re.escape(name) + r"$", front, re.M)
        metadata = (folder / "agents/openai.yaml").read_text(encoding="utf8")
        assert "allow_implicit_invocation: true" in metadata
        labels.add(re.search(r'^  display_name: "([^"]+)"$', metadata, re.M)[1])
        assert "scripts/scientific_ppt.py" in skill
        if name != MAIN:
            assert f'default_prompt: "${name} ' in metadata
            assert f"../{MAIN}/SKILL.md" in skill
            assert not (folder / "scripts").exists()
    assert len(labels) == len(PACKAGES)


def test_packaged_guides_resolve_their_relative_markdown_file_links():
    """Check ordinary inline file links against installed siblings, not the repository."""
    from pathlib import PurePosixPath
    import posixpath
    import re
    from urllib.parse import unquote, urlsplit
    from skill_bundle import ROOT

    manifest = files(ROOT)
    directories = {str(parent) for name in manifest for parent in PurePosixPath(name).parents}
    broken = []
    for name in sorted(manifest):
        if not name.lower().endswith(".md"):
            continue
        text = (ROOT/name).read_text(encoding="utf8")
        text = re.sub(r"^`{3}[^\n]*\n.*?^`{3}\s*$|^~{3}[^\n]*\n.*?^~{3}\s*$", "", text,
                      flags=re.M | re.S)
        for match in re.finditer(r"\]\(([^\s()<>`]*)\)", text):
            url = urlsplit(match.group(1))
            if url.scheme or url.netloc or not url.path:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path)))
            if target not in manifest and target not in directories:
                broken.append((name, match.group(1)))
    assert not broken, broken
