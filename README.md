# bmwsvc

Local tool for reading (and later writing) **service history and CBS data** on
BMW F- and G-series cars over an **ENET cable**. No online/BMW backend.

First test car: **F21 116d (2014)**, which uses BMW's **HSFZ** protocol on
TCP port 6801. DoIP (newer G-series) comes later.

> **Status: phase 1. Read-only.** The UDS layer refuses every service that
> can change a module (`0x2E`, `0x31`, `0x27`, `0x11`, `0x14`, sessions
> other than default, ...). Writing arrives in phase 4, behind backups,
> dry-run and read-back verification.

![GUI](docs/img/gui.png)

## Get the app (Windows)

Download **`bmwsvc.exe`** from the GitHub Actions run (artifact
`bmwsvc-windows`) or from a release. Double-click it. No Python needed. It
opens its own window (uses Microsoft Edge WebView2, built into Windows 10/11).

- **Demo** mode: invented data, safe for trying the UI.
- **Car (ENET)** mode: connects and reads the VIN today; reading/writing
  service history arrives once the head unit jobs are mapped (phase 2-4).
- Backups, the audit log and captures go to `Documents\bmwsvc\`.

Releases are automatic: bump `version` in `pyproject.toml` and merge to
`main`; CI builds the exe, tags `vX.Y.Z` and publishes the release with
`bmwsvc.exe` attached. Latest download:
https://github.com/z7k7jnj29h-png/bmw-enet-service/releases/latest

## Develop (Windows)

```powershell
py -3 -m venv .venv
.venv\Scripts\activate
pip install -e .[dev,gui]
pytest
```

## Try it without a car

```powershell
bmwsvc sim --port 16801 --ident-port 16811        # terminal 1
bmwsvc discover --target 127.0.0.1 --ident-port 16811
bmwsvc scan --host 127.0.0.1 --port 16801
bmwsvc info --host 127.0.0.1 --port 16801
```

## On the car

1. **Battery power supply connected**, ignition on (engine off).
2. ENET cable into the OBD port. Close ISTA/E-Sys/Tool32 so only one tester
   talks to the car.
3. Wait for the ENET adapter to get a `169.254.x.x` address
   (`ipconfig`). It can take up to a minute.
4. Run:

```powershell
bmwsvc discover --bind 169.254.A.B          # your adapter's own address
bmwsvc scan    --capture captures\scan.jsonl
bmwsvc info    --ecu 40 --capture captures\fem.jsonl
```

`--capture` writes every frame sent and received to a JSON lines file. Keep
these files: they are how we check the transport and map the car's DIDs.

## Commands

| Command | What it does |
|---|---|
| `discover` | UDP broadcast, lists cars with VIN/MAC |
| `scan` | Lists ECUs that answer (`--probe` for a slow address-by-address scan) |
| `info --ecu 40` | VIN plus standard identification DIDs of one ECU |
| `read 40 F190 ...` | ReadDataByIdentifier |
| `raw 40 "22 F1 90"` | One raw request (read-only services only) |
| `gui` | Opens the service manager (`--demo`, `--browser`) |
| `sim` | Offline simulator |

See [docs/PLAN.md](docs/PLAN.md) for the roadmap and
[docs/RESEARCH.md](docs/RESEARCH.md) for where the data lives.
