"""
Calibre Library Cleaner — core engine
==================================
Scans a messy ebook/audiobook tree, resolves metadata, dedupes by content
hash, canonicalizes author names, and stages files into a clean
    Author/Series/NN - Title/   or   Author/Title/
hierarchy with a calibre-compatible metadata.opf sidecar per book.

New in v2 (vs. the v1 engine):
  * DecisionsDB (SQLite): remembers processed file hashes, your metadata
    corrections, author-alias merges, and a full src->dest journal, so
    every re-run is incremental and your decisions stick forever.
  * SHA-256 dedupe: exact duplicates are never staged twice.
  * Format grouping: epub+mobi+pdf of the same book share ONE folder.
  * Best-copy scoring: when two files collide (same book, same format),
    the better copy wins and the loser is quarantined, never deleted.
  * OPF sidecars: calibre reads metadata.opf on import, so resolved
    metadata survives the trip into calibre perfectly.
  * Author canonicalization: variants are clustered and suggested as
    merge groups; approved merges live in the alias table and are
    applied automatically on every future run.
  * ISBN extraction from EPUB metadata for high-confidence matching.
  * Checkpointed, resumable runs + corrupt-file quarantine.

Originals are ALWAYS read-only: this engine only ever copies.
"""

from __future__ import annotations

__version__ = "1.2.0"

import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import threading
import time
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field, asdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Optional
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

try:  # optional — audio tags for audiobooks
    from mutagen import File as MutagenFile  # type: ignore
except Exception:  # pragma: no cover
    MutagenFile = None

try:  # optional — online lookups
    import requests  # type: ignore
except Exception:  # pragma: no cover
    requests = None

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

EBOOK_EXTS = {".epub", ".mobi", ".azw", ".azw3", ".pdf", ".fb2", ".djvu",
              ".cbz", ".cbr", ".txt", ".rtf", ".lit", ".prc"}
AUDIO_EXTS = {".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aax"}
ALL_EXTS = EBOOK_EXTS | AUDIO_EXTS

# Preferred format order when picking a "primary" file for naming.
FORMAT_RANK = [".epub", ".azw3", ".mobi", ".azw", ".pdf", ".fb2", ".m4b",
               ".m4a", ".mp3", ".flac", ".cbz", ".cbr", ".txt", ".rtf"]

# Folder names that must never be mistaken for an author/series/title.
JUNK_WORDS = {
    "new folder", "books", "ebooks", "e-books", "book", "library",
    "downloads", "download", "unsorted", "sorted", "to sort", "sort",
    "import", "imports", "incoming", "inbox", "temp", "tmp", "misc",
    "other", "stuff", "files", "documents", "my books", "calibre",
    "kindle", "epub", "mobi", "pdf", "audiobooks", "audio", "fiction",
    "non-fiction", "nonfiction", "backup", "backups", "old", "archive",
    "collection", "collections", "complete", "source", "dest", "staging",
    "media", "share", "shares", "public", "home", "volume1", "usb",
}

JUNK_TITLE_PATTERNS = [
    r"\s*\((retail|epub|mobi|azw3?|pdf|z-?lib(?:rary)?(?:\.[a-z]+)?|"
    r"v\d+(?:\.\d+)*|scan|ocr|unabridged|abridged)\)\s*",
    r"\s*\[[^\]]*\]\s*",
    r"\s*-?\s*97[89][\d\- ]{10,16}\s*$",
    r"\s*\((\d{4})\)\s*$",
    r"[_]{2,}",
]

ISBN_RE = re.compile(r"\b(97[89][\- ]?(?:\d[\- ]?){9}\d|\d{9}[\dXx])\b")

AUTHOR_NOISE = re.compile(
    r"\b(dr|prof|sir|jr|sr|ii|iii|iv|phd|md|esq)\b\.?", re.I)

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def _now() -> float:
    return time.time()


def sha256_file(path: Path, bufsize: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(bufsize):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def strip_diacritics(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def norm_author_key(name: str) -> str:
    """Aggressive normalization used ONLY as a clustering key."""
    s = strip_diacritics(name).lower()
    s = AUTHOR_NOISE.sub("", s)
    s = re.sub(r"[.,;:'\"`]", " ", s)
    # "last, first"  ->  "first last"
    if "," in name:
        parts = [p.strip() for p in name.split(",", 1)]
        if len(parts) == 2 and parts[1]:
            s = strip_diacritics(f"{parts[1]} {parts[0]}").lower()
            s = re.sub(r"[.,;:'\"`]", " ", s)
    s = norm_ws(s)
    # collapse initials:  "j r r tolkien" -> "jrr tolkien"
    toks = s.split()
    out, run = [], []
    for t in toks:
        if len(t) == 1:
            run.append(t)
        else:
            if run:
                out.append("".join(run))
                run = []
            out.append(t)
    if run:
        out.append("".join(run))
    return " ".join(out)


def author_sort(name: str) -> str:
    """'Stephen King' -> 'King, Stephen'. Leaves 'Last, First' alone."""
    name = norm_ws(name)
    if "," in name or not name:
        return name
    parts = name.split()
    if len(parts) == 1:
        return name
    return f"{parts[-1]}, {' '.join(parts[:-1])}"


def clean_title(title: str) -> str:
    t = title or ""
    for pat in JUNK_TITLE_PATTERNS:
        t = re.sub(pat, " ", t, flags=re.I)
    t = t.replace("_", " ")
    t = norm_ws(t)
    # "Stand, The" -> "The Stand"
    m = re.match(r"^(.*),\s*(The|A|An)$", t, re.I)
    if m:
        t = f"{m.group(2)} {m.group(1)}"
    return t


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL",
                 *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}


def safe_component(s: str, maxlen: int = 120) -> str:
    """Make a string safe as a single path component.

    Safe on SMB/ext4 *and* Windows: strips illegal characters, trailing
    dots/spaces, and avoids reserved device names (CON, NUL, COM1...).
    """
    s = norm_ws(s).replace("/", "-").replace("\\", "-")
    s = re.sub(r'[<>:"|?*\x00-\x1f]', "", s)
    s = s.rstrip(". ")
    s = (s or "Unknown")[:maxlen].rstrip(". ")
    if s.split(".")[0].strip().upper() in _WIN_RESERVED:
        s = f"_{s}"
    return s or "Unknown"


def long_path(p) -> Path:
    """On Windows, prefix absolute paths with \\\\?\\ so paths over 260
    characters work. A no-op everywhere else."""
    p = Path(p)
    if os.name != "nt":
        return p
    sp = str(p.resolve() if not p.is_absolute() else p)
    if sp.startswith("\\\\?\\"):
        return Path(sp)
    if sp.startswith("\\\\"):                      # UNC share
        return Path("\\\\?\\UNC\\" + sp[2:])
    return Path("\\\\?\\" + sp)


def _plain(p) -> str:
    """Path as text with any Windows long-path prefix removed (for the DB
    and the journal)."""
    t = str(p)
    if t.startswith("\\\\?\\UNC\\"):
        return "\\\\" + t[8:]
    return t[4:] if t.startswith("\\\\?\\") else t


def title_key(title: str) -> str:
    s = strip_diacritics(clean_title(title)).lower()
    s = re.sub(r"[^a-z0-9 ]", "", s)
    s = re.sub(r"^(the|a|an) ", "", s)
    return norm_ws(s)


def find_isbn(text: str) -> Optional[str]:
    m = ISBN_RE.search(text or "")
    if not m:
        return None
    return re.sub(r"[\- ]", "", m.group(1))


# --------------------------------------------------------------------------
# Metadata extraction (embedded)
# --------------------------------------------------------------------------

@dataclass
class Meta:
    title: str = ""
    authors: list = field(default_factory=list)
    series: str = ""
    series_index: str = ""
    language: str = ""
    isbn: str = ""
    source: str = ""          # embedded / folder / filename / online
    confidence: float = 0.0


def read_epub_meta(path: Path) -> Optional[Meta]:
    try:
        with zipfile.ZipFile(path) as zf:
            container = zf.read("META-INF/container.xml").decode("utf-8", "replace")
            m = re.search(r'full-path="([^"]+)"', container)
            if not m:
                return None
            opf = zf.read(m.group(1)).decode("utf-8", "replace")
    except Exception:
        return None  # corrupt zip -> caller quarantines
    try:
        opf = re.sub(r'xmlns="[^"]+"', "", opf, count=1)
        root = ET.fromstring(opf)
    except Exception:
        return None
    meta = Meta(source="embedded")
    ns = {"dc": "http://purl.org/dc/elements/1.1/"}
    md = root.find("metadata")
    if md is None:
        return None
    t = md.find("dc:title", ns)
    if t is not None and t.text:
        meta.title = norm_ws(t.text)
    for c in md.findall("dc:creator", ns):
        if c.text:
            role = c.get("{http://www.idpf.org/2007/opf}role", "aut")
            if role in ("aut", "", None):
                meta.authors.append(norm_ws(c.text))
    lang = md.find("dc:language", ns)
    if lang is not None and lang.text:
        meta.language = norm_ws(lang.text)
    for ident in md.findall("dc:identifier", ns):
        isbn = find_isbn(ident.text or "")
        if isbn:
            meta.isbn = isbn
            break
    for m2 in md.findall("meta"):
        name = m2.get("name", "")
        if name == "calibre:series":
            meta.series = norm_ws(m2.get("content", ""))
        elif name == "calibre:series_index":
            meta.series_index = norm_ws(m2.get("content", ""))
    if meta.title or meta.authors:
        meta.confidence = 0.85 if (meta.title and meta.authors) else 0.55
        return meta
    return None


def read_mobi_meta(path: Path) -> Optional[Meta]:
    """Minimal PalmDB/EXTH parser for MOBI/AZW/AZW3."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(78)
            if len(header) < 78:
                return None
            num_records = struct.unpack(">H", header[76:78])[0]
            fh.seek(78)
            first = fh.read(8)
            if len(first) < 8:
                return None
            rec0_off = struct.unpack(">I", first[:4])[0]
            fh.seek(rec0_off)
            rec0 = fh.read(4096 * 8)
        if rec0[16:20] != b"MOBI":
            return None
        mobi_len = struct.unpack(">I", rec0[20:24])[0]
        exth_flag = struct.unpack(">I", rec0[128:132])[0]
        meta = Meta(source="embedded")
        # Full name
        try:
            fn_off = struct.unpack(">I", rec0[84:88])[0]
            fn_len = struct.unpack(">I", rec0[88:92])[0]
            meta.title = norm_ws(rec0[fn_off:fn_off + fn_len]
                                 .decode("utf-8", "replace"))
        except Exception:
            pass
        if exth_flag & 0x40:
            exth = rec0[16 + mobi_len:]
            if exth[:4] == b"EXTH":
                count = struct.unpack(">I", exth[8:12])[0]
                pos = 12
                for _ in range(count):
                    if pos + 8 > len(exth):
                        break
                    rtype, rlen = struct.unpack(">II", exth[pos:pos + 8])
                    data = exth[pos + 8:pos + rlen]
                    txt = data.decode("utf-8", "replace").strip("\x00").strip()
                    if rtype == 100 and txt:
                        meta.authors.append(norm_ws(txt))
                    elif rtype == 503 and txt:
                        meta.title = norm_ws(txt)
                    elif rtype == 104 and txt:
                        meta.isbn = find_isbn(txt) or meta.isbn
                    elif rtype == 524 and txt:
                        meta.language = txt
                    pos += rlen
        if meta.title or meta.authors:
            meta.confidence = 0.8 if (meta.title and meta.authors) else 0.5
            return meta
    except Exception:
        return None
    return None


def read_audio_meta(path: Path) -> Optional[Meta]:
    if MutagenFile is None:
        return None
    try:
        mf = MutagenFile(str(path), easy=True)
        if not mf or not mf.tags:
            return None
        tags = mf.tags
        def first(*keys):
            for k in keys:
                v = tags.get(k)
                if v:
                    return norm_ws(v[0] if isinstance(v, list) else str(v))
            return ""
        meta = Meta(source="embedded")
        meta.title = first("album", "title")
        a = first("albumartist", "artist", "composer", "author")
        if a:
            meta.authors = [x.strip() for x in re.split(r"[;/&]| and ", a)
                            if x.strip()]
        if meta.title or meta.authors:
            meta.confidence = 0.75 if (meta.title and meta.authors) else 0.45
            return meta
    except Exception:
        return None
    return None


def read_embedded(path: Path) -> Optional[Meta]:
    ext = path.suffix.lower()
    if ext == ".epub":
        return read_epub_meta(path)
    if ext in (".mobi", ".azw", ".azw3", ".prc"):
        return read_mobi_meta(path)
    if ext in AUDIO_EXTS:
        return read_audio_meta(path)
    return None


# --------------------------------------------------------------------------
# Folder / filename inference
# --------------------------------------------------------------------------

def _is_junk_folder(name: str) -> bool:
    n = strip_diacritics(name).lower().strip()
    n = re.sub(r"\s*\(\d+\)$", "", n)          # "New folder (3)"
    n = re.sub(r"[\d_\-\.]+$", "", n).strip()
    if not n or len(n) < 2:
        return True
    if n in JUNK_WORDS:
        return True
    if re.fullmatch(r"(disc|cd|part|vol(ume)?|chapter)\s*\d*", n):
        return True
    return False


def infer_from_path(path: Path, source_root: Path) -> Meta:
    """Author/Series/Title folder inference, junk-folders skipped."""
    meta = Meta(source="folder", confidence=0.4)
    try:
        rel = path.relative_to(source_root)
    except ValueError:
        rel = path
    parts = [p for p in rel.parts[:-1] if not _is_junk_folder(p)]
    if not parts:
        meta.confidence = 0.0
        return meta
    if len(parts) >= 3:
        meta.authors, meta.series, meta.title = [parts[-3]], parts[-2], parts[-1]
    elif len(parts) == 2:
        meta.authors, meta.title = [parts[-2]], parts[-1]
    else:
        meta.title = parts[-1]
        meta.confidence = 0.25
    # "01 - Title" folder -> series index
    m = re.match(r"^(\d{1,3})\s*[-.]\s*(.+)$", meta.title or "")
    if m and meta.series:
        meta.series_index, meta.title = str(int(m.group(1))), m.group(2)
    meta.title = clean_title(meta.title)
    meta.authors = [norm_ws(a) for a in meta.authors if norm_ws(a)]
    return meta


FILENAME_PATTERNS = [
    # Author - Series 01 - Title
    re.compile(r"^(?P<author>[^-]+?)\s*-\s*(?P<series>.+?)\s+"
               r"(?P<idx>\d{1,3})\s*-\s*(?P<title>.+)$"),
    # Author - Title (Series #1)
    re.compile(r"^(?P<author>[^-]+?)\s*-\s*(?P<title>.+?)\s*"
               r"\((?P<series>[^#)]+?)\s*#?(?P<idx>\d{1,3})\)$"),
    # Author - Title      (or Title - Author; disambiguated later)
    re.compile(r"^(?P<author>[^-]+?)\s*-\s*(?P<title>.+)$"),
]


def infer_from_filename(path: Path) -> Meta:
    stem = clean_title(path.stem)
    meta = Meta(source="filename", confidence=0.3)
    for pat in FILENAME_PATTERNS:
        m = pat.match(stem)
        if m:
            gd = m.groupdict()
            meta.authors = [norm_ws(gd.get("author") or "")]
            meta.title = norm_ws(gd.get("title") or "")
            meta.series = norm_ws(gd.get("series") or "")
            meta.series_index = norm_ws(gd.get("idx") or "")
            meta.isbn = find_isbn(path.stem) or ""
            return meta
    meta.title = stem
    meta.confidence = 0.2
    return meta


def _looks_like_person(s: str) -> float:
    """Heuristic score that a string is a person's name."""
    s = norm_ws(s)
    if not s:
        return 0.0
    toks = s.split()
    score = 0.0
    if 1 < len(toks) <= 4:
        score += 0.4
    if all(t[:1].isupper() for t in toks if t):
        score += 0.2
    if "," in s:
        score += 0.2
    if any(len(t) <= 2 and t.rstrip(".").isalpha() for t in toks):
        score += 0.2  # initials
    if re.search(r"\d", s):
        score -= 0.4
    if len(s) > 40:
        score -= 0.3
    if re.match(r"^(the|a|an|of|on|in|my|your|our)\b", s, re.I):
        score -= 0.5          # titles start with articles; people don't
    if len(toks) > 4 or re.search(r"[:;!?]", s):
        score -= 0.3
    return max(0.0, min(1.0, score))


def _fix_ambiguous_order(meta: Meta, hints: Iterable[Meta]) -> Meta:
    """'Title - Author' vs 'Author - Title': swap if evidence says so."""
    if not meta.authors or not meta.title:
        return meta
    a, t = meta.authors[0], meta.title
    swap_score = _looks_like_person(t) - _looks_like_person(a)
    for h in hints:
        for ha in h.authors:
            if norm_author_key(ha) == norm_author_key(t):
                swap_score += 1.0
            if norm_author_key(ha) == norm_author_key(a):
                swap_score -= 1.0
    if swap_score > 0.25:
        meta.authors, meta.title = [t], a
    return meta


# --------------------------------------------------------------------------
# Online lookup (optional)
# --------------------------------------------------------------------------

def online_lookup(meta: Meta, timeout: float = 8.0) -> Optional[Meta]:
    if requests is None:
        return None
    try:
        if meta.isbn:
            q = f"isbn:{meta.isbn}"
        elif meta.title:
            q = f'intitle:"{meta.title}"'
            if meta.authors:
                q += f'+inauthor:"{meta.authors[0]}"'
        else:
            return None
        r = requests.get("https://www.googleapis.com/books/v1/volumes",
                         params={"q": q, "maxResults": 3}, timeout=timeout)
        items = (r.json() or {}).get("items") or []
        best, best_score = None, 0.0
        for it in items:
            vi = it.get("volumeInfo", {})
            cand = Meta(source="online",
                        title=norm_ws(vi.get("title", "")),
                        authors=[norm_ws(a) for a in vi.get("authors", [])],
                        language=vi.get("language", ""))
            for ident in vi.get("industryIdentifiers", []):
                isbn = find_isbn(ident.get("identifier", ""))
                if isbn:
                    cand.isbn = isbn
            score = SequenceMatcher(None, title_key(meta.title),
                                    title_key(cand.title)).ratio()
            if meta.authors and cand.authors:
                score = 0.6 * score + 0.4 * SequenceMatcher(
                    None, norm_author_key(meta.authors[0]),
                    norm_author_key(cand.authors[0])).ratio()
            if meta.isbn and cand.isbn == meta.isbn:
                score = 1.0
            if score > best_score:
                best, best_score = cand, score
        if best and best_score >= 0.75:
            best.confidence = best_score
            return best
    except Exception:
        return None
    return None


# --------------------------------------------------------------------------
# Decisions database
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
    hash TEXT PRIMARY KEY, size INTEGER, first_src TEXT,
    dest TEXT, status TEXT, first_seen REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS seen_paths(
    path TEXT PRIMARY KEY, size INTEGER, mtime REAL, hash TEXT);
CREATE TABLE IF NOT EXISTS corrections(
    hash TEXT PRIMARY KEY, fields TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS author_aliases(
    variant_key TEXT PRIMARY KEY, canonical TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS author_rejects(
    variant_key TEXT, other_key TEXT, PRIMARY KEY(variant_key, other_key));
CREATE TABLE IF NOT EXISTS journal(
    id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, ts REAL,
    action TEXT, src TEXT, dest TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS runs(
    id TEXT PRIMARY KEY, started REAL, finished REAL,
    phase TEXT, stats TEXT);
"""


class DecisionsDB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- files / paths ----------------------------------------------------
    def path_unchanged(self, path: Path) -> Optional[str]:
        try:
            st = path.stat()
        except OSError:
            return None
        with self._lock:
            row = self.conn.execute(
                "SELECT size, mtime, hash FROM seen_paths WHERE path=?",
                (str(path),)).fetchone()
        if row and row[0] == st.st_size and abs(row[1] - st.st_mtime) < 2:
            return row[2]
        return None

    def remember_path(self, path: Path, h: str):
        st = path.stat()
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO seen_paths VALUES(?,?,?,?)",
                (str(path), st.st_size, st.st_mtime, h))
            self.conn.commit()

    def file_status(self, h: str) -> Optional[tuple]:
        with self._lock:
            return self.conn.execute(
                "SELECT status, dest FROM files WHERE hash=?", (h,)).fetchone()

    def upsert_file(self, h: str, size: int, src: str, status: str,
                    dest: str = ""):
        with self._lock:
            self.conn.execute("""
                INSERT INTO files(hash,size,first_src,dest,status,
                                  first_seen,last_seen)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(hash) DO UPDATE SET
                  status=excluded.status,
                  dest=CASE WHEN excluded.dest!='' THEN excluded.dest
                            ELSE files.dest END,
                  last_seen=excluded.last_seen""",
                (h, size, src, dest, status, _now(), _now()))
            self.conn.commit()

    # -- corrections ------------------------------------------------------
    def correction(self, h: str) -> Optional[dict]:
        with self._lock:
            row = self.conn.execute(
                "SELECT fields FROM corrections WHERE hash=?", (h,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_correction(self, h: str, fields: dict):
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO corrections VALUES(?,?,?)",
                (h, json.dumps(fields), _now()))
            self.conn.commit()

    # -- author aliases ---------------------------------------------------
    def canonical_author(self, name: str) -> Optional[str]:
        with self._lock:
            row = self.conn.execute(
                "SELECT canonical FROM author_aliases WHERE variant_key=?",
                (norm_author_key(name),)).fetchone()
        return row[0] if row else None

    def add_alias(self, variant: str, canonical: str):
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO author_aliases VALUES(?,?,?)",
                (norm_author_key(variant), norm_ws(canonical), _now()))
            self.conn.commit()

    def reject_pair(self, a: str, b: str):
        ka, kb = sorted([norm_author_key(a), norm_author_key(b)])
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO author_rejects VALUES(?,?)", (ka, kb))
            self.conn.commit()

    def is_rejected(self, a: str, b: str) -> bool:
        ka, kb = sorted([norm_author_key(a), norm_author_key(b)])
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM author_rejects WHERE variant_key=? "
                "AND other_key=?", (ka, kb)).fetchone() is not None

    # -- journal / runs ---------------------------------------------------
    def log(self, run_id: str, action: str, src: str = "", dest: str = "",
            detail: str = ""):
        with self._lock:
            self.conn.execute(
                "INSERT INTO journal(run_id,ts,action,src,dest,detail) "
                "VALUES(?,?,?,?,?,?)",
                (run_id, _now(), action, src, dest, detail))
            self.conn.commit()

    def journal_tail(self, n: int = 200) -> list:
        with self._lock:
            rows = self.conn.execute(
                "SELECT ts,action,src,dest,detail FROM journal "
                "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [{"ts": r[0], "action": r[1], "src": r[2],
                 "dest": r[3], "detail": r[4]} for r in rows]

    def start_run(self, run_id: str, phase: str):
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",
                (run_id, _now(), None, phase, "{}"))
            self.conn.commit()

    def finish_run(self, run_id: str, stats: dict):
        with self._lock:
            self.conn.execute(
                "UPDATE runs SET finished=?, stats=? WHERE id=?",
                (_now(), json.dumps(stats), run_id))
            self.conn.commit()


# --------------------------------------------------------------------------
# Book plan model
# --------------------------------------------------------------------------

BAND_VERIFIED = "verified"
BAND_REVIEW = "review"
BAND_DUPLICATE = "duplicate"
BAND_QUARANTINE = "quarantine"
BAND_DONE = "done"
BAND_EXCLUDED = "excluded"


@dataclass
class FileEntry:
    src: str
    hash: str
    size: int
    ext: str


@dataclass
class BookPlan:
    id: str
    title: str = ""
    authors: list = field(default_factory=list)
    series: str = ""
    series_index: str = ""
    language: str = ""
    isbn: str = ""
    band: str = BAND_REVIEW
    confidence: float = 0.0
    sources: list = field(default_factory=list)
    files: list = field(default_factory=list)          # [FileEntry]
    dupes: list = field(default_factory=list)          # losing copies
    dest: str = ""
    note: str = ""
    approved: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


def copy_score(path: Path, size: int) -> float:
    """Which of two same-format copies is better?"""
    name = path.name.lower()
    score = size / 1e7
    if "retail" in name:
        score += 5
    if re.search(r"z-?lib|libgen|scan|ocr", name):
        score -= 2
    return score


# --------------------------------------------------------------------------
# OPF sidecar
# --------------------------------------------------------------------------

def write_opf(book: BookPlan, folder: Path):
    uid = str(uuid.uuid4())
    authors_xml = "\n    ".join(
        f'<dc:creator opf:file-as="{xml_escape(author_sort(a))}" '
        f'opf:role="aut">{xml_escape(a)}</dc:creator>'
        for a in (book.authors or ["Unknown"]))
    extra = ""
    if book.isbn:
        extra += (f'\n    <dc:identifier opf:scheme="ISBN">'
                  f'{xml_escape(book.isbn)}</dc:identifier>')
    if book.language:
        extra += (f'\n    <dc:language>{xml_escape(book.language)}'
                  f'</dc:language>')
    if book.series:
        extra += (f'\n    <meta name="calibre:series" '
                  f'content="{xml_escape(book.series)}"/>')
        if book.series_index:
            extra += (f'\n    <meta name="calibre:series_index" '
                      f'content="{xml_escape(book.series_index)}"/>')
    opf = f"""<?xml version='1.0' encoding='utf-8'?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uuid_id" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:identifier opf:scheme="uuid" id="uuid_id">{uid}</dc:identifier>
    <dc:title>{xml_escape(book.title or 'Unknown')}</dc:title>
    {authors_xml}{extra}
  </metadata>
</package>
"""
    (folder / "metadata.opf").write_text(opf, encoding="utf-8")


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------

class Engine:
    def __init__(self, source: Path, dest: Path, data_dir: Path,
                 online: bool = False):
        self.source = Path(source)
        self.dest = Path(dest)
        self.quarantine = self.dest / "_quarantine"
        self.dup_dir = self.dest / "_duplicates"
        self.db = DecisionsDB(Path(data_dir) / "organizer.db")
        self.online = online
        self.plans: dict[str, BookPlan] = {}
        self.state = {"phase": "idle", "progress": 0, "total": 0,
                      "message": "", "run_id": "", "counts": {}}
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._author_names: dict[str, dict] = {}   # key -> {name: count}

    # ---------------- scanning + planning -------------------------------

    def request_stop(self):
        self._stop.set()

    def _set(self, **kw):
        with self._lock:
            self.state.update(kw)

    def scan(self):
        run_id = time.strftime("%Y%m%d-%H%M%S")
        self._stop.clear()
        self.db.start_run(run_id, "scan")
        self._set(phase="scanning", progress=0, total=0, run_id=run_id,
                  message="Walking source tree…")
        paths = [p for p in self.source.rglob("*")
                 if p.is_file() and p.suffix.lower() in ALL_EXTS]
        self._set(total=len(paths))
        self.plans.clear()
        self._author_names.clear()
        by_book: dict[tuple, BookPlan] = {}
        hashes_this_run: dict[str, str] = {}     # hash -> plan id
        stats = {"files": 0, "skipped_done": 0, "exact_dupes": 0,
                 "quarantined": 0}

        for i, path in enumerate(paths):
            if self._stop.is_set():
                self._set(phase="idle", message="Stopped.")
                return
            self._set(progress=i + 1,
                      message=f"Scanning {path.name}")
            stats["files"] += 1

            # zero-byte -> quarantine plan
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size == 0:
                self._quarantine_plan(path, "zero-byte file")
                stats["quarantined"] += 1
                continue

            # incremental: cheap path check before hashing
            h = self.db.path_unchanged(path)
            if h is None:
                try:
                    h = sha256_file(path)
                except OSError:
                    self._quarantine_plan(path, "unreadable")
                    stats["quarantined"] += 1
                    continue
                self.db.remember_path(path, h)

            prev = self.db.file_status(h)
            if prev and prev[0] == BAND_DONE:
                stats["skipped_done"] += 1
                continue
            if h in hashes_this_run:
                plan = self.plans[hashes_this_run[h]]
                plan.dupes.append(asdict(FileEntry(str(path), h, size,
                                                   path.suffix.lower())))
                plan.note = (plan.note + " | exact duplicate: "
                             + path.name).strip(" |")
                stats["exact_dupes"] += 1
                continue

            entry = FileEntry(str(path), h, size, path.suffix.lower())
            meta = self._resolve(path)
            if meta is None:      # corrupt epub etc.
                self._quarantine_plan(path, "corrupt / unreadable metadata "
                                            "container")
                stats["quarantined"] += 1
                continue

            key = (norm_author_key(meta.authors[0]) if meta.authors else "",
                   title_key(meta.title))
            plan = by_book.get(key)
            if plan is None:
                plan = BookPlan(id=uuid.uuid4().hex[:12])
                by_book[key] = plan
                self.plans[plan.id] = plan
                plan.title = meta.title
                plan.authors = meta.authors or ["Unknown"]
                plan.series, plan.series_index = meta.series, meta.series_index
                plan.language, plan.isbn = meta.language, meta.isbn
                plan.confidence = meta.confidence
                plan.sources = [meta.source]
            else:
                plan.confidence = max(plan.confidence, meta.confidence)
                if meta.source not in plan.sources:
                    plan.sources.append(meta.source)
                for f_attr in ("series", "series_index", "isbn", "language"):
                    if not getattr(plan, f_attr) and getattr(meta, f_attr):
                        setattr(plan, f_attr, getattr(meta, f_attr))

            # same-format collision -> best copy wins
            existing = next((f for f in plan.files
                             if f["ext"] == entry.ext), None)
            if existing:
                if (copy_score(path, size)
                        > copy_score(Path(existing["src"]), existing["size"])):
                    plan.dupes.append(existing)
                    plan.files.remove(existing)
                    plan.files.append(asdict(entry))
                else:
                    plan.dupes.append(asdict(entry))
            else:
                plan.files.append(asdict(entry))
            hashes_this_run[h] = plan.id

            for a in plan.authors:
                k = norm_author_key(a)
                self._author_names.setdefault(k, {})
                self._author_names[k][a] = self._author_names[k].get(a, 0) + 1

        # finalize: corrections, aliases, bands, destinations
        self._set(message="Applying remembered decisions…")
        for plan in self.plans.values():
            self._apply_saved_decisions(plan)
            self._band(plan)
            self._compute_dest(plan)
        counts = self._counts()
        stats.update(counts)
        self.db.finish_run(run_id, stats)
        self._set(phase="planned", message="Plan ready.", counts=counts)

    def _resolve(self, path: Path) -> Optional[Meta]:
        embedded = read_embedded(path)
        if embedded is None and path.suffix.lower() == ".epub":
            # distinguish "no metadata" from "corrupt zip"
            try:
                with zipfile.ZipFile(path):
                    pass
            except Exception:
                return None
        folder = infer_from_path(path, self.source)
        fname = infer_from_filename(path)
        fname = _fix_ambiguous_order(fname,
                                     [m for m in (embedded, folder) if m])
        candidates = [m for m in (embedded, folder, fname) if m]
        best = max(candidates, key=lambda m: m.confidence)
        merged = Meta(**asdict(best))
        for m in candidates:
            for f_attr in ("series", "series_index", "isbn", "language"):
                if not getattr(merged, f_attr) and getattr(m, f_attr):
                    setattr(merged, f_attr, getattr(m, f_attr))
            if not merged.authors and m.authors:
                merged.authors = m.authors
                merged.confidence = min(merged.confidence, 0.5)
        # agreement bonus
        agree = sum(1 for m in candidates if m is not best
                    and title_key(m.title) == title_key(merged.title)
                    and m.title)
        merged.confidence = min(1.0, merged.confidence + 0.1 * agree)
        merged.sources = [m.source for m in candidates]  # type: ignore
        if self.online and merged.confidence < 0.85:
            ol = online_lookup(merged)
            if ol:
                if title_key(ol.title) == title_key(merged.title):
                    merged.confidence = max(merged.confidence, ol.confidence)
                merged.title = ol.title or merged.title
                merged.authors = ol.authors or merged.authors
                merged.isbn = merged.isbn or ol.isbn
                merged.language = merged.language or ol.language
        merged.title = clean_title(merged.title)
        merged.authors = [norm_ws(a) for a in merged.authors if norm_ws(a)]
        return merged

    def _apply_saved_decisions(self, plan: BookPlan):
        # author aliases first
        fixed = []
        for a in plan.authors:
            fixed.append(self.db.canonical_author(a) or a)
        plan.authors = fixed or ["Unknown"]
        # per-book corrections (keyed by primary file hash)
        if plan.files:
            corr = self.db.correction(plan.files[0]["hash"])
            if corr:
                for k, v in corr.items():
                    if hasattr(plan, k):
                        setattr(plan, k, v)
                plan.confidence = 1.0
                plan.note = (plan.note + " | correction applied").strip(" |")

    def _band(self, plan: BookPlan):
        if plan.band == BAND_QUARANTINE:
            return
        if plan.confidence >= 0.75 and plan.title and \
                plan.authors and plan.authors != ["Unknown"]:
            plan.band = BAND_VERIFIED
        else:
            plan.band = BAND_REVIEW

    def _compute_dest(self, plan: BookPlan):
        author = safe_component(plan.authors[0] if plan.authors
                                else "Unknown")
        title = safe_component(plan.title or "Unknown")
        if plan.series:
            idx = plan.series_index or "1"
            try:
                idx = f"{int(float(idx)):02d}"
            except ValueError:
                idx = safe_component(idx, 6)
            folder = (Path(author) / safe_component(plan.series)
                      / f"{idx} - {title}")
        else:
            folder = Path(author) / title
        plan.dest = str(folder)

    def _quarantine_plan(self, path: Path, reason: str):
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        plan = BookPlan(id=uuid.uuid4().hex[:12], title=path.stem,
                        band=BAND_QUARANTINE, note=reason)
        plan.files.append(asdict(FileEntry(str(path), "", size,
                                           path.suffix.lower())))
        self.plans[plan.id] = plan

    # ---------------- author merge suggestions ---------------------------

    def author_suggestions(self, limit: int = 200) -> list:
        keys = list(self._author_names.keys())
        groups, used = [], set()
        for i, k1 in enumerate(keys):
            if k1 in used:
                continue
            group = {k1}
            for k2 in keys[i + 1:]:
                if k2 in used or k2 in group:
                    continue
                n1 = max(self._author_names[k1], key=self._author_names[k1].get)
                n2 = max(self._author_names[k2], key=self._author_names[k2].get)
                if self.db.is_rejected(n1, n2):
                    continue
                if self._authors_similar(k1, k2):
                    group.add(k2)
            if len(group) > 1:
                used |= group
                variants = []
                for k in group:
                    for name, cnt in self._author_names[k].items():
                        variants.append({"name": name, "count": cnt})
                variants.sort(key=lambda v: -v["count"])
                groups.append({"canonical": variants[0]["name"],
                               "variants": variants})
            if len(groups) >= limit:
                break
        return groups

    @staticmethod
    def _first_names_compatible(t1: list, t2: list) -> bool:
        """Two author keys that share a last name: could the first names be
        the same person? Initials, prefixes and small typos pass; two
        different full first names (john / jane) do not."""
        f1, f2 = t1[0], t2[0]
        if len(f1) == 1 or len(f2) == 1:               # "s king" ~ "stephen king"
            return True
        if f1.startswith(f2) or f2.startswith(f1):     # "jon" ~ "jonathan"
            return True
        for a, rest in ((f1, t2), (f2, t1)):           # "jrr" ~ "john r r"
            if len(a) >= 2 and a == "".join(t[0] for t in rest[:len(a)]):
                return True
        return SequenceMatcher(None, f1, f2).ratio() >= 0.8   # "stephan" ~ "stephen"

    @staticmethod
    def _authors_similar(k1: str, k2: str) -> bool:
        if k1 == k2:
            return True
        t1, t2 = k1.split(), k2.split()
        if not t1 or not t2:
            return False
        if t1[-1] != t2[-1]:                       # last names must match
            if SequenceMatcher(None, t1[-1], t2[-1]).ratio() < 0.92:
                return False
        # first token: initial-vs-full ("j" vs "john", "jrr" vs "john r r")
        f1, f2 = t1[0], t2[0]
        if f1 and f2 and (f1[0] != f2[0]):
            return False
        if not Engine._first_names_compatible(t1, t2):
            return False                  # "John Smith" is not "Jane Smith"
        return SequenceMatcher(None, k1, k2).ratio() >= 0.72 or \
            f1.startswith(f2) or f2.startswith(f1)

    def merge_authors(self, canonical: str, variants: list):
        canonical = norm_ws(canonical)
        for v in variants:
            self.db.add_alias(v, canonical)
        # apply to current plans immediately
        vkeys = {norm_author_key(v) for v in variants}
        for plan in self.plans.values():
            changed = False
            plan_authors = []
            for a in plan.authors:
                if norm_author_key(a) in vkeys:
                    plan_authors.append(canonical)
                    changed = True
                else:
                    plan_authors.append(a)
            if changed:
                plan.authors = plan_authors
                self._compute_dest(plan)

    # ---------------- apply ----------------------------------------------

    def apply(self):
        run_id = self.state.get("run_id") or time.strftime("%Y%m%d-%H%M%S")
        self._stop.clear()
        self.db.start_run(run_id + "-apply", "apply")
        todo = [p for p in self.plans.values()
                if (p.band == BAND_VERIFIED or
                    (p.band == BAND_REVIEW and p.approved))]
        qtodo = [p for p in self.plans.values()
                 if p.band == BAND_QUARANTINE]
        self._set(phase="applying", progress=0,
                  total=len(todo) + len(qtodo), message="Copying…")
        stats = {"staged": 0, "dup_copies": 0, "quarantined": 0,
                 "errors": 0}
        done = 0
        for plan in todo:
            if self._stop.is_set():
                break
            done += 1
            self._set(progress=done, message=f"Staging {plan.title[:60]}")
            try:
                folder = long_path(self.dest / plan.dest)
                folder.mkdir(parents=True, exist_ok=True)
                base = safe_component(
                    f"{plan.title} - {plan.authors[0]}"
                    if plan.authors else plan.title)
                for f in plan.files:
                    src = Path(f["src"])
                    target = folder / f"{base}{f['ext']}"
                    if not target.exists():
                        shutil.copy2(src, target)
                    shown = _plain(target)
                    self.db.upsert_file(f["hash"], f["size"], f["src"],
                                        BAND_DONE, shown)
                    self.db.log(run_id, "copy", f["src"], shown)
                    stats["staged"] += 1
                for f in plan.dupes:
                    dupdest = self.dup_dir / Path(f["src"]).name
                    self.db.upsert_file(f.get("hash", ""), f["size"],
                                        f["src"], BAND_DUPLICATE,
                                        str(dupdest))
                    self.db.log(run_id, "duplicate-skip", f["src"],
                                "", "kept better copy")
                    stats["dup_copies"] += 1
                write_opf(plan, folder)
                if plan.files:
                    self.db.save_correction(plan.files[0]["hash"], {
                        "title": plan.title, "authors": plan.authors,
                        "series": plan.series,
                        "series_index": plan.series_index})
                plan.band = BAND_DONE
            except Exception as exc:            # keep going, log it
                stats["errors"] += 1
                plan.note = (plan.note + f" | apply error: {exc}").strip(" |")
                self.db.log(run_id, "error", plan.files[0]["src"]
                            if plan.files else "", "", str(exc))
        for plan in qtodo:
            if self._stop.is_set():
                break
            done += 1
            self._set(progress=done, message="Quarantining…")
            try:
                long_path(self.quarantine).mkdir(parents=True, exist_ok=True)
                for f in plan.files:
                    src = Path(f["src"])
                    target = long_path(self.quarantine) / src.name
                    if not target.exists():
                        shutil.copy2(src, target)
                    self.db.log(run_id, "quarantine", f["src"],
                                _plain(target), plan.note)
                    stats["quarantined"] += 1
                plan.band = BAND_DONE
            except Exception as exc:
                stats["errors"] += 1
                self.db.log(run_id, "error", "", "", str(exc))
        self.db.finish_run(run_id + "-apply", stats)
        self._set(phase="done", message="Apply complete.",
                  counts=self._counts(), apply_stats=stats)

    # ---------------- queries --------------------------------------------

    def _counts(self) -> dict:
        c: dict[str, int] = {}
        for p in self.plans.values():
            c[p.band] = c.get(p.band, 0) + 1
        return c

    def items(self, band: str = "", query: str = "",
              page: int = 1, per_page: int = 100) -> dict:
        rows = list(self.plans.values())
        if band:
            rows = [p for p in rows if p.band == band]
        if query:
            q = query.lower()
            rows = [p for p in rows
                    if q in p.title.lower()
                    or any(q in a.lower() for a in p.authors)
                    or q in p.series.lower()]
        rows.sort(key=lambda p: ((p.authors[0] if p.authors else "").lower(),
                                 p.title.lower()))
        total = len(rows)
        start = (page - 1) * per_page
        return {"total": total, "page": page, "per_page": per_page,
                "items": [p.to_dict() for p in rows[start:start + per_page]]}

    def update_item(self, pid: str, fields: dict) -> Optional[dict]:
        plan = self.plans.get(pid)
        if not plan:
            return None
        for k in ("title", "authors", "series", "series_index"):
            if k in fields:
                v = fields[k]
                if k == "authors" and isinstance(v, str):
                    v = [x.strip() for x in v.split("&") if x.strip()]
                setattr(plan, k, v)
        plan.confidence = 1.0
        plan.band = BAND_VERIFIED if plan.band != BAND_QUARANTINE \
            else plan.band
        self._compute_dest(plan)
        if plan.files:
            self.db.save_correction(plan.files[0]["hash"], {
                "title": plan.title, "authors": plan.authors,
                "series": plan.series, "series_index": plan.series_index})
        return plan.to_dict()

    def set_approved(self, pid: str, approved: bool) -> Optional[dict]:
        plan = self.plans.get(pid)
        if not plan:
            return None
        plan.approved = approved
        return plan.to_dict()

    def exclude(self, pid: str) -> Optional[dict]:
        plan = self.plans.get(pid)
        if not plan:
            return None
        plan.band = BAND_EXCLUDED
        return plan.to_dict()
