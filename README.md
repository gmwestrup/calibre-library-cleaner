# Calibre Library Cleaner

![license](https://img.shields.io/badge/license-MIT-blue.svg)
![python](https://img.shields.io/badge/python-3.12-blue.svg)
![docker](https://img.shields.io/badge/deploy-docker-2496ED.svg)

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
- [Quick start](#quick-start)
- [Deploy on a NAS (Docker)](#deploy-on-a-nas-docker)
- [Run locally (dev)](#run-locally-dev)
- [Workflow](#workflow)
- [Configuration](#configuration)
- [Notes](#notes)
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

## Deploy on a NAS (Docker)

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

## License

[MIT](LICENSE) — © gmwestrup

---

See [CHANGELOG.md](CHANGELOG.md) for the version history of this project.
