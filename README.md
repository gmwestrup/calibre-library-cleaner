<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="Calibre Library Cleaner" width="520">
  </picture>
</p>

<p align="center">
<img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg">
<img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-blue.svg">
<img alt="Status: stable" src="https://img.shields.io/badge/status-stable-2e6f6c.svg">
<img alt="Docker ready" src="https://img.shields.io/badge/docker-ready-2496ED.svg">
<img alt="Windows" src="https://img.shields.io/badge/windows-exe-0078D6.svg">
<img alt="Version 1.2.0" src="https://img.shields.io/badge/version-1.2.0-2e6f6c.svg">
<a href="https://github.com/gmwestrup/calibre-library-cleaner/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/gmwestrup/calibre-library-cleaner/actions/workflows/ci.yml/badge.svg"></a>
</p>

Scans a messy ebook (and audiobook) tree, resolves each book's metadata, dedupes
by SHA-256, merges author-name variants, and **copies** everything into a clean
`Author/Series/NN - Title/` tree with a Calibre-compatible `metadata.opf` next to
every book. Your originals are only ever read.

Built for cleaning very large libraries (100,000+ files) before importing them into
[Calibre](https://calibre-ebook.com/) or
[Audiobookshelf](https://www.audiobookshelf.org/), on a Windows PC or on a NAS
through Docker. Everything runs on your own machine.

![Workflow: messy source is scanned, sorted into verified, review, duplicate and quarantine groups, reviewed in the browser, then staged as a clean tree.](assets/workflow.svg)

## Contents

- [What it does](#what-it-does)
- [Install](#install) — [Windows](#windows) · [Docker / NAS](#docker--nas)
- [Usage](#usage)
- [Safety notes](#safety-notes)
- [How the matching works](#how-the-matching-works)
- [Configuration](#configuration)
- [Development](#development)
- [Contributing, security, changelog, releasing](#contributing-security-changelog-releasing)

## What it does

![Example: the review table with an author-merge suggestion, next to the clean folder tree it produces.](assets/output-example.svg)

| Feature | What it does |
|---|---|
| Decisions database | SQLite file remembering processed hashes, your edits, and author merges. Re-runs are incremental. |
| SHA-256 dedupe | Exact duplicate files are staged once; extra copies are recorded, never deleted. |
| Format grouping | epub + mobi + pdf of the same book share **one** folder, so Calibre imports them as one book with several formats. |
| Best-copy scoring | The same book and format twice? The better copy wins; the other is recorded. |
| OPF sidecars | Calibre reads `metadata.opf` on import, so resolved title, authors, series and ISBN arrive intact. |
| Author merge groups | Variants like "S. King" / "King, Stephen" are *suggested* for one-click merge. Approved merges are permanent. |
| Quarantine | Zero-byte and corrupt files are copied to `_quarantine/` instead of crashing the run. |
| Journal | Every copy, skip and quarantine is logged source → destination. |
| Windows-safe names | Reserved names (`CON`, `NUL`, …), illegal characters and paths over 260 characters are handled. |

## Install

Pick one edition. They share the same engine and web page.

| | **Windows** | **Docker / NAS** |
|---|---|---|
| Best for | A PC, or a NAS share opened as a drive | An always-on NAS or server |
| Where you use it | A small window, then your browser at `127.0.0.1` | Your browser at `http://<nas-ip>:8721` |
| Reachable from | This PC only | Your network |

### Windows

1. Download **`CalibreLibraryCleaner-vX.Y.Z.exe`** from the
   [latest release](https://github.com/gmwestrup/calibre-library-cleaner/releases/latest)
   and double-click it. Windows SmartScreen may warn about an unrecognized app because the
   exe is not code-signed: **More info → Run anyway**.
2. Choose your **messy books** folder, the **clean output** folder and a folder for the
   decisions database, then press **Start**. Your browser opens the cleaner.
3. Settings are remembered in `%APPDATA%\CalibreLibraryCleaner`.

From source instead: install Python 3.9 or newer, download
`calibre-library-cleaner-windows-vX.Y.Z.zip` from the release, extract it and double-click
`run_windows.bat` (or run `py -m pip install -r requirements.txt` and open
`calibre_library_cleaner.pyw`). To build the exe yourself, run `build_exe.bat`.

Without a window:

```
CalibreLibraryCleaner.exe --headless --source C:\path\to\messy-books --dest C:\path\to\staged-books
```

### Docker / NAS

Download `calibre-library-cleaner-docker-vX.Y.Z.zip` from the release (or copy
`docker/docker-compose.nas.yml`). Edit the three paths under `volumes:` (and `TZ`),
then on the NAS:

```bash
sudo docker-compose -f docker-compose.nas.yml pull
sudo docker-compose -f docker-compose.nas.yml up -d
```

Open `http://<your-nas-ip>:8721`. The image is
`ghcr.io/gmwestrup/calibre-library-cleaner:latest` (or a version such as `:1.2.0`), built for
x86 and ARM. If the pull is denied, the package is still private: the owner must set it to
Public on GitHub.

To build from source instead, edit the volume paths in `docker/docker-compose.yml`, then run
`sudo docker-compose up -d --build` in the `docker` folder and open `http://<your-nas-ip>:8720`.
NAS systems often need `sudo` and the hyphenated `docker-compose`.

## Usage

1. **Scan source.** Walks the tree, hashes files, resolves metadata and builds a plan.
   Nothing is copied yet.
2. **Author merges tab.** Approve or reject suggested variant groups. Destinations update
   immediately and your decisions are remembered.
3. **Needs review tab.** Click an author, title or series cell to edit it. Approve what you
   want staged, or exclude junk. Edits are keyed to the file's hash and re-apply on every run.
4. **Stage approved books.** Copies Verified plus approved books into the output folder,
   writes the `metadata.opf` files and quarantines broken files.
5. In Calibre: **Add books → Add from directories (one book per directory)** and pick the
   output folder. Each `metadata.opf` is read on import.
6. Drop more files into the source and scan again; only new material shows up.

From the command line, the same app runs without Docker:

```bash
pip install -r docker/requirements.txt
SOURCE_DIR=/path/to/messy-books DEST_DIR=/path/to/staged-books DATA_DIR=./data \
  python docker/app.py          # then open http://localhost:8720
```

## Safety notes

- **Originals are never modified.** The only operation on your books is *copy*. Scanning is a
  dry run.
- Mount the source folder **read-only** in Docker (the compose files already do).
- The web page has **no login**. Keep it on your own PC or network and **never expose it to
  the internet**. See [SECURITY.md](SECURITY.md).
- Back up `organizer.db` (your decisions). Stop other programs that touch the same folders
  while you stage.
- Online lookup (Google Books) is **off by default**. When on, titles, authors or ISBNs of
  low-confidence books are sent to Google.

## How the matching works

- **Metadata** comes from the file itself (EPUB/MOBI tags, audio tags), the folder names and
  the file name. The most confident source wins; agreeing sources raise confidence.
- **Verified vs. Needs review.** A book is Verified when confidence is at least 0.75 and it has
  a title and a real author. Everything else waits in Needs review.
- **Author keys** ignore case, accents, commas and initial spacing, so "Tolkien, J. R. R." and
  "J.R.R. Tolkien" are the same person.
- **Merge suggestions** group names whose last names match (or are nearly identical) and whose
  first names share an initial and are alike. "John Smith" and "Jane Smith" are **not**
  suggested. You approve each group; a rejected pair stays rejected.
- **Duplicates.** Identical content (same SHA-256) is staged once. Different files of the same
  book in the same format compete on a quality score; the loser is only recorded.

## Configuration

Environment variables (Docker, or running `app.py` directly):

| Variable | Default | Purpose |
|---|---|---|
| `SOURCE_DIR` | `/source` | Messy library root. Mount read-only. |
| `DEST_DIR` | `/staged` | Where the clean tree is written. |
| `DATA_DIR` | `/data` | Holds `organizer.db`. |
| `ONLINE_LOOKUP` | `0` | `1` lets low-confidence books query Google Books. |
| `PORT` | `8720` | Web page port. |

## Development

```bash
pip install -r docker/requirements.txt
python tests/test_smoke.py
```

`docker/` and `windows/` hold the two editions; `core.py`, `app.py`, `requirements.txt` and the
icons must stay byte-identical in both (the test checks this).

## Contributing, security, changelog, releasing

- [CONTRIBUTING.md](CONTRIBUTING.md): how to help, and the rules a change must never break
- [SECURITY.md](SECURITY.md): what the tool changes and how to reduce risk
- [CHANGELOG.md](CHANGELOG.md): what changed in each version
- [RELEASING.md](RELEASING.md): how a release is made (automatic)

## License

[MIT](LICENSE) © George Westrup
