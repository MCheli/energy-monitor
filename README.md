# energy-monitor

A whole-home energy monitor built around the [CircuitSetup Expandable 6-Channel ESP32 Energy Meter](https://github.com/CircuitSetup/Expandable-6-Channel-ESP32-Energy-Meter) and Home Assistant, plus `panel-tool`, a small web app for the part the upstream firmware doesn't cover: **working out which CT clamps which breaker, calibrating each one, and printing a reference sheet to tape up next to the panel**.

If you bought a CircuitSetup meter, clamped a dozen CTs in your panel and are now staring at twelve identical readings wondering *"which one of these is the dryer?"*, this is for you.

The repo holds three things:

| | What | Where |
|---|---|---|
| 1 | An example **ESPHome firmware config** for the meter (12 CTs across one main + one add-on board, 9 V AC voltage transformer, North American 120/240 V split-phase). | `energy_meter.example.yaml` |
| 2 | **`panel-tool`**, a Python web app that maps breakers to CTs, drives the meter's calibration buttons, exports firmware YAML and lays out a two-page wall reference for printing. | `panel-tool/` |
| 3 | **CLI calibration scripts** for working from the terminal instead. | `cal.sh`, `cal-ct.sh`, `cal-full.sh` |

## Hardware this targets

- **CircuitSetup 6CH ESP32 energy meter** (main board, optionally one add-on board for 12 channels)
- **ATM90E32 metering chips** (4 chips in the 12-channel build)
- 3.5 mm split-core CTs: `SCT-013-030`, `SCT-013-100`, `SCT-013-000` and `SCT-024` are known-good and have calibration values in the YAML
- A 9 V AC voltage transformer (the calibration wizard handles non-Jameco VTs too; you enter your reference voltage)

panel-tool is tied to the ATM90E32 entity layout and the CircuitSetup naming, so it probably won't work with other ESPHome energy meters.

## What `panel-tool` does

- **Visual breaker panel.** Click a breaker to assign a CT, set its amperage, mark it 240 V tied or GFCI, and add notes. Two columns of 15 slots, laid out like a real panel.
- **CT inventory.** Model, tape label, port, slug and notes per CT. The model sets the calibration value, so changing it updates `current_cal_ctN` in the export.
- **Calibration wizards.** Drive the offset, power-offset and gain calibration buttons on each ATM90E32 chip, talking to the meter's ESPHome web server directly or through Home Assistant.
- **Firmware export.** A `substitutions:` snippet, your full `energy_meter.yaml` with the new CT names and calibration values merged in, or a ZIP with the YAML, a secrets template and flashing instructions.
- **Wall reference.** A print layout (panel on page 1, board CT-port mapping on page 2, drawn in the board's physical orientation) that you print or save as PDF from the browser, so a future you or an electrician can read the meter without the laptop.
- **Snapshots.** Save panel state plus live meter readings as JSON on demand, to compare over time.

## Screenshots

The main panel view, with breakers on both sides, the CT inventory below and live mains readings in the header:

![Main panel view](docs/screenshots/01-panel-view.png)

First-run setup. Point the app at your meter's ESPHome URL. The Home Assistant fields are optional; fill them in to read state through HA instead of the device:

![Setup page](docs/screenshots/02-setup.png)

The wall reference, page 1 (panel layout, portrait):

![Printout, panel page](docs/screenshots/03-printout-panel.png)

…and page 2 (board CT-port mapping, landscape, oriented like the physical board):

![Printout, board page](docs/screenshots/04-printout-board.png)

## Install

### 1. Try it on a laptop or Pi

```bash
git clone https://github.com/MCheli/energy-monitor.git
cd energy-monitor
docker compose up
```

The app comes up on `http://127.0.0.1:8000`: SQLite, no Postgres, no nginx, no login. The first page asks for your ESPHome meter's URL; paste it in and save.

### 2. Run it on a homelab

CI publishes the image as `ghcr.io/mcheli/panel-tool` from `main`. [`panel-tool/docs/DEPLOYMENT.md`](panel-tool/docs/DEPLOYMENT.md) covers a reverse-proxy setup with Postgres, a `.env` for secrets and an internal-only hostname. The app has optional HTTP basic auth but no user accounts, so keep it on your LAN.

### 3. Develop

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/); it installs the pinned Python (3.11.18) and the locked dependencies itself.

```bash
cd panel-tool
make setup   # uv sync: .venv with the locked runtime + dev dependencies
make run     # dev server on http://127.0.0.1:8000, SQLite under ./data
make test    # pytest
```

Dependencies live in `pyproject.toml` and are locked in `uv.lock`; after editing `pyproject.toml`, run `uv lock` and commit both.

## ESPHome firmware

Copy `energy_meter.example.yaml` to `energy_meter.yaml`, set the `ctN_name` substitutions to your circuits and the `current_cal_ctN` values to your CT models, fill in `secrets.yaml` (Wi-Fi, API encryption key, OTA password), and run `esphome run energy_meter.yaml`.

The example is for a **main + add-on (12 CT)** build. With only the main board, delete the add-on substitutions, the `addon1_*` filters and the add-on package import.

## CLI calibration scripts

`cal.sh` calibrates the L1/L2 mains gain through the ESPHome web server (no HA needed). `cal-ct.sh` and `cal-full.sh` do the same for branch CTs through the Home Assistant API. They need env vars (`DEVICE_IP` for `cal.sh`; `HA_URL`, `HA_TOKEN`, `DEVICE_PREFIX` for the HA scripts) and have an editable `case` block at the top mapping circuit slugs to ATM90E32 chips. Run any of them with no arguments for usage.

panel-tool's wizard does the same through the UI; the scripts are for shell workflows.

## Project layout

```
energy-monitor/
├── docker-compose.yml                 ← local try-out, SQLite, localhost only
├── .env.example
├── energy_meter.example.yaml          ← ESPHome firmware template
├── cal.sh, cal-ct.sh, cal-full.sh     ← CLI calibration helpers
└── panel-tool/
    ├── app/                           ← Python web server
    ├── alembic/                       ← DB migrations (SQLite or Postgres)
    ├── static/                        ← HTML / CSS / JS
    ├── tests/                         ← pytest
    ├── docs/DEPLOYMENT.md             ← homelab install guide
    ├── scripts/import_panel_json.py   ← one-shot legacy importer
    ├── Dockerfile
    ├── Makefile                       ← setup / run / test (uv)
    ├── pyproject.toml                 ← dependencies
    └── uv.lock                        ← pinned lockfile
```

## Status

A personal project that has worked well on one real panel, shared in case it helps someone else; not a polished product. If something breaks for you, please open an issue, even if it's just "this doesn't work for me" with a screenshot. On Mark's own homelab it runs on k3s, deployed by Argo CD from a private GitOps repo, and is reachable on the LAN only.

## License

MIT, see [`LICENSE`](LICENSE). Contributions welcome, see [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Credits

- [CircuitSetup](https://github.com/CircuitSetup) for the hardware and the upstream ESPHome firmware.
- [Home Assistant](https://www.home-assistant.io/) and its [Energy Dashboard](https://www.home-assistant.io/docs/energy/), the reason any of this got built.
- 3D-printable enclosures for every board combination are [upstream](https://github.com/CircuitSetup/Expandable-6-Channel-ESP32-Energy-Meter/tree/master/Hardware).

## Related

- [83rr-poweredge](https://github.com/MCheli/83rr-poweredge): the homelab server panel-tool runs on.

Built by [Mark Cheli](https://www.markcheli.com/projects#energy-monitor).
