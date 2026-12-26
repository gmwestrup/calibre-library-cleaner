<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="Calibre Library Cleaner" width="520">
  </picture>
</p>

<p align="center">
<img alt="version" src="https://img.shields.io/badge/version-1.2.0-2e6f6c.svg">
<img alt="license" src="https://img.shields.io/badge/license-MIT-blue.svg">
<img alt="python" src="https://img.shields.io/badge/python-3.12-blue.svg">
<img alt="docker" src="https://img.shields.io/badge/deploy-docker-2496ED.svg">
<img alt="windows" src="https://img.shields.io/badge/windows-exe-0078D6.svg">
<a href="https://github.com/gmwestrup/calibre-library-cleaner/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/gmwestrup/calibre-library-cleaner/actions/workflows/ci.yml/badge.svg"></a>
<a href="https://github.com/gmwestrup/calibre-library-cleaner/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/gmwestrup/calibre-library-cleaner"></a>
</p>

Scans a messy ebook/audiobook tree, resolves metadata, dedupes by content
hash, canonicalizes author names, and **copies** everything into a clean
`Author/Series/NN - Title/` tree with a calibre-compatible `metadata.opf`
sidecar in every book folder. Originals are never modified — the source
is mounted read-only.

Built for cleaning up large (100,000+ book) libraries staged for import
into [Calibre](https://calibre-ebook.com/) and
[Audiobookshelf](https://www.audiobookshelf.org/), and for running
unattended on a home NAS via Docker.

![Pipeline: source scan through Calibre import](docs/images/pipeline.svg)

![Before and after: messy author folders merged into a clean tree](docs/images/before-after.svg)

## Contents

- [What's new in v2](#whats-new-in-v2)
- [Windows or Docker?](#windows-or-docker)
- [Windows edition](#windows-edition)
- [Quick start](#quick-start)
- [Run the prebuilt image (easiest)](#run-the-prebuilt-image-easiest)
- [Deploy on a NAS (build from source)](#deploy-on-a-nas-build-from-source)
- [Run locally (dev)](#run-locally-dev)
- [Workflow](#workflow)
- [Configuration](#configuration)
- [Notes](#notes)
- [Releases](#releases)
- [Changelog](CHANGELOG.md)

## What's new in v2

| Feature | What it does |
|---|---|
| Decisions DB (SQLite in `/data`) | Remembers processed hashes, your edits, and author merges. Re-runs are incremental and skip finished work. |
| SHA-256 dedupe | Exact duplicate files are staged once; extra copies are logged, never copied. |
| Format grouping | epub + mobi + pdf of the same book share **one** folder, so calibre imports them as one book with multiple formats. |
| Best-copy scoring | Same book, same format twice? The better copy (retail > bigger > cleaner name) wins; the loser is recorded, nothing deleted. |
| OPF sidecars | Calibre reads `metadata.opf` on import, so every resolved title/author/series survives into calibre exactly. |
| Author merge groups | Fuzzy-clustered variants ("S. King" / "King, Stephen") suggested for one-click merge. Approved merges are permanent aliases. |
| Quarantine | Zero-byte and corrupt files are copied to `_quarantine/` instead of crashing the run. |
| Journal | Every copy, skip, and quarantine is logged src → dest. Your undo map. |

## Windows or Docker?

Same engine, same web interface, two ways to run it. Pick one (or both).

| | **Windows edition** | **Docker (NAS / server)** |
|---|---|---|
| Best for | A PC, or a NAS share you can open as a drive/UNC path | Always-on NAS or server, headless |
| Install | Download `CalibreLibraryCleaner-vX.Y.Z.exe` from [Releases](https://github.com/gmwestrup/calibre-library-cleaner/releases/latest) | `docker-compose.nas.yml` pulls the image |
| Where you use it | A small window, then your browser at `127.0.0.1` | Your browser at `http://<nas-ip>:8721` |
| Network exposure | Local PC only | Your LAN |

## Windows edition

1. Download **CalibreLibraryCleaner-vX.Y.Z.exe** from the
   [latest release](https://github.com/gmwestrup/calibre-library-cleaner/releases/latest)
   and double-click it. (Windows SmartScreen may say "unrecognized app"
   because the exe is not code-signed: **More info → Run anyway**.)
2. Choose your **messy books** folder (never modified), the **clean output**
   folder, and a folder for the decisions database. Press **Start**; your
   browser opens the cleaner.
3. Settings are remembered in `%APPDATA%\CalibreLibraryCleaner`.

Prefer to run from source? Install Python 3.12, then double-click
`run_windows.bat` (or `py -m pip install -r requirements.txt` and open
`calibre_library_cleaner.pyw`). To build the exe yourself, run
`build_exe.bat`. Command line, no window:
`CalibreLibraryCleaner.exe --headless --source D:\Books\messy --dest D:\Books\staged`.

## Quick start

```bash
git clone https://github.com/gmwestrup/calibre-library-cleaner.git
cd calibre-library-cleaner
cp docker-compose.yml docker-compose.override.yml   # edit the three volume paths
sudo docker-compose -f docker-compose.yml -f docker-compose.override.yml up -d --build
```

Open `http://NAS-IP:8720`. (Plain `docker-compose.yml` also works as-is if
you'd rather edit the paths in place — see `.gitignore` for why the override
file is the cleaner option if you plan to `git pull` updates later.)

## Run the prebuilt image (easiest)

Every push to `main` publishes a ready-made image to GitHub Container
Registry, and every release tag publishes a versioned one (x86 and ARM):

```
ghcr.io/gmwestrup/calibre-library-cleaner:latest
```

Download [`docker-compose.nas.yml`](docker-compose.nas.yml), edit the two
book paths in it, and run:

```bash
sudo docker-compose -f docker-compose.nas.yml pull
sudo docker-compose -f docker-compose.nas.yml up -d
```

Update later by running the same two commands. No source files and no
building on the NAS. (If the pull is denied, the package is still
private: on GitHub open the package's settings and set its visibility to
Public.)

## Deploy on a NAS (build from source)

```bash
cd /path/to/calibre-library-cleaner   # or wherever you put this folder
# edit docker-compose.yml volume paths first
sudo docker-compose up -d --build
```

Open `http://NAS-IP:8720`. Asustor/Synology-style NAS OSes typically need
`sudo` and the hyphenated `docker-compose` binary rather than `docker compose`.

## Run locally (dev)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
SOURCE_DIR=./sample-source DEST_DIR=./sample-staged DATA_DIR=./data \
  python app.py
```

Open `http://localhost:8720`.

## Workflow

1. **Scan source** — walks the tree, hashes, resolves metadata, builds the
   plan. Nothing is copied yet.
2. **Author merges tab** — approve or reject suggested variant groups.
   Destinations update instantly; decisions are remembered forever.
3. **Needs review tab** — click any author/title/series cell to edit
   inline (blur saves). Approve the ones you want staged; Exclude junk.
   Edits are keyed to the file's hash, so they re-apply on any future run.
4. **Stage approved books** — copies Verified + approved Review books into
   the staged tree, writes OPF sidecars, quarantines the broken stuff.
5. In calibre: **Add books → Add from directories (one book per
   directory)** pointed at the staged tree. Calibre reads each
   `metadata.opf`, so books arrive fully tagged with series intact.
6. Dump more messy files into the source anytime and re-scan — only new
   material shows up.

## Configuration

Set via environment variables (see `docker-compose.yml`):

| Variable | Default | Purpose |
|---|---|---|
| `SOURCE_DIR` | `/source` | Messy library root. Mount **read-only**. |
| `DEST_DIR` | `/staged` | Where the clean tree is written. |
| `DATA_DIR` | `/data` | Home for `organizer.db`, the decisions database. |
| `ONLINE_LOOKUP` | `0` | Set to `1` to let low-confidence books query Google Books. |
| `PORT` | `8720` | Web UI port. |

## Notes

- With online lookup off (default) everything runs fully local. Set
  `ONLINE_LOOKUP=1` to let low-confidence books query Google Books.
- The decisions database is the crown jewels: it lives in `/data`
  (`organizer.db`). Back it up with your other Docker configs.
- At 100k files the first scan will take a while (every file gets hashed
  once). Subsequent scans only hash new/changed files.
- Originals are never modified or moved — mount `SOURCE_DIR` read-only
  (`:ro` in the compose file) so the OS itself guarantees this.

## Releases

Each release on the [Releases page](https://github.com/gmwestrup/calibre-library-cleaner/releases)
carries the Windows exe and `docker-compose.nas.yml`; the matching Docker
image is `ghcr.io/gmwestrup/calibre-library-cleaner:<version>` (and
`:latest`). Both are built automatically when a `vX.Y.Z` tag is pushed.
Maintainers: see [RELEASING.md](RELEASING.md).

## Branding assets

Everything lives in [`assets/`](assets/):

| File | Use |
|---|---|
| `icon.svg`, `icon-small.svg` | App icon (the small one is simplified for 16–32 px) |
| `icon.ico` | Windows icon, 7 sizes (16–256 px) |
| `icon-128/256/512.png` | Raster icon |
| `logo.svg` / `logo.png`, `logo-dark.svg` / `logo-dark.png` | Horizontal logo for light and dark backgrounds |
| `social-preview.png` | 1280×640 image for the repo's social card |

To use the social card on GitHub: repository **Settings → General → Social preview → Upload an image**.

## License

[MIT](LICENSE) — © gmwestrup

---

See [CHANGELOG.md](CHANGELOG.md) for the version history of this project.
