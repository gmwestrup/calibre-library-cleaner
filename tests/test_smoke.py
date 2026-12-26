"""Smoke tests - plain asserts, no pytest.   Run:  python tests/test_smoke.py

Needs the app's requirements installed (pip install -r docker/requirements.txt).
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "windows"))      # identical to docker/ (tested below)
import core  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"   {extra}" if (extra and not cond) else ""))
    if not cond:
        FAILS.append(name)


def make_epub(path, title, author, series=None, index=None):
    meta = ""
    if series:
        meta = (f'<meta name="calibre:series" content="{series}"/>'
                f'<meta name="calibre:series_index" content="{index or 1}"/>')
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>{meta}'
           '</metadata></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf", opf)


# --------------------------------------------------------------------------
# Versions, editions, docs
# --------------------------------------------------------------------------

def version_of(path):
    m = re.search(r'^__version__ = "([^"]+)"', Path(path).read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def test_versions_and_editions():
    dv, wv = version_of(ROOT / "docker/core.py"), version_of(ROOT / "windows/core.py")
    check("docker and windows versions agree", dv == wv and dv, f"{dv} vs {wv}")
    check("version is X.Y.Z", bool(re.fullmatch(r"\d+\.\d+\.\d+", dv or "")))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(r"badge/version-(\d+\.\d+\.\d+)-", readme)
    check("README badge matches version", bool(m) and m.group(1) == dv, str(m and m.group(1)))
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    check("CHANGELOG has a section for the version", f"## [{dv}]" in log)
    check("CHANGELOG has an Unreleased section", "## [Unreleased]" in log)
    for rel in ("core.py", "app.py", "requirements.txt", "assets/icon.ico",
                "assets/icon.svg", "assets/icon-small.svg"):
        a, b = ROOT / "docker" / rel, ROOT / "windows" / rel
        check(f"editions byte-identical: {rel}", a.read_bytes() == b.read_bytes())


def test_compiles():
    files = [*ROOT.glob("docker/*.py"), *ROOT.glob("windows/*.py"), ROOT / "windows/calibre_library_cleaner.pyw",
             *ROOT.glob("tools/*.py"), *ROOT.glob("tests/*.py")]
    ok = True
    for f in files:
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")   # writes nothing
        except SyntaxError as exc:
            ok = False
            print(f, exc)
    check(f"byte-compiles ({len(files)} files)", ok)


# --------------------------------------------------------------------------
# Core logic
# --------------------------------------------------------------------------

def test_names_and_titles():
    k = core.norm_author_key
    check("author key: 'Last, First' == 'First Last'", k("King, Stephen") == k("Stephen King"))
    check("author key: initials spacing", k("J.R.R. Tolkien") == k("Tolkien, J. R. R."))
    check("author key: different people differ", k("John Smith") != k("Jane Smith"))
    check("author_sort", core.author_sort("Stephen King") == "King, Stephen")
    check("title key ignores leading article and case",
          core.title_key("Stand, The") == core.title_key("the stand"))
    check("title key keeps different books apart",
          core.title_key("The Stand") != core.title_key("The Standing"))
    check("clean_title strips junk tags", core.clean_title("The Stand (Retail) [epub]") == "The Stand")
    check("find_isbn", core.find_isbn("urn:isbn:9780307743657") == "9780307743657")
    check("find_isbn rejects short numbers", core.find_isbn("12345") is None)


def test_author_similarity_must_not_merge():
    sim = core.Engine._authors_similar
    check("similar: 'S. King' ~ 'Stephen King'", sim(core.norm_author_key("S. King"),
                                                    core.norm_author_key("Stephen King")))
    check("NOT similar: John Smith vs Jane Smith",
          not sim(core.norm_author_key("John Smith"), core.norm_author_key("Jane Smith")))
    check("NOT similar: different last names",
          not sim(core.norm_author_key("Jane Austen"), core.norm_author_key("Jane Eyre")))


def test_windows_safe_names():
    for bad in ("CON", "nul.txt", "Com1", "LPT9", "aux"):
        check(f"reserved name '{bad}' avoided",
              core.safe_component(bad).split(".")[0].upper() not in core._WIN_RESERVED)
    check("slashes", core.safe_component("a/b\\c") == "a-b-c")
    check("illegal characters", core.safe_component('What?<>:"|*') == "What")
    check("trailing dots/spaces", not core.safe_component("Dune. .").endswith("."))
    check("empty becomes Unknown", core.safe_component("...") == "Unknown")
    check("long-path prefix is removed for display",
          core._plain("\\\\?\\C:\\x") == "C:\\x" and core._plain("\\\\?\\UNC\\srv\\sh") == "\\\\srv\\sh")


# --------------------------------------------------------------------------
# Engine end to end
# --------------------------------------------------------------------------

def test_engine(tmp):
    src, dest, data = tmp / "src", tmp / "dest", tmp / "data"
    (src / "junk").mkdir(parents=True)
    make_epub(src / "junk" / "a.epub", "Dune", "Frank Herbert")
    (src / "copy.epub").write_bytes((src / "junk" / "a.epub").read_bytes())    # exact duplicate
    make_epub(src / "con.epub", "CON", "Some Author")                            # reserved name
    make_epub(src / "s1.epub", "Alice in Wonderland", "Lewis Carroll", "Alice", 1)
    make_epub(src / "j1.epub", "Emma", "Jane Austen")
    make_epub(src / "j2.epub", "Persuasion", "J. Austen")
    make_epub(src / "x1.epub", "Book A", "John Smith")
    make_epub(src / "x2.epub", "Book B", "Jane Smith")
    (src / "empty.epub").write_bytes(b"")                                        # corrupt
    before = sorted((p.name, p.stat().st_size) for p in src.rglob("*") if p.is_file())
    eng = core.Engine(src, dest, data)
    eng.scan()
    plans = list(eng.plans.values())
    check("scan found books", len(plans) >= 6, str(len(plans)))
    check("exact duplicate recorded, not staged twice",
          sum(len(p.dupes) for p in plans) >= 1)
    check("empty file is quarantined",
          any(p.band == core.BAND_QUARANTINE for p in plans))
    names = {n for g in eng.author_suggestions() for n in (v["name"] for v in g["variants"])}
    check("author variants suggested for merge", {"Jane Austen", "J. Austen"} <= names, str(names))
    check("NOT suggested: John Smith with Jane Smith",
          not ({"John Smith", "Jane Smith"} <= names))
    for p in plans:
        p.approved = True
    eng.apply()
    eng.db.conn.close()      # Windows cannot delete an open database
    check("metadata.opf written for each staged book",
          len(list(dest.rglob("metadata.opf"))) >= 5)
    check("series folder built", any(p.name == "Alice" for p in dest.rglob("*") if p.is_dir()))
    check("no reserved folder name created",
          "CON" not in [p.name for p in dest.rglob("*") if p.is_dir()])
    after = sorted((p.name, p.stat().st_size) for p in src.rglob("*") if p.is_file())
    check("source folder untouched", before == after)


# --------------------------------------------------------------------------
# Windows launcher (server start/stop, no window)
# --------------------------------------------------------------------------

def load_launcher():
    path = ROOT / "windows" / "calibre_library_cleaner.pyw"
    loader = importlib.machinery.SourceFileLoader("cleaner_launcher", str(path))
    spec = importlib.util.spec_from_loader("cleaner_launcher", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_launcher(tmp):
    m = load_launcher()
    os.environ["APPDATA"] = str(tmp / "appdata")
    s = m.load_settings()
    check("launcher default settings", s["port"] == 8720 and s["source"] == "")
    m.save_settings({**s, "source": "X"})
    check("launcher settings round trip", m.load_settings()["source"] == "X")
    src, dest = tmp / "ls", tmp / "ld"
    src.mkdir()
    make_epub(src / "x.epub", "Emma", "Jane Austen")
    c = m.ServerController()
    bad_cases = (dict(source="", dest=str(dest)),
                 dict(source=str(tmp / "nope"), dest=str(dest)),
                 dict(source=str(src), dest=str(src)),
                 dict(source=str(src), dest=str(dest), port=80))
    for i, bad in enumerate(bad_cases):
        try:
            c.start(data=str(tmp / "ldata"), **bad)
            c.stop()
            check(f"launcher rejects bad input #{i + 1}", False)
        except ValueError:
            check(f"launcher rejects bad input #{i + 1}", True)
    port = 18721
    c.start(str(src), str(dest), str(tmp / "ldata"), port=port)
    time.sleep(0.5)
    base = f"http://127.0.0.1:{port}"
    html = urllib.request.urlopen(base + "/", timeout=5).read().decode()
    check("web UI served", "Calibre Library Cleaner" in html)
    st = json.load(urllib.request.urlopen(base + "/api/state", timeout=5))
    check("status shows the chosen folders", st.get("source") == str(src), str(st))
    check("favicon served", len(urllib.request.urlopen(base + "/favicon.ico", timeout=5).read()) > 100)
    c.stop()
    check("server stopped", not c.running)
    try:
        urllib.request.urlopen(base + "/", timeout=2)
        check("port released after stop", False)
    except Exception:
        check("port released after stop", True)
    c.start(str(src), str(dest), str(tmp / "ldata"), port=port)
    time.sleep(0.3)
    check("server restarts", c.running)
    c.stop()


if __name__ == "__main__":
    test_versions_and_editions()
    test_compiles()
    test_names_and_titles()
    test_author_similarity_must_not_merge()
    test_windows_safe_names()
    d = tempfile.mkdtemp()
    try:
        t = Path(d)
        test_engine(t)
        test_launcher(t)
    finally:
        shutil.rmtree(d, ignore_errors=True)      # Windows may still hold files
    print("\nALL PASSED" if not FAILS else f"\nFAILED ({len(FAILS)}): {FAILS}")
    sys.exit(1 if FAILS else 0)
