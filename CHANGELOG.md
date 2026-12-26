# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Automatic releases: pushing a version change to `main` builds the
  download zips, creates the GitHub Release and tag, and starts the
  Docker image and Windows exe builds. No manual tagging.
- `tools/bump_version.py` (bumps every version location and rolls the
  changelog) and `tools/changelog_section.py` (release notes).
- `CONTRIBUTING.md`, `SECURITY.md`, pull request template, and issue
  templates (bug report, feature request, wrong match).
- Two original SVG images in the README: the workflow and an example of
  the review screen next to the tree it produces.

### Changed
- Repository layout: `docker/` and `windows/` editions, each
  self-contained. `core.py`, `app.py`, `requirements.txt` and the icons
  must stay byte-identical (the smoke test checks this).
- `tests/test_cleaner.py` is now `tests/test_smoke.py` and also checks
  version consistency, edition parity, author-merge cases that must not
  merge, and the changelog.
- CI runs on Python 3.9 and 3.12, validates workflow files and checks
  that every version location agrees.
- LICENSE carries the author's name again.

### Fixed
- Author-merge suggestions no longer pair different people who share a last
  name and first initial ("John Smith" and "Jane Smith" were suggested for
  merging). Initials, prefixes and small typos still match.
- `app.py` failed to import on Python 3.9 (a type annotation needed
  Python 3.10); it now runs on 3.9 and newer.

## [1.2.0] — 2026-12-25

### Added
- **Windows edition.** `calibre_library_cleaner.pyw` is a small desktop
  launcher (folder pickers, port, start/stop, opens your browser) around
  the same engine and web UI. Runs locally on `127.0.0.1` only. Also has
  a `--headless` command-line mode.
- `build_exe.bat` and `run_windows.bat`; a PyInstaller build produces
  `CalibreLibraryCleaner.exe`.
- `release-exe.yml`: pushing a `vX.Y.Z` tag builds the exe on a Windows
  runner, smoke-tests it, and attaches it (plus `docker-compose.nas.yml`)
  to the GitHub Release with notes taken from this changelog.
- `tests/test_cleaner.py` (engine, Windows file-name safety, launcher
  server start/stop) run in CI on Linux and Windows.
- `RELEASING.md`: step-by-step release guide for Windows + Docker.
- Production web server (waitress) used by the Docker image and the exe;
  Docker image gains OCI labels and a HEALTHCHECK.
- `.gitattributes` (line endings) and Windows build output in `.gitignore`.

### Changed
- `docker-publish.yml` tags the image `:latest` and `:<version>` read
  from `core.py`, and refuses a tag that does not match it.
- Example compose files, README and LICENSE now use generic placeholder
  paths and the `gmwestrup` handle; no personal network details.

### Fixed
- Windows-reserved names (`CON`, `NUL`, `COM1`, …) can no longer become
  folder names, and paths over 260 characters are written correctly on
  Windows.

## [1.1.1] — 2026-12-24

### Added
- GitHub Actions workflow (`docker-publish.yml`) that publishes the
  image to `ghcr.io/gmwestrup/calibre-library-cleaner` for x86 and ARM:
  `:latest` from `main`, and `:X.Y.Z`, `:X.Y`, `:X` from release tags.
- `docker-compose.nas.yml`: NAS compose file that pulls the published
  image (no source files or local build needed), using host networking
  and port 8721.

## [1.1.0] — 2026-12-24

### Added
- Logo and icon set in `assets/`: SVG icon (plus a simplified small-size
  variant), 7-size Windows `icon.ico`, PNG exports, light and dark
  horizontal logos, and a 1280×640 GitHub social preview image.
- Web UI now shows the icon in the header, serves `/favicon.ico`, and
  uses the icon as the browser-tab favicon.
- README header with the logo (switches to the dark logo in GitHub dark
  mode), a version badge, and a branding-assets table.

### Changed
- Dockerfile now copies `assets/` into the image.

## [1.0.0] — 2026-09-25

First tagged release. Calibre Library Cleaner is now maintained as its
own standalone project — the unified "Library Organizer" tool is a
separate, differently-scoped script and is not related past this point.

### Added
- `__version__` in `core.py`, imported by `app.py`; shown in the page
  header and printed at startup alongside the source/destination mount
  status.

### Fixed
- Removed leftover "Library Organizer v2" branding from the web UI
  (page title, header) and module docstrings, left over from this
  project's origin as a fork — replaced with "Calibre Library Cleaner"
  throughout.

## [0.2.0] — 2026-09-20

### Changed
- Renamed project from `library-organizer` to `calibre-library-cleaner`
  throughout: README title and clone URL, Docker service/container name,
  the NAS volume path example, the git remote, and the CI image tag.

## [0.1.0] — 2026-09-20

### Added
- Initial public release: Flask web app (`app.py` + `core.py`) for
  cleaning up large ebook/audiobook libraries before importing into
  Calibre or Audiobookshelf.
- SHA-256 exact-duplicate detection with format grouping (epub + mobi +
  pdf of the same book share one staged folder).
- Best-copy scoring when the same book/format appears more than once;
  losers are logged, never deleted.
- Persistent SQLite decisions database: processed-file cache for
  incremental re-runs, remembered author-merge aliases, and per-book
  metadata corrections keyed by file hash.
- Fuzzy author-variant clustering with one-click merge groups.
- Calibre-compatible `metadata.opf` sidecar written into every staged
  book folder (title, authors + sort names, series/index, ISBN,
  language, tags).
- Quarantine folder for zero-byte and corrupt source files.
- Full copy journal (source → destination) as an undo map; originals
  are never modified — the source is mounted read-only.
- Docker + docker-compose deployment for NAS hosting.
- GitHub Actions CI: byte-compiles `core.py`/`app.py` and builds the
  Docker image on every push.
- MIT license.

[Unreleased]: https://github.com/gmwestrup/calibre-library-cleaner/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/gmwestrup/calibre-library-cleaner/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/gmwestrup/calibre-library-cleaner/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/gmwestrup/calibre-library-cleaner/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/gmwestrup/calibre-library-cleaner/releases/tag/v1.0.0
[0.2.0]: https://github.com/gmwestrup/calibre-library-cleaner/releases/tag/v0.2.0
[0.1.0]: https://github.com/gmwestrup/calibre-library-cleaner/releases/tag/v0.1.0
