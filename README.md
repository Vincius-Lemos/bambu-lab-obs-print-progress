# Bambu Lab Print Progress Overlay for OBS

[Português (Brasil)](README.pt-BR.md)

A local, real-time OBS overlay for Bambu Lab printers. The Python bridge reads the printer's LAN MQTT status and serves a transparent Browser Source with remaining time, percentage, layers, temperatures, current stage and estimated finish time.

Optional support is included for the Farming Simulator USB beacon: spin when a print starts, flash/spin when it finishes, and flash on failure.

## Requirements

- Windows 10/11
- Python 3.10+
- OBS Studio
- A Bambu Lab printer with **LAN Only** mode enabled
- Printer and PC on the same network

## Install

```powershell
git clone https://github.com/Vincius-Lemos/bambu-lab-obs-print-progress.git
cd bambu-lab-obs-print-progress
python -m pip install -r requirements.txt
```

Run once:

```powershell
python bambu_bridge.py
```

The first run creates `bambu.config.json`. Fill in:

```json
{
  "ip": "192.168.1.100",
  "serial": "YOUR_PRINTER_SERIAL",
  "access_code": "YOUR_LAN_ACCESS_CODE"
}
```

On an A1, open the printer screen and go to **Settings → LAN Only**. That page shows the IP and access code. The serial number is available under the device information screen. Enabling LAN Only may disable Bambu cloud/Handy access while it is active.

`bambu.config.json` is ignored by Git so your access code is not committed.

## Run

Double-click `iniciar-bambu.bat`, or run:

```powershell
python bambu_bridge.py
```

Then add an OBS **Browser Source**:

```text
http://127.0.0.1:7788/
```

Suggested source size: `900 × 320`.

## Test without a printer

```powershell
python bambu_bridge.py --demo
```

## Start automatically with Windows

Run once in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar-autostart.ps1
```

To remove the scheduled task:

```powershell
powershell -ExecutionPolicy Bypass -File .\remover-autostart.ps1
```

Do not run `iniciar-bambu.bat` at the same time as the scheduled task. The bridge deliberately allows only one process on port `7788`.

## Optional USB beacon

The included `beacon.py` supports the Farming Simulator 22 Collector's Edition USB beacon (`VID 340D`, `PID 1710`) on Windows.

Enable it in `bambu.config.json`:

```json
"beacon": {
  "enabled": true,
  "python": "",
  "script": "beacon.py",
  "start_spin": 10,
  "finish_cycles": 3,
  "finish_spin": 5,
  "finish_flash": 5,
  "fail_flash": 30
}
```

Test the sequences directly:

```powershell
python bambu_bridge.py --luz start
python bambu_bridge.py --luz finish
python bambu_bridge.py --luz fail
```

The first status received after connecting is treated as synchronization, not as a new print event. Resuming from pause also does not trigger a false “print started” event.

## Privacy and security

- The web server binds only to `127.0.0.1`.
- MQTT stays inside your LAN.
- The printer certificate is self-signed, so the bridge uses encrypted TLS but does not validate a public CA chain.
- Never commit `bambu.config.json`.

## Disclaimer

Unofficial community project; not affiliated with or endorsed by Bambu Lab.

## Attribution and license

MIT. See [LICENSE](LICENSE). The beacon command bytes are based on the MIT-licensed [duckfullstop/blinkybeacon](https://github.com/duckfullstop/blinkybeacon); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
