"""Self-contained tests: python tests/test_cleaner.py  (no pytest needed)."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_epub(path, title, author):
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title>'
           f'<dc:creator>{author}</dc:creator></metadata></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf", opf)


def test_safe_component():
    for bad in ("CON", "nul.txt", "Com1", "LPT9", "aux"):
        check(f"reserved name {bad}", not core.safe_component(bad).split(".")[0].upper()
              in core._WIN_RESERVED)
    check("slashes", core.safe_component("a/b\\c") == "a-b-c")
    check("illegal chars", core.safe_component('What?<>:"|*') == "What")
    check("trailing dots", not core.safe_component("Dune. .").endswith("."))
    check("empty", core.safe_component("...") == "Unknown")
    check("plain path", core._plain("\\\\?\\C:\\x") == "C:\\x"
          and core._plain("\\\\?\\UNC\\srv\\sh") == "\\\\srv\\sh")


def test_engine_end_to_end(tmp):
    src, dest, data = tmp / "src", tmp / "dest", tmp / "data"
    (src / "junk").mkdir(parents=True)
    make_epub(src / "junk" / "a.epub", "Dune", "Frank Herbert")
    (src / "copy.epub").write_bytes((src / "junk" / "a.epub").read_bytes())  # exact dupe
    make_epub(src / "b.epub", "CON", "Some Author")
    eng = core.Engine(src, dest, data)
    eng.scan()
    check("scan finished", eng.state["phase"] in ("scanned", "ready", "done", "review")
          or eng.state["phase"] != "scanning", eng.state)
    for p in eng.plans.values():
        p.approved = True
    eng.apply()
    eng.db.conn.close()          # Windows cannot delete an open database
    opfs = list(dest.rglob("metadata.opf"))
    check("opf written", len(opfs) >= 2, str(opfs))
    check("source untouched", (src / "b.epub").exists() and (src / "copy.epub").exists())
    names = [p.name for p in dest.rglob("*") if p.is_dir()]
    check("reserved folder avoided", "CON" not in names, str(names))


def load_launcher():
    path = ROOT / "calibre_library_cleaner.pyw"
    loader = importlib.machinery.SourceFileLoader("cleaner_launcher", str(path))
    spec = importlib.util.spec_from_loader("cleaner_launcher", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_launcher(tmp):
    m = load_launcher()
    os.environ["APPDATA"] = str(tmp / "appdata")
    s = m.load_settings()
    check("default settings", s["port"] == 8720 and s["source"] == "")
    m.save_settings({**s, "source": "X"})
    check("settings round trip", m.load_settings()["source"] == "X")
    src, dest = tmp / "ls", tmp / "ld"
    src.mkdir()
    make_epub(src / "x.epub", "Emma", "Jane Austen")
    c = m.ServerController()
    for bad in (dict(source="", dest=str(dest)), dict(source=str(tmp / "nope"), dest=str(dest)),
                dict(source=str(src), dest=str(src)), dict(source=str(src), dest=str(dest), port=80)):
        try:
            c.start(data=str(tmp / "ldata"), **bad)
            check("validation rejects " + str(bad)[:30], False)
            c.stop()
        except ValueError:
            check("validation rejects " + str(bad)[:30], True)
    port = 18721
    c.start(str(src), str(dest), str(tmp / "ldata"), port=port)
    time.sleep(0.5)
    html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
    check("UI served", "Calibre Library Cleaner" in html)
    st = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5))
    check("status uses configured folders", st.get("source") == str(src), st)
    ico = urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=5).read()
    check("favicon served", len(ico) > 100)
    c.stop()
    check("stopped", not c.running)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)
        check("port released after stop", False)
    except Exception:
        check("port released after stop", True)
    c.start(str(src), str(dest), str(tmp / "ldata"), port=port)      # restart works
    time.sleep(0.3)
    check("restart", c.running)
    c.stop()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        t = Path(d)
        test_safe_component()
        test_engine_end_to_end(t)
        test_launcher(t)
    print("\nALL PASSED" if not FAILS else f"\nFAILED: {FAILS}")
    sys.exit(1 if FAILS else 0)
