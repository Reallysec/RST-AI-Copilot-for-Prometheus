#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Put the SPDX license and copyright lines on our source files.

    python3 scripts/spdx.py           # add the missing ones
    python3 scripts/spdx.py --check   # list them and exit 1 (CI)

The open source core is AGPL-3.0-only; the Enterprise modules (backend/ee and its
tests) are LicenseRef-Reallysec-Commercial (LICENSE-COMMERCIAL.md). Components copied
from shadcn/ui and ReUI get no header of ours: see NOTICE.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCOPE = re.compile(r"\.(py|sh|ps1|ts|tsx|js|mjs|cjs)$")
# Third-party, generated, or internal files that are never published.
SKIP = re.compile(r"^app/frontend/src/components/(ui|reui)/|\.gen\.ts$|^docs/|(^|/)sign_")
COMMERCIAL = re.compile(r"^app/backend/(tests/)?ee/")


def header(path: str) -> str:
    c = "#" if path.endswith((".py", ".sh", ".ps1")) else "//"
    lic = "LicenseRef-Reallysec-Commercial" if COMMERCIAL.search(path) else "AGPL-3.0-only"
    return (f"{c} SPDX-License-Identifier: {lic}\n"
            f"{c} SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.\n")


def with_header(path: str, text: str) -> str | None:
    """The text with its header, or None when it has the right one already. A file
    moved between core and ee/ gets its license line replaced."""
    eol = "\r\n" if "\r\n" in text else "\n"
    want = header(path).replace("\n", eol)
    if want in text[:600]:
        return None
    text = re.sub(r"^(#|//) SPDX-(License-Identifier|FileCopyrightText):.*\r?\n", "", text, count=2, flags=re.M)
    at = text.index("\n") + 1 if text.startswith("#!") else 0  # the shebang stays first
    return text[:at] + want + text[at:]


def main() -> None:
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        sys.exit(__doc__)
    ls = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    missing = []
    for f in ls.stdout.decode("utf-8").split("\0"):
        if not SCOPE.search(f) or SKIP.search(f) or not (ROOT / f).is_file():
            continue
        raw = (ROOT / f).read_bytes()
        if not raw.strip():  # empty __init__.py
            continue
        new = with_header(f, raw.decode("utf-8"))
        if new is None:
            continue
        missing.append(f)
        if not check:
            (ROOT / f).write_bytes(new.encode("utf-8"))
    if check and missing:
        sys.exit("\n  ".join(["spdx: run python3 scripts/spdx.py; wrong or missing header in:", *missing]))
    print("spdx: every source file has its header" if check else f"spdx: {len(missing)} file(s) updated")


if __name__ == "__main__":
    main()
