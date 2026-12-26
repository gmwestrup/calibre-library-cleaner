"""Print the CHANGELOG section for one version (used by the release workflow).

    python scripts/release_notes.py 1.2.0
"""
import re
import sys
from pathlib import Path

ver = sys.argv[1].lstrip("v")
text = Path(__file__).resolve().parent.parent.joinpath("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(rf"^## \[{re.escape(ver)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M)
if not m:
    sys.exit(f"CHANGELOG.md has no section for [{ver}]")
print(m.group(1).strip())
