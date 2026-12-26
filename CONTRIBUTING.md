# Contributing

Thanks for looking at this. The matching rules in Calibre Library Cleaner are
shaped by real, messy libraries, so the most valuable contribution is a real
example it gets wrong.

## The most useful thing you can do

Open a **Wrong match** issue with anonymized real names:

1. How the names looked in your source folder (rename private details but keep
   the *shape*: initials, commas, accents, suffixes, extra words).
2. What the tool suggested or produced.
3. What it should have done.

A plain-text listing is better than a screenshot because it can go straight into a
test.

## Code contributions

- The repository has two editions: `docker/` (web app for a NAS or server) and
  `windows/` (the same app plus a small desktop launcher). `core.py` is the engine,
  `app.py` is the Flask web app and its single-page UI.
- **`core.py`, `app.py`, `requirements.txt` and the icons in `assets/` must stay
  byte-identical in `docker/` and `windows/`.** Change one, then copy it to the
  other. `tests/test_smoke.py` fails if they differ.
- Run `python tests/test_smoke.py` before opening a PR (needs
  `pip install -r docker/requirements.txt`). CI runs it on Python 3.9 and 3.12 and
  on Windows.
- Python 3.9 must keep working: no `X | Y` types evaluated at runtime, no
  `match` statements.
- For any matching or naming change, add a test case, **including one that must
  NOT match or merge** (for example "John Smith" vs "Jane Smith").
- Add a line under `## [Unreleased]` in `CHANGELOG.md`.

## Hard invariants (never break these)

1. **Originals are never modified.** The only operation on a source file is copy.
   No move, rename, delete or write in the source folder.
2. **Nothing is copied until the user stages.** Scanning is a dry run.
3. **Merging is conservative.** Two different people must never be merged
   automatically; author merges are suggestions the user approves, and a rejected
   pair stays rejected.
4. **Exact duplicates are recorded, not deleted.** Losing copies go to a
   duplicates record, never to the bin.
5. **Online lookup stays off by default**, and the Windows launcher stays on
   `127.0.0.1`.
6. **Folder and file names stay valid on Windows** (reserved names, illegal
   characters, long paths).

## What NOT to send

- Anything that lets the tool change or delete source files.
- Auto-merge of authors without the user's approval, or looser matching without a
  test showing it does not merge different people.
- Telemetry, accounts or any network call that is not the optional Google Books
  lookup.
- Your real library listings with private paths, hostnames or names. Anonymize
  first.

## Questions and ideas

Open an issue. A short description of the real workflow a feature would help is
more useful than a specification.
