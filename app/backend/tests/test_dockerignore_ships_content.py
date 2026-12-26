# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The image must carry the network content's Markdown (runbooks): `.dockerignore` drops
`**/*.md`, which once shipped every image with an empty runbooks/ directory, so the KB import
found nothing and investigations never saw a runbook."""
import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _excluded(path: str) -> bool:
    """Docker's rule: the last matching pattern wins; `!` re-includes."""
    out = False
    for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines():
        pat = line.strip()
        if not pat or pat.startswith("#"):
            continue
        neg = pat.startswith("!")
        pat = pat.lstrip("!")
        # ponytail: fnmatch's * crosses "/" so **/x and */x both match nested paths; enough for these patterns
        if fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, pat.replace("**/", "")):
            out = not neg
    return out


def test_runbooks_are_in_the_build_context():
    runbooks = sorted((ROOT / "app/backend/content/network/runbooks").glob("*.md"))
    assert runbooks
    for p in runbooks:
        assert not _excluded(p.relative_to(ROOT).as_posix()), p.name


def test_other_markdown_stays_out():
    assert _excluded("docs/DEPLOYMENT.md")
    assert _excluded("app/frontend/NOTES.md")
