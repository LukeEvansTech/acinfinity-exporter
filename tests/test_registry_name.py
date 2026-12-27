"""The image name in the documents and workflows is spelled one way."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The account name with one "e" too many, in two parts: this file must pass too.
TYPO = b"lukeee" + b"vanstech"


def misspellings(root):
    """Read regular files and symbolic links as stored in the index."""
    listed = subprocess.run(
        ["git", "ls-files", "--stage", "-z"], cwd=root, capture_output=True, check=True
    ).stdout
    wrong = []
    for entry in listed.split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, oid, _stage = metadata.split()
        if mode == b"160000":  # Submodule commit
            continue
        blob = subprocess.run(
            ["git", "cat-file", "blob", oid.decode("ascii")],
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout
        if TYPO in blob.lower():
            wrong.append(name.decode(errors="replace"))
    return wrong


def test_no_tracked_file_misspells_the_registry_namespace():
    """A pull command with the misspelled name does not find the image."""
    assert not misspellings(ROOT)


def test_indexed_link_text(tmp_path):
    """Check the link itself even when its target is missing or untracked."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "target").write_bytes(TYPO)
    (tmp_path / "good").symlink_to("target")
    (tmp_path / "bad").symlink_to(TYPO.decode().upper())
    subprocess.run(["git", "add", "good", "bad"], cwd=tmp_path, check=True)
    assert misspellings(tmp_path) == ["bad"]
