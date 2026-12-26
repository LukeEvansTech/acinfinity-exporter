"""The image name in the documents and workflows is spelled one way."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The account name with one "e" too many, in two parts: this file must pass too.
TYPO = b"lukeee" + b"vanstech"


def test_no_tracked_file_misspells_the_registry_namespace():
    """A pull command with the misspelled name does not find the image."""
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    paths = [ROOT / name.decode() for name in listed.split(b"\0") if name]
    wrong = [
        str(p.relative_to(ROOT))
        for p in paths
        if p.is_file() and TYPO in p.read_bytes().lower()
    ]

    assert not wrong
