# PiOSD

A Python GUI app that turns a Raspberry Pi 5 (or any desktop) into a camera +
OSD for Ardupilot / MAVLink drones. Auto-detects the first available camera
and the first MAVLink-capable USB serial port — no connect / disconnect
buttons. Cross-platform (Windows, macOS, Linux, Pi OS 64-bit).

## Features

- **Screen A — Configurator**
  - Top status bar with red / green indicators for camera and flight controller
  - Live (or mock) preview on the left with a 40 × 30 grid overlay
  - Right-hand palette of OSD elements, drag onto the preview to place
  - Drag placed elements to reposition (snap to grid)
  - Right-click a placed element → **Style…** (color, font scale, alignment)
    or **Remove**
  - **+ Custom** button: text-based telemetry elements bound to any MAVLink
    field
  - **Layout** selector in the top bar — create, rename, delete, switch named
    layouts. Auto-persists to `~/.piosd/config.json`.
- **Screen B — Fullscreen OSD**
  - Borderless fullscreen video feed with the active layout's OSD overlay
  - ESC or click closes it and returns to the configurator

Built-in elements: Battery V / A / %, Altitude, Ground Speed, Air Speed,
Heading, GPS Sats, Flight Mode, Armed, RSSI, Throttle, Roll, Pitch.

## Quickstart

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

Or run as a module: `python -m piosd`.

## Platform notes

- **Windows** — uses DirectShow for camera open. USB MAVLink devices
  enumerate as COM ports.
- **Raspberry Pi OS (64-bit Desktop)** — to use the native CSI Pi camera via
  libcamera, install picamera2 alongside the rest of the deps:
  ```bash
  pip install picamera2
  ```
  When picamera2 is importable on a Pi the service prefers it; otherwise it
  falls back to OpenCV (USB webcams or V4L2 devices).
- **macOS** — first run will prompt for camera permission.

## Packaging

The `.github/workflows/build.yml` workflow runs PyInstaller on Windows,
macOS, and Ubuntu runners. Every push to `main` (and every PR) produces
artifacts; pushing a `v*` tag also publishes a GitHub Release. Outputs:

| Platform | Artifact                              |
|----------|---------------------------------------|
| Windows  | `PiOSD-windows.zip` (folder + `.exe`) |
| macOS    | `PiOSD-macos.zip` (`PiOSD.app`)       |
| Linux    | `PiOSD-linux.tar.gz`, `piosd_*.deb`, `PiOSD-*-x86_64.AppImage` |

Build locally with `pyinstaller --noconfirm piosd.spec`. Linux `.deb` and
AppImage helpers live under `packaging/linux/`.

## Config schema

`~/.piosd/config.json` (V2):

```json
{
  "version": 2,
  "active": "Default",
  "layouts": {
    "Default": [
      {"instance_id": "...", "type_id": "battery_voltage", "x": 2, "y": 2,
       "style": {"color": "#fbbf24", "scale": 1.2, "alignment": "left"}}
    ]
  },
  "custom_types": [...]
}
```

A V1 file with a flat `placed` list is auto-migrated to a single `Default`
layout on first load.

## Roadmap

- Python script plug-ins for custom OSD elements (currently text-only)
- Icons for the Windows `.exe`, macOS `.app`, and AppImage
- Optional code signing for macOS and Windows
