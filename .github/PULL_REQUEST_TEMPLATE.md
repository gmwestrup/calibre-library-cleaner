## What this changes

## Checklist
- [ ] `python tests/test_smoke.py` passes
- [ ] If I touched `core.py`, `app.py`, `requirements.txt` or the icons, I made the identical change in BOTH `docker/` and `windows/` (the test checks they are byte-identical)
- [ ] Matching or merging change? I added a case to `tests/test_smoke.py`, including one that must NOT match
- [ ] Nothing here can modify, move or delete a file in the source folder
- [ ] No personal paths, IPs, names or library contents in the diff
- [ ] User-visible change? Added a line under `## [Unreleased]` in `CHANGELOG.md`
