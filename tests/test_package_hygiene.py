"""2.1.1 packaging hygiene (tools/verify_package.py): development and internal documents, environment files, personal contact data and
private paths must never ship in the plugin ZIP, while the company contact, licences and attribution do. Built from synthetic ZIPs."""
import io
import os
import sys
import zipfile
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import verify_package as V  # noqa: E402


def run(tmp_path, files):
    p = tmp_path / "velorona-test.zip"
    base = {"velorona/metadata.txt": "[general]\nname=Velorona\nversion=0.0.0\nemail=map@velorona.ai\n", "velorona/requirements.txt": ""}
    with zipfile.ZipFile(p, "w") as z:
        for name, text in {**base, **files}.items():
            z.writestr(name, text)
    out = io.StringIO()
    with redirect_stdout(out):
        V.main(str(p))
    return [line.strip() for line in out.getvalue().splitlines() if "PROBLEM" in line]


def test_development_files_internal_docs_and_env_files_are_refused(tmp_path):
    files = {n: "x" for n in sorted(V.DEV_FILES)}
    files.update({"velorona/config/.env": "A=1", "velorona/local.dev.vars": "A=1", "velorona/x.pypirc": "x"})
    probs = run(tmp_path, files)
    for n in V.DEV_FILES:
        assert any(f"development or internal document shipped: {n}" in p for p in probs), n
    assert sum("environment or credential file shipped" in p for p in probs) == 3


def test_contact_data_only_the_company_address_may_ship(tmp_path):
    probs = run(tmp_path, {"velorona/metadata.txt": "email=someone.personal@gmail.com\n", "velorona/data/s.json": '{"owner":"op@example.org","x":"[email removed]"}',
                           "velorona/core/messages.json": '{"contact":"map@velorona.ai"}',
                           "velorona/_vendor/pkg-1.0.dist-info/METADATA": "Author-email: author@example.com"})
    found = [p for p in probs if "e-mail address in" in p]
    assert any("velorona/metadata.txt: so***@gmail.com" in p for p in found)
    assert any("velorona/data/s.json: op***@example.org" in p for p in found)
    assert not any("messages.json" in p or "_vendor" in p for p in found), found
    assert not any("someone.personal" in p for p in probs), "the address itself is never printed"


def test_private_paths_are_refused(tmp_path):
    probs = run(tmp_path, {"velorona/core/a.py": "# see _private/audit/NOTE.md\n", "velorona/core/b.py": "# /Users/someone/x\n"})
    assert sum("local path or private URL" in p for p in probs) == 2


def test_the_source_tree_ships_none_of_it():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    meta = open(os.path.join(root, "metadata.txt"), encoding="utf-8").read()
    assert "email=map@velorona.ai" in meta and "@gmail.com" not in meta
    pkg = open(os.path.join(root, "tools", "package.sh"), encoding="utf-8").read()
    for n in V.DEV_FILES:
        assert f"--exclude='{n.split('/', 1)[1]}'" in pkg or n.endswith("SESSION_HANDOFF.md"), n
    for keep in ("LICENSE", "LICENSE-GPL-3.0.txt", "THIRD_PARTY_LICENSES", "PATCHES.md"):
        assert f"--exclude='{keep}'" not in pkg
    snap = open(os.path.join(root, "data", "satnogs_snapshot.json"), encoding="utf-8").read()
    assert not V.EMAIL.search(snap) and '"modifications":' in snap
