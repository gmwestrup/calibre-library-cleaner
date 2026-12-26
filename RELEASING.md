# Releasing

One tag publishes **both** editions:

| Pushing tag `vX.Y.Z` runs | And produces |
|---|---|
| `release-exe.yml` (Windows runner) | `CalibreLibraryCleaner-vX.Y.Z.exe` attached to the GitHub Release, with notes from `CHANGELOG.md`, plus `docker-compose.nas.yml` |
| `docker-publish.yml` (Linux runner) | `ghcr.io/gmwestrup/calibre-library-cleaner:X.Y.Z` and `:latest` (amd64 + arm64) |

Both refuse to run if the tag does not match `__version__` in `core.py`,
and both run `tests/test_cleaner.py` first.

## One-time setup (first release only)

1. **Allow the workflows to write.** GitHub repo → **Settings → Actions →
   General → Workflow permissions → Read and write permissions → Save**.
   (The workflows also declare their own permissions, but a repo set to
   read-only can override them.)
2. **After the first image is published, make the package public** so the
   NAS can pull without logging in: GitHub profile → **Packages →
   calibre-library-cleaner → Package settings → Change visibility →
   Public**. Also check **Manage Actions access** lists this repository
   with *Write* access.
3. Optional: **Settings → General → Social preview** → upload
   `assets/social-preview.png`.

## Every release

1. Edit `core.py`: set `__version__ = "X.Y.Z"`.
2. Edit `CHANGELOG.md`: move items from *Unreleased* into a new
   `## [X.Y.Z] — YYYY-MM-DD` section. The Release text is taken from this
   section, so write it for users.
3. Update the version badge in `README.md`.
4. Privacy check (see below), then run the tests: `python tests/test_cleaner.py`.
5. **GitHub Desktop → commit → Push origin.** (Pushing `main` already
   publishes `:latest`.)
6. **Create the tag in GitHub Desktop** — this matters. Open the
   **History** tab, right-click the release commit → **Create Tag…** →
   `vX.Y.Z` → **Create Tag**, then **Push origin** (the button now shows
   the tag count). GitHub Desktop only pushes tags it created itself; a tag made
   with the command line or unpacked from a zip is ignored by it. Command-line
   alternative: `git tag vX.Y.Z && git push origin vX.Y.Z`.
7. Watch **Actions**. Two runs start. In a few minutes **Releases** shows
   `vX.Y.Z` with the exe attached, and **Packages** shows the new image.
8. On the NAS: `sudo docker-compose -f docker-compose.nas.yml pull && sudo docker-compose -f docker-compose.nas.yml up -d`.

## If something fails

| Symptom | Fix |
|---|---|
| Actions run never started | The tag was not pushed. In Desktop, confirm the tag shows in History, then Push origin again. Or `git ls-remote --tags origin`. |
| `Resource not accessible by integration` on the release step | Step 1 of one-time setup (read **and write** permissions). |
| `denied` / `unauthorized` pushing the image | Package settings → Manage Actions access → add this repo with Write. |
| NAS: `pull access denied` | Package still private — set it to Public (one-time step 2). |
| `Tag vX does not match __version__` | Edit `core.py`, commit, then delete and re-create the tag on the new commit (Desktop: History → right-click tag → Delete tag; and `git push origin :refs/tags/vX.Y.Z` to remove it from GitHub). |
| Exe build fails | Re-run from **Actions → Release Windows exe → Run workflow**; or build locally with `build_exe.bat`. |

## Manual fallback (no Actions)

Run `build_exe.bat` on a Windows PC, then on GitHub: **Releases → Draft a
new release** → choose the tag → drag in `dist\CalibreLibraryCleaner.exe`
(rename it to include the version) and `docker-compose.nas.yml` → paste the
CHANGELOG section → **Publish release**. For the image, build and push from
any machine with Docker and a token that has `write:packages`.

## Privacy checklist (before every release)

Nothing personal should be committed — the repo and its history are public.

- [ ] No home IPs, NAS hostnames or real folder paths: use placeholders
      such as `/path/to/messy-books` and `<your-nas-ip>`.
- [ ] No tokens, passwords, API keys, `.env` files, or `organizer.db`.
- [ ] Git author is your GitHub **no-reply** address, not a real email
      (GitHub Desktop → **Settings → Git**, and tick *Keep my email address
      private* on GitHub → Settings → Emails).
- [ ] License and README name `gmwestrup`, not a legal name, unless you want it.
- [ ] Quick scan from the repo folder:
      `git grep -nE "192\.168\.|10\.[0-9]+\.[0-9]+\.[0-9]+|/share/|/volume[0-9]|@[a-z0-9-]+\.(com|net|org)" -- . ":!CHANGELOG.md" ":!RELEASING.md"`
      (should print nothing, except the no-reply address).
- [ ] Never put real library contents (file names, screenshots of your
      books) in issues or the README.
