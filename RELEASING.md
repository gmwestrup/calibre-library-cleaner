# Releasing

Releases are automatic. You only change the version and push.

## One-time setup (before the first push)

1. On github.com open the repo → **Settings → Actions → General → Workflow permissions** →
   choose **Read and write permissions** → **Save**. Without this the release job cannot
   create the release.
2. After the first Docker image is published, open your GitHub profile → **Packages →
   calibre-library-cleaner → Package settings → Change visibility → Public**, so a NAS can
   pull it without logging in.

## Every release

1. Add your notes under `## [Unreleased]` in `CHANGELOG.md` (Added / Changed / Fixed).
2. Bump the version:
   ```
   python tools/bump_version.py 1.3.0
   ```
   It updates `docker/core.py`, `windows/core.py` and the README badge, moves your
   Unreleased notes into a dated `## [1.3.0]` section and fixes the links at the bottom.
   No Python on the command line? Edit `__version__ = "..."` in **both** `docker/core.py` and
   `windows/core.py`, the badge number in `README.md`, and the changelog by hand. They must all
   match.
3. **GitHub Desktop:** review the changes, **Commit to main**, then **Push origin**.
4. Open the **Actions** tab on github.com. **Release** goes green first, then **Publish Docker
   image** and **Release Windows exe**. Then look at **Releases** on the repo's front page.
   Do not create tags by hand.

## What happens automatically

| When | Workflow | Result |
|---|---|---|
| Every push to `main`, and pull requests | **CI** | Compiles and runs `tests/test_smoke.py` on Python 3.9, 3.12 and Windows; validates workflow files; checks every version location agrees; checks the changelog has this version |
| Version changed in `core.py` | **Release** | Re-checks versions, runs the smoke test, takes the release notes from the changelog, builds `calibre-library-cleaner-vX.Y.Z.zip`, `-docker-` and `-windows-` zips, creates release and tag `vX.Y.Z`, then starts the next two workflows |
| Started by Release | **Publish Docker image** | Pushes `ghcr.io/gmwestrup/calibre-library-cleaner:X.Y.Z` and `:X.Y` (amd64 + arm64); `latest` is updated by pushes to `main` that change `docker/` |
| Started by Release | **Release Windows exe** | Builds and smoke-tests `CalibreLibraryCleaner-vX.Y.Z.exe` on Windows and attaches it to the release |

If release or tag `vX.Y.Z` already exists, the Release workflow does nothing, so ordinary
pushes never create duplicates.

## What the Release workflow checks (and stops on)

- `docker/core.py`, `windows/core.py` and the README badge all show the same `X.Y.Z`.
- The smoke test passes.
- `CHANGELOG.md` has a `## [X.Y.Z]` section with notes in it.

## If a run fails

A failed run publishes nothing, so re-running is safe. Read the red step in the **Actions** tab,
fix the cause, commit and push, or on the failed run click **Re-run all jobs**. You can also
start **Actions → Release → Run workflow** by hand.

| Message | Fix |
|---|---|
| `Version mismatch` | Run `python tools/bump_version.py X.Y.Z` (or make the three places match). |
| `CHANGELOG.md has no section for [X.Y.Z]` | Add the notes under `## [Unreleased]` and bump with the tool. |
| `Resource not accessible by integration` | One-time setup step 1 (read **and write** permissions). |
| Docker `denied` or `unauthorized` | Package settings → **Manage Actions access** → add this repository with **Write**. |
| NAS: `pull access denied` | The package is still private: one-time setup step 2. |
| Exe job failed but the release exists | **Actions → Release Windows exe → Run workflow**, pick the tag `vX.Y.Z`. |
| Docker job failed but the release exists | **Actions → Publish Docker image → Run workflow**, pick the tag `vX.Y.Z`. |

## Privacy check before pushing

The repository and its history are public. Do not commit home IPs, NAS hostnames or paths, keys,
real library listings or `organizer.db`. Use placeholders such as `/path/to/messy-books` and
`<your-nas-ip>`. Commit with your GitHub no-reply address (GitHub Desktop → Settings → Git).
