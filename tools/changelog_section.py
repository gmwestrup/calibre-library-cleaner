#!/usr/bin/env python3
"""Print one version's section of CHANGELOG.md (used for release notes).

    python tools/changelog_section.py 1.2.0

Prints the text under "## [1.2.0] - date" up to the next "## [" heading.
Exits with status 1 if the section is missing or empty.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def section(version, text):
    m = re.search(r"^## \[" + re.escape(version) + r"\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)",
                  text, re.S | re.M)
    return m.group(1).strip() if m else ""


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: python tools/changelog_section.py X.Y.Z")
    version = argv[1].lstrip("v")
    body = section(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    if not body:
        sys.stderr.write(f"CHANGELOG.md has no section for [{version}]\n")
        return 1
    print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
