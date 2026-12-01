"""Local web GUI: `bmwsvc gui`.

Serves one page on 127.0.0.1 and a small JSON API. Every API call must
carry the per-run token embedded in the page (X-Token header), so other
websites open in the same browser cannot drive the tool.
"""

from __future__ import annotations

import json
import secrets
import threading
import webbrowser
from dataclasses import asdict
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from ..service import (SERVICE_TYPES, Backend, CarBackend, DemoBackend,
                       NotSupported, ServiceEntry, Snapshot, ValidationError,
                       audit, check_new_entry, write_backup)


def data_dir() -> Path:
    """Documents\\bmwsvc (or ~/bmwsvc): backups, audit log, captures."""
    docs = Path.home() / "Documents"
    d = (docs if docs.is_dir() else Path.home()) / "bmwsvc"
    d.mkdir(parents=True, exist_ok=True)
    return d


class App:
    def __init__(self, mode: str = "car", host: str | None = None, bind: str = "",
                 folder: Path | None = None):
        self.folder = folder or data_dir()
        self.mode, self.host, self.bind = mode, host, bind
        self.backend: Backend = self._make_backend(mode)
        self.backup_dir = str(self.folder / "backups")
        self.audit_path = str(self.folder / "audit.log")
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.vehicle = None
        self.snapshot: Snapshot | None = None

    def _make_backend(self, mode: str) -> Backend:
        if mode == "demo":
            return DemoBackend()
        return CarBackend(host=self.host, bind=self.bind,
                          capture=str(self.folder / "capture.jsonl"))

    # API -------------------------------------------------------------------
    def api(self, name: str, body: dict) -> dict:
        with self.lock:
            if name == "info":
                return {"types": SERVICE_TYPES, "mode": self.mode,
                        "folder": str(self.folder)}
            if name == "connect":
                mode = body.get("mode", self.mode)
                if mode not in ("demo", "car"):
                    raise ValidationError("mode must be demo or car")
                if mode != self.mode:
                    self.backend.close()
                    self.mode, self.backend = mode, self._make_backend(mode)
                self.vehicle = None
                self.vehicle = self.backend.connect()
                self.snapshot = None
                return {"vehicle": asdict(self.vehicle)}
            if self.vehicle is None:
                raise ValidationError("connect to a vehicle first")
            if name == "read":
                self.snapshot = self.backend.read()
                return {"snapshot": self.snapshot.to_dict()}
            if name in ("check", "write"):
                if self.snapshot is None:
                    raise ValidationError("read the service history first")
                entries = [ServiceEntry(**e) for e in body.get("entries", [])]
                if not entries:
                    raise ValidationError("nothing to write")
                history = list(self.snapshot.history)
                for e in entries:
                    check_new_entry(e, history, self.snapshot.vehicle.odometer_km)
                    history.append(e)
                if name == "check":
                    return {"ok": True}
                backup = write_backup(self.snapshot, self.backup_dir)
                audit("write", {"vin": self.vehicle.vin, "backup": backup,
                                "entries": [asdict(e) for e in entries]}, self.audit_path)
                self.snapshot = self.backend.write_entries(entries)
                written = {(e.date, e.km) for e in entries}
                present = {(e.date, e.km) for e in self.snapshot.history}
                verified = written <= present
                audit("verify", {"vin": self.vehicle.vin, "ok": verified}, self.audit_path)
                return {"snapshot": self.snapshot.to_dict(), "backup": backup,
                        "verified": verified}
            raise ValidationError(f"unknown action {name}")


def make_handler(app: App):
    page = resources.files(__package__).joinpath("index.html").read_text("utf-8")
    page = page.replace("__TOKEN__", app.token)
    # Bundled fonts/logo: a fixed whitelist read once, so no path ever
    # reaches the filesystem from a request.
    types = {".css": "text/css", ".woff2": "font/woff2", ".png": "image/png"}
    assets = {}
    for f in resources.files(__package__).joinpath("assets").iterdir():
        ext = f.name[f.name.rfind("."):]
        if ext in types:
            assets[f.name] = (f.read_bytes(), types[ext])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the console quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send(200, page.encode(), "text/html; charset=utf-8")
            elif path.startswith("/assets/") and path[8:] in assets:
                self._send(200, assets[path[8:]][0], assets[path[8:]][1])
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if not self.path.startswith("/api/"):
                return self._send(404, b"not found", "text/plain")
            if self.headers.get("X-Token") != app.token:
                return self._send(403, b'{"error":"bad token"}', "application/json")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                result, code = app.api(self.path[5:], body), 200
            except (ValidationError, NotSupported, TypeError, ValueError) as e:
                result, code = {"error": str(e)}, 400
            except Exception as e:  # connection problems etc.
                result, code = {"error": f"{type(e).__name__}: {e}"}, 500
            self._send(code, json.dumps(result).encode(), "application/json")

    return Handler


def start_server(app: App, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"


class _JsApi:
    """Exposed to the page as window.pywebview.api (desktop window only).

    pywebview walks every PUBLIC attribute of this object recursively when the
    page loads. Holding the Window (a tree of .NET WinForms objects on
    Windows) or a Path in a public attribute made that walk hang the app
    ("Not Responding"). Keep all state in underscore attributes; only methods
    may be public. tests/test_gui_api.py enforces this.
    """

    def __init__(self, folder: Path):
        self._folder = folder
        self._window = None

    def save_file(self, name: str, text: str) -> str:
        import webview
        save = getattr(getattr(webview, "FileDialog", None), "SAVE", None)
        if save is None:                      # pywebview < 5
            save = webview.SAVE_DIALOG
        res = self._window.create_file_dialog(
            save, directory=str(self._folder), save_filename=name)
        if not res:
            return ""
        path = res if isinstance(res, str) else res[0]
        Path(path).write_text(text, encoding="utf-8")
        return path


def run(mode: str = "car", host: str | None = None, bind: str = "",
        browser: bool = False, port: int = 0) -> None:
    """Open the GUI: a desktop window if pywebview is available, else a browser tab."""
    app = App(mode=mode, host=host, bind=bind)
    httpd, url = start_server(app, port)
    try:
        if not browser:
            try:
                import webview
            except ImportError:
                browser = True
        if browser:
            print(f"bmwsvc GUI at {url}  - Ctrl+C to stop", flush=True)
            webbrowser.open(url)
            threading.Event().wait()
        else:
            api = _JsApi(app.folder)
            api._window = webview.create_window(
                "K-Tech Service Manager", url, js_api=api, width=1440, height=900,
                min_size=(900, 640), background_color="#0B0A10")
            webview.start()
    except KeyboardInterrupt:
        pass
    finally:
        app.backend.close()
        httpd.shutdown()
        httpd.server_close()
