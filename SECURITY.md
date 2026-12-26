# Security

## Important: the web page has no login

Calibre Library Cleaner's browser interface has **no authentication**. Anyone who
can reach its port can see your folder and file names and can start a scan or a
copy. So:

- Run it on your own PC or home network only.
- **Never port-forward it** and never expose it to the internet. If you need
  remote access, put it behind a VPN or a reverse proxy that requires a login.
- The Windows edition listens on `127.0.0.1` only (this PC). The Docker edition
  listens on all interfaces inside the container so your network can reach it;
  with `network_mode: host` that means the NAS's address. Limit it with your
  router or NAS firewall.

## What the tool reads and changes

| It | Where | When |
|---|---|---|
| **Reads** every file | the source folder | Scan |
| **Copies** books | into the output (staged) folder as `Author/Series/Title/` | only when you press **Stage approved books** and confirm |
| **Writes** `metadata.opf` | next to each staged book | same step |
| **Creates** `_quarantine/` (zero-byte and corrupt files) | inside the output folder | same step |
| **Writes** `organizer.db` (your decisions, author merges, a copy journal) | the data folder | Scan and edits |
| **Sends** a title/author or ISBN search to Google Books | `googleapis.com` | **only** if online lookup is on (off by default) |

The code never moves, renames or deletes anything in the source folder; the only
file operation on your books is `copy`. Exact duplicates are only recorded in `organizer.db`, not copied. Scanning is a dry run: it changes nothing
in your library until you stage.

## Reduce the risk

- **Mount the source read-only** (`:ro`, already set in the compose files). With
  Docker, the operating system then guarantees the originals cannot change. The
  Windows edition cannot enforce this, so point it at a copy or at a folder you
  have backed up if the originals matter.
- **Use a separate output folder** on a volume with enough free space; the tool
  copies, so you need room for a second copy.
- **Back up `organizer.db`.** It holds your merges and corrections. Deleting it
  only loses those decisions; it does not touch books.
- **Stop other programs** that watch or modify the same folders (Calibre, an
  Audiobookshelf scan, sync clients) while a stage run is in progress.
- Leave online lookup off unless you accept sending book titles and authors to
  Google.
- Check results in the **Needs review** and **Author merges** tabs before staging.

## Reporting a vulnerability

Please use GitHub's private reporting: **Security → Report a vulnerability** on
this repository. Say what you found and how to reproduce it. Please don't open a
public issue for security problems, and never post real library contents.
