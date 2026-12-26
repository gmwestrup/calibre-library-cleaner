#!/usr/bin/env python3
"""Bump the version everywhere and roll the changelog.

    python tools/bump_version.py 1.3.0

Updates: docker/core.py, windows/core.py (the `__version__` line), the
version badge in README.md, and CHANGELOG.md (moves the notes under
"## [Unreleased]" into a new dated "## [1.3.0]" section and fixes the
compare links at the bottom).

Then review, commit and push to main - the Release workflow does the rest.
"""
import datetime
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/gmwestrup/calibre-library-cleaner"


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def write(p, text):
    (ROOT / p).write_bytes(text.encode("utf-8"))


def bump_changelog(text, new, today):
    if re.search(r"^## \[" + re.escape(new) + r"\]", text, re.M):
        sys.exit(f"CHANGELOG.md already has a section for [{new}]")
    m = re.search(r"^## \[Unreleased\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", text, re.S | re.M)
    if not m:
        sys.exit("CHANGELOG.md has no '## [Unreleased]' section")
    notes = m.group(1).strip()
    if not notes:
        sys.exit("Nothing under '## [Unreleased]' - add release notes there first.")
    prev = re.search(r"^## \[(\d+\.\d+\.\d+)\]", text[m.end():], re.M)
    prev = prev.group(1) if prev else None
    new_block = f"## [Unreleased]\n\n## [{new}] — {today}\n\n{notes}\n\n"
    text = text[:m.start()] + new_block + text[m.end():]

    # bottom links
    unrel = f"[Unreleased]: {REPO_URL}/compare/v{new}...HEAD"
    if re.search(r"^\[Unreleased\]: .*$", text, re.M):
        text = re.sub(r"^\[Unreleased\]: .*$", unrel, text, count=1, flags=re.M)
    else:
        text = text.rstrip("\n") + "\n\n" + unrel + "\n"
    new_link = (f"[{new}]: {REPO_URL}/compare/v{prev}...v{new}" if prev
                else f"[{new}]: {REPO_URL}/releases/tag/v{new}")
    text = re.sub(r"^(\[Unreleased\]: .*)$", lambda mm: mm.group(1) + "\n" + new_link,
                  text, count=1, flags=re.M)
    return text


def main(argv):
    if len(argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", argv[1]):
        sys.exit("usage: python tools/bump_version.py X.Y.Z")
    new = argv[1]
    today = datetime.date.today().isoformat()

    # validate everything first so a failure leaves nothing half-changed
    changed = {}
    for rel in ("docker/core.py", "windows/core.py"):
        s, n = re.subn(r'(?m)^__version__ = "[^"]+"', f'__version__ = "{new}"', read(rel))
        if n != 1:
            sys.exit(f"could not find __version__ in {rel}")
        changed[rel] = s
    s, n = re.subn(r"badge/version-\d+\.\d+\.\d+-", f"badge/version-{new}-", read("README.md"))
    if n < 1:
        sys.exit("could not find the version badge in README.md")
    changed["README.md"] = s
    changed["CHANGELOG.md"] = bump_changelog(read("CHANGELOG.md"), new, today)

    for rel, text in changed.items():
        write(rel, text)
        print("updated", rel)
    print(f"\nNext: review CHANGELOG.md, commit, push to main. Release v{new} is built automatically.")


if __name__ == "__main__":
    main(sys.argv)
