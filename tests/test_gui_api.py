import json
import urllib.request

import pytest

from bmwsvc.gui.server import App, start_server
from bmwsvc.service import ValidationError


@pytest.fixture
def app(tmp_path):
    a = App(mode="demo", folder=tmp_path)
    a.backend.delay = 0
    return a


def entry(**kw):
    e = {"date": "2024-05-01", "km": 95000, "types": ["OIL"], "workshop": "1", "notes": ""}
    e.update(kw)
    return e


def test_write_needs_read_first(app):
    app.api("connect", {"mode": "demo"})
    with pytest.raises(ValidationError, match="read"):
        app.api("write", {"entries": [entry()]})


@pytest.mark.parametrize("bad,msg", [
    (entry(km=10), "below the last entry"),
    (entry(km=999999), "above the odometer"),
    (entry(date="2015-01-01"), "before the last entry"),
    (entry(date="2999-01-01"), "future"),
    (entry(types=[]), "at least one"),
    (entry(types=["NOPE"]), "unknown"),
])
def test_rejects_bad_entries(app, bad, msg):
    app.api("connect", {"mode": "demo"})
    app.api("read", {})
    with pytest.raises(ValidationError, match=msg):
        app.api("write", {"entries": [bad]})


def test_write_backs_up_audits_and_verifies(app, tmp_path):
    app.api("connect", {"mode": "demo"})
    before = len(app.api("read", {})["snapshot"]["history"])
    r = app.api("write", {"entries": [entry()]})
    assert r["verified"] and len(r["snapshot"]["history"]) == before + 1
    backup = json.loads(open(r["backup"]).read())
    assert len(backup["history"]) == before          # backup = state before write
    log = (tmp_path / "audit.log").read_text().splitlines()
    assert [json.loads(l)["event"] for l in log] == ["write", "verify"]


def test_car_mode_connects_but_read_not_supported_yet(tmp_path, monkeypatch):
    from bmwsvc import hsfz
    from bmwsvc.service import NotSupported
    from bmwsvc.simulator import FAKE_VIN, Simulator
    with Simulator() as sim:
        monkeypatch.setattr(hsfz, "DIAG_PORT", sim.diag_port)
        real = hsfz.HsfzConnection.__init__
        monkeypatch.setattr(hsfz.HsfzConnection, "__init__",
                            lambda self, host, port=None, **kw: real(self, host, sim.diag_port, **kw))
        app = App(mode="car", host="127.0.0.1", folder=tmp_path)
        assert app.api("connect", {"mode": "car"})["vehicle"]["vin"] == FAKE_VIN
        with pytest.raises(NotSupported):
            app.api("read", {})
        app.backend.close()


def test_http_requires_token(app):
    httpd, url = start_server(app)
    try:
        assert "K-Tech Service Manager" in urllib.request.urlopen(url).read().decode()
        assert urllib.request.urlopen(url + "assets/logo.png").read()[:4] == b"\x89PNG"
        for bad in ("assets/../server.py", "assets/nope.png", "assets/%2e%2e/server.py"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(url + bad)
        req = urllib.request.Request(url + "api/info", data=b"{}", method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 403
        req.add_header("X-Token", app.token)
        assert "OIL" in json.loads(urllib.request.urlopen(req).read())["types"]
    finally:
        httpd.shutdown()


def test_js_api_exposes_only_methods(tmp_path):
    """pywebview recursively walks public attributes of js_api on page load;
    a public Window/Path attribute froze the app on Windows."""
    import inspect
    from bmwsvc.gui.server import _JsApi
    api = _JsApi(tmp_path)
    api._window = object()
    public = {n: getattr(api, n) for n in dir(api) if not n.startswith("_")}
    assert public and all(inspect.ismethod(v) for v in public.values()), public
