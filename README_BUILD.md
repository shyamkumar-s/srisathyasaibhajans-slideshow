Packaging the Bhajans app

This document shows how to build standalone executables for Windows, macOS, and Linux using PyInstaller.

Prerequisites
- Python 3.12+ and pip
- Git (optional)
- On macOS: Xcode command line tools

Quick steps (per OS)

Windows (PowerShell):

```powershell
.\build-windows.ps1
```

Linux / macOS:

```bash
./build-linux.sh
```

Notes
- PyInstaller `--add-data` path separator is `;` on Windows and `:` on macOS/Linux.
- The app uses absolute paths for assets and DB when bundled; `server.py` contains a helper to find the bundle path.
- One-file builds extract into a temporary folder at runtime; large data (DB) can be bundled alongside using `--onedir` instead.

## GitHub releases

Pushing a tag starts `.github/workflows/release.yml`. It runs the session tests,
builds the desktop executable for Windows, Linux, and macOS, packages a web app
source bundle, builds the Android session-exporter APK, and attaches all
artifacts to the GitHub release for that tag.

The Android APK is debug-signed so it can be installed for testing. Android
updates signed with a different debug key require uninstalling the previous
version first. Configure a persistent release keystore in GitHub Actions
secrets before distributing production updates.
