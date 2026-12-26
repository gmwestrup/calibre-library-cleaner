"""
Calibre Library Cleaner - Windows edition
=========================================
A small desktop launcher around the same engine and web UI that runs in
Docker. Pick your folders, press Start, and the cleaner opens in your
browser at http://127.0.0.1:<port>. Everything stays on this PC.

    Double-click this file (needs Python 3.12 + `py -m pip install -r
    requirements.txt`), or use the ready-made CalibreLibraryCleaner.exe
    from the GitHub Releases page.

Command line (no window):
    CalibreLibraryCleaner.exe --headless --source C:\\path\\to\\messy-books ^
        --dest C:\\path\\to\\staged-books [--data DIR] [--port 8720] [--online]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path

APP_NAME = "Calibre Library Cleaner"


# --------------------------------------------------------------------------
# Settings (per-user, never inside the program folder)
# --------------------------------------------------------------------------

def settings_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "CalibreLibraryCleaner"


def load_settings() -> dict:
    d = {"source": "", "dest": "", "data": str(settings_dir() / "data"),
         "port": 8720, "online": False}
    try:
        d.update(json.loads((settings_dir() / "settings.json")
                            .read_text(encoding="utf-8")))
    except Exception:
        pass
    return d


def save_settings(d: dict) -> None:
    try:
        settings_dir().mkdir(parents=True, exist_ok=True)
        (settings_dir() / "settings.json").write_text(
            json.dumps(d, indent=2), encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------
# Server controller (no GUI code, so it can be tested headless)
# --------------------------------------------------------------------------

class ServerController:
    HOST = "127.0.0.1"          # local only - never exposed to the network

    def __init__(self):
        self._server = None
        self._thread: threading.Thread | None = None
        self.port = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def url(self) -> str:
        return f"http://{self.HOST}:{self.port}"

    def start(self, source, dest, data, port=8720, online=False):
        if self.running:
            raise RuntimeError("Already running.")
        for label, val in (("Source", source), ("Destination", dest)):
            if not str(val).strip():
                raise ValueError(f"{label} folder is not set.")
        if not Path(source).is_dir():
            raise ValueError(f"Source folder not found: {source}")
        Path(dest).mkdir(parents=True, exist_ok=True)
        Path(data).mkdir(parents=True, exist_ok=True)
        try:
            same = Path(source).resolve() == Path(dest).resolve()
        except OSError:
            same = False
        if same:
            raise ValueError("Source and destination must be different folders.")
        port = int(port)
        if not 1024 <= port <= 65535:
            raise ValueError("Port must be between 1024 and 65535.")

        os.environ.update(SOURCE_DIR=str(source), DEST_DIR=str(dest),
                          DATA_DIR=str(data),
                          ONLINE_LOOKUP="1" if online else "0")
        import app as webapp                      # imported lazily
        from waitress import create_server
        webapp.configure(source, dest, data, online)
        self._server = create_server(webapp.app, host=self.HOST, port=port,
                                     threads=8)
        self.port = port
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()

    def stop(self):
        if self._server is not None:
            try:
                import app as webapp
                webapp.engine.request_stop()
                webapp.engine.db.conn.close()      # release organizer.db
            except Exception:
                pass
            self._server.close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server, self._thread = None, None


# --------------------------------------------------------------------------
# Window
# --------------------------------------------------------------------------

def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from core import __version__

    ctl = ServerController()
    cfg = load_settings()

    root = tk.Tk()
    root.title(f"{APP_NAME} v{__version__}")
    root.resizable(False, False)
    try:
        here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        root.iconbitmap(str(here / "assets" / "icon.ico"))
    except Exception:
        pass

    frm = ttk.Frame(root, padding=14)
    frm.grid()
    vars_ = {k: tk.StringVar(value=str(cfg.get(k, "")))
             for k in ("source", "dest", "data", "port")}
    online = tk.BooleanVar(value=bool(cfg.get("online")))
    status = tk.StringVar(value="Stopped.")

    def pick(key):
        d = filedialog.askdirectory(initialdir=vars_[key].get() or None,
                                    title="Choose folder")
        if d:
            vars_[key].set(os.path.normpath(d))

    rows = [("Messy books (read only)", "source"),
            ("Clean output folder", "dest"),
            ("Decisions database folder", "data")]
    for i, (label, key) in enumerate(rows):
        ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=vars_[key], width=52).grid(
            row=i, column=1, padx=6)
        ttk.Button(frm, text="Browse...", command=lambda k=key: pick(k)).grid(
            row=i, column=2)

    ttk.Label(frm, text="Port").grid(row=3, column=0, sticky="w", pady=3)
    ttk.Entry(frm, textvariable=vars_["port"], width=8).grid(
        row=3, column=1, sticky="w", padx=6)
    ttk.Checkbutton(frm, text="Allow Google Books lookups (sends titles "
                    "to Google)", variable=online).grid(
        row=4, column=0, columnspan=3, sticky="w", pady=3)

    btns = ttk.Frame(frm)
    btns.grid(row=5, column=0, columnspan=3, pady=(10, 4), sticky="w")
    start_b = ttk.Button(btns, text="Start")
    stop_b = ttk.Button(btns, text="Stop", state="disabled")
    open_b = ttk.Button(btns, text="Open in browser", state="disabled")
    for b in (start_b, stop_b, open_b):
        b.pack(side="left", padx=(0, 8))
    ttk.Label(frm, textvariable=status, foreground="#2e6f6c").grid(
        row=6, column=0, columnspan=3, sticky="w")

    def set_running(on: bool):
        start_b.config(state="disabled" if on else "normal")
        stop_b.config(state="normal" if on else "disabled")
        open_b.config(state="normal" if on else "disabled")

    def do_start():
        try:
            ctl.start(vars_["source"].get().strip(),
                      vars_["dest"].get().strip(),
                      vars_["data"].get().strip(),
                      vars_["port"].get().strip() or 8720, online.get())
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return
        save_settings({**{k: v.get() for k, v in vars_.items()},
                       "port": int(vars_["port"].get() or 8720),
                       "online": online.get()})
        set_running(True)
        status.set(f"Running at {ctl.url()}")
        webbrowser.open(ctl.url())

    def do_stop():
        ctl.stop()
        set_running(False)
        status.set("Stopped.")

    def on_close():
        if ctl.running and not messagebox.askyesno(
                APP_NAME, "The cleaner is running. Stop it and quit?"):
            return
        ctl.stop()
        root.destroy()

    start_b.config(command=do_start)
    stop_b.config(command=do_stop)
    open_b.config(command=lambda: webbrowser.open(ctl.url()))
    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


def run_headless(args) -> int:
    cfg = load_settings()
    ctl = ServerController()
    ctl.start(args.source or cfg["source"], args.dest or cfg["dest"],
              args.data or cfg["data"], args.port or cfg["port"],
              args.online or cfg["online"])
    print(f"{APP_NAME} running at {ctl.url()}  (Ctrl+C to stop)")
    try:
        while ctl.running:
            ctl._thread.join(timeout=1)
    except KeyboardInterrupt:
        pass
    ctl.stop()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=APP_NAME)
    ap.add_argument("--headless", action="store_true",
                    help="run without a window")
    ap.add_argument("--source")
    ap.add_argument("--dest")
    ap.add_argument("--data")
    ap.add_argument("--port", type=int)
    ap.add_argument("--online", action="store_true")
    args = ap.parse_args(argv)
    if args.headless:
        return run_headless(args)
    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
