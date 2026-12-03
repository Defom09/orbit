# Orbit

Remote control for a GNOME Wayland desktop from Android, with a Python companion,
native Java Android client, and a small browser dashboard. Orbit is a personal
preview intended for a private Tailscale network.

![Orbit browser dashboard running in local demo mode](docs/images/dashboard.png)

## Features

- View the primary monitor through JPEG frame polling and control pointer, keyboard, and scrolling.
- Full-screen Android controls with a floating radial tool menu.
- Transfer files through a dedicated shared directory, with a 25 MB per-file limit.
- Pair with a short-lived code; optionally remember a phone with expiring credentials.
- Launch configured applications and optionally request lock, restart, or shutdown.
- Explicit desktop sharing control; optional automatic startup and device-restricted code-free access.

![Android radial controls in the emulator with a test desktop](docs/images/android-controls.png)

The Android capture shows the actual app on a disposable emulator with a test
desktop image; it does not demonstrate a live remote connection.

## Architecture

| Directory | Responsibility |
| --- | --- |
| `control_pc/` | Python HTTP service, authentication, remembered devices, file access, GNOME capture/input |
| `android/src/` | Native Java client and Android Keystore session storage |
| `web/` | Browser dashboard for pairing and quick actions |
| `tests/` | Python unit/HTTP tests and separate Android UI instrumentation |
| `scripts/` | APK build and optional local service installation |

## Requirements

Python 3.10+ and Tkinter for the companion window. Live screen capture/input requires
GNOME Wayland, PyGObject, dbus-python, GStreamer, PipeWire capture, and the
videorate, videoconvert, videoscale, jpegenc, and appsink elements.
Android 9+ and Tailscale are required for the phone client. Building the APK requires
Java, Android SDK platform 35, and build-tools 36.0.0.

## Local demonstration

```sh
git clone https://github.com/Defom09/orbit.git
cd orbit
python3 -m control_pc --demo --desktop
```

Open `http://127.0.0.1:8765` for the browser dashboard. Demo mode does not execute
PC actions. The Android client accepts only private HTTPS `.ts.net` addresses,
so it cannot connect to this HTTP demo directly.

## Private-network setup

1. Install and connect Tailscale on the PC and phone.
2. Create `.runtime/` and copy `config.example.json` to `.runtime/config.json`.
3. Set `origin` to your exact Tailscale HTTPS origin, without a trailing slash.
4. Configure Tailscale Serve to proxy private HTTPS to `http://127.0.0.1:8765`.
5. Run `python3 -m control_pc --config .runtime/config.json --desktop`.
6. Enter your private HTTPS address and pairing code in Android, then enable sharing on the PC.

The optional autostart scripts expect a separately provisioned userspace Tailscale
installation and state under `.runtime/`; they are not a fresh Tailscale installer.
Review them before installing services. Pairing remains the default; code-free
access and automatic sharing require explicit private configuration.

## Build and verify

```sh
python3 -m unittest discover -s tests -v
node --check web/app.js
export ANDROID_SDK_ROOT="$HOME/Android/Sdk"
bash scripts/build-apk.sh
```

The build creates `artifacts/orbit.apk` and its checksum. A fresh local signing
key is generated under `.runtime/signing/`; keep it private and backed up if you
need to install future updates over that APK. No signing keys are published.
The separate UI-check APK is built by `bash scripts/build-ui-check.sh`; its
instrumentation clears saved pairing data and belongs on a disposable emulator.

Verified during release preparation: 34 Python tests passed, the browser JavaScript
passed its syntax check, and the Android APK built and passed signature verification. The app installed and
launched on a disposable Android emulator, and the radial-menu instrumentation
passed navigation, drag selection, and full-screen exit checks.
Live phone-to-PC control, physical-device performance, and unattended operation
have not been reverified in this release audit.

## Security and limitations

The service binds to loopback; Tailscale Serve supplies private HTTPS. Do not expose
it through Funnel, port forwarding, or a public reverse proxy. Keep `.runtime/`,
shared files, pairing credentials, and signing keys outside version control.
Remembered-phone credentials are bearer credentials; revoke a lost phone locally.

This preview uses JPEG polling, supports one primary monitor, and has no audio,
login-screen control, wake-on-LAN, or cross-device clipboard synchronization.
The desktop must remain awake and logged in. It has not received an independent
security audit; passing regression tests does not establish production security.
