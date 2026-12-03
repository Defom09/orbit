"""Loopback-only personal control service; publish only via private HTTPS."""
import argparse
from collections import deque
import hashlib
import http.client
import ipaddress
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit, parse_qs
from .files import SharedFiles, MAX_FILE
from .devices import DeviceStore, TRUST_SECONDS

WEB = Path(__file__).resolve().parent.parent / "web"


class Problem(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


class Companion:
    def __init__(self, config, demo=False, device_store=None):
        self.config = config
        self.demo = demo
        self.access_paused = False
        self.lock = threading.RLock()
        self.sessions = {}
        self.device_store = DeviceStore(device_store) if device_store else None
        self.remembered = self.device_store.load() if self.device_store else {}
        self.confirmations = {}
        self.events = deque(maxlen=50)
        self.failures = deque(maxlen=10)
        self.pair_code = ""
        self.pair_until = 0
        self.remote = None
        self.shared = None
        self.rotate_pairing()

    def phone_identity(self, address):
        connection = http.client.HTTPConnection("local-tailscaled.sock", timeout=3)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(3)
        try:
            sock.connect(str(WEB.parent / ".runtime" / "tailscale.sock"))
            connection.sock = sock
            connection.request("GET", "/localapi/v0/whois?addr=" + address)
            response = connection.getresponse()
            if response.status != 200:
                raise Problem("Phone identity could not be verified.", 403)
            return json.loads(response.read(65536))["Node"]["StableID"]
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            raise Problem("Phone identity could not be verified.", 403)
        finally:
            connection.close()
            sock.close()

    def authorize_phone(self, headers):
        if not self.config.get("code_free_access", False):
            return
        values = headers.get_all("X-Forwarded-For", [])
        if len(values) != 1 or headers.get("Tailscale-Funnel-Request"):
            raise Problem("Only the configured phone can access Orbit.", 403)
        try:
            address = str(ipaddress.ip_address(values[0]))
        except ValueError:
            raise Problem("Only the configured phone can access Orbit.", 403)
        if (address not in self.config.get("allowed_phone_ips", []) or
                self.phone_identity(address) != self.config.get("allowed_phone_id")):
            raise Problem("Only the configured phone can access Orbit.", 403)

    def rotate_pairing(self):
        with self.lock:
            self.pair_code = secrets.token_hex(16)
            self.pair_until = time.monotonic() + 300
            return self.pair_code

    def revoke(self):
        with self.lock:
            if self.device_store:
                self.device_store.save({})
            self.access_paused = True
            self.remembered.clear()
            self.sessions.clear()
            self.confirmations.clear()
            self.pair_code = ""
            self.event("All devices disconnected; pairing closed")
        if self.remote:
            self.remote.stop()

    def shutdown(self):
        """Stopping the process ends live access but preserves explicitly trusted devices."""
        with self.lock:
            self.sessions.clear()
            self.confirmations.clear()
            self.pair_code = ""
        if self.remote:
            self.remote.stop()

    def active(self, session):
        return (self.config.get("code_free_access", False) and not self.access_paused) or (self.sessions.get(session, 0) > time.monotonic() or
                self.remembered.get(session, 0) > time.time())

    def trust(self, session):
        with self.lock:
            if not self.active(session):
                raise Problem("Pair this device to continue.", 401)
            if not self.device_store:
                raise Problem("Remembered devices are unavailable in this mode.", 409)
            expires = time.time() + TRUST_SECONDS
            records = {k: v for k, v in self.remembered.items() if v > time.time()}
            records[session] = expires
            self.device_store.save(records)
            self.remembered = records
            self.event("A phone was remembered for 90 days")
            return expires

    def logout(self, session):
        with self.lock:
            records = dict(self.remembered)
            records.pop(session, None)
            if self.device_store:
                self.device_store.save(records)
            self.remembered = records
            self.sessions.pop(session, None)

    def event(self, message):
        self.events.appendleft({"time": time.strftime("%H:%M:%S"), "message": message})

    def pair(self, code, remember=False):
        with self.lock:
            if type(remember) is not bool:
                raise Problem("Remember must be true or false.")
            if remember and not self.device_store:
                raise Problem("Remembered devices are unavailable in this mode.", 409)
            if self.config.get("code_free_access", False) and not self.access_paused:
                return secrets.token_urlsafe(32)
            now = time.monotonic()
            while self.failures and self.failures[0] < now - 60:
                self.failures.popleft()
            if len(self.failures) >= 10:
                raise Problem("Too many attempts. Wait one minute.", 429)
            if (not isinstance(code, str) or not code.isascii() or not self.pair_code or
                    now > self.pair_until or
                    not secrets.compare_digest(code.encode(), self.pair_code.encode())):
                self.failures.append(now)
                raise Problem("Invalid or expired pairing code.", 401)
            token = secrets.token_urlsafe(32)
            key = hashlib.sha256(token.encode()).hexdigest()
            self.sessions[key] = now + 43200
            if remember:
                try: self.trust(key)
                except Exception:
                    self.sessions.pop(key, None)
                    raise
            self.pair_code = ""
            self.event("A phone paired and remembered" if remember else "A device paired for 12 hours")
            return token

    def authenticate(self, token):
        key = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            now = time.monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            if not self.active(key):
                raise Problem("Pair this device to continue.", 401)
        return key

    def available_apps(self):
        return [{"id": key, "name": app["name"],
                 "available": self.demo or bool(shutil.which(app["command"][0]))}
                for key, app in self.config.get("apps", {}).items()]

    def status(self, session=None):
        with self.lock:
            return {"name": self.config.get("name", socket.gethostname()),
                    "demo": self.demo, "platform": "Linux",
                    "desktop": self.remote.status() if self.remote else {"enabled": False, "ready": False, "message": "Desktop sharing is off on the PC."},
                    "files": self.shared is not None,
                    "code_free_access": self.config.get("code_free_access", False),
                    "remember_supported": self.device_store is not None and not self.config.get("code_free_access", False),
                    "remembered_until": self.remembered.get(session, 0),
                    "session": os.environ.get("XDG_SESSION_TYPE", "unknown"),
                    "apps": self.available_apps(),
                    "power": self.config.get("allow_power", False),
                    "lock": self.demo or bool(shutil.which("loginctl")),
                    "events": list(self.events),
                    "devices": sum(self.active(k) for k in self.sessions.keys() | self.remembered.keys())}

    def command(self, action, app=None):
        if action == "launch":
            if not isinstance(app, str) or app not in self.config.get("apps", {}):
                raise Problem("This app is not approved on the PC.", 403)
            return self.config["apps"][app]["command"]
        if action == "lock":
            return ["loginctl", "lock-session"]
        if action in ("reboot", "poweroff"):
            if not self.config.get("allow_power", False):
                raise Problem("Power controls are disabled on the PC.", 403)
            return ["systemctl", action, "--no-ask-password"]
        raise Problem("Unknown action.")

    def prepare(self, session, action, app):
        with self.lock:
            self.command(action, app)
            now = time.monotonic()
            self.confirmations = {k: v for k, v in self.confirmations.items() if v[3] > now}
            if len(self.confirmations) >= 100:
                raise Problem("Too many pending actions. Try again shortly.", 429)
            token = secrets.token_urlsafe(24)
            self.confirmations[token] = (session, action, app, now + 30)
            return token

    def execute(self, session, token):
        with self.lock:
            item = self.confirmations.pop(token, None) if isinstance(token, str) else None
            if not item or item[0] != session or item[3] < time.monotonic():
                raise Problem("Confirmation expired or already used.", 403)
            if not self.active(session):
                raise Problem("Device disconnected.", 401)
            _, action, app, _ = item
            command = self.command(action, app)
            if not self.demo:
                try:
                    if action == "launch":
                        subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         start_new_session=True)
                    else:
                        subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                       timeout=8, check=True)
                except (OSError, subprocess.SubprocessError):
                    self.event("Action failed: " + action)
                    raise Problem("Linux could not complete this action. Check the desktop session and permissions.", 409)
            self.event(("Demo: " if self.demo else "Requested: ") + action + (" · " + app if app else ""))
            return {"ok": True, "demo": self.demo}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(*args, **kwargs)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr


def handler_for(companion):
    origin = companion.config["origin"]
    host = urlsplit(origin).netloc
    secure = origin.startswith("https://")

    class Handler(BaseHTTPRequestHandler):
        server_version = "Orbit"

        def log_message(self, *_):
            pass  # Never log credentials, cookies, or request bodies.

        def reply(self, status, body, mime="application/json", cookie=None, cookie_age=43200):
            if mime == "application/json":
                body = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            if secure:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            if cookie is not None:
                self.send_header("Set-Cookie", "orbit=" + cookie + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=" + (str(cookie_age) if cookie else "0") + ("; Secure" if secure else ""))
            self.end_headers()
            self.wfile.write(body)

        def guard(self, write=False):
            companion.authorize_phone(self.headers)
            if self.headers.get("Host") != host:
                raise Problem("Unexpected host.", 403)
            expected_type = "application/octet-stream" if self.path.startswith('/api/files/upload?') else "application/json"
            if write and (self.headers.get("Origin") != origin or
                          self.headers.get("Content-Type") != expected_type):
                raise Problem("Only same-origin JSON requests are accepted.", 403)

        def session(self):
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie", ""))
                token = cookies["orbit"].value if "orbit" in cookies else ""
            except Exception:
                token = ""
            return companion.authenticate(token)

        def do_GET(self):
            try:
                self.guard()
                route = urlsplit(self.path)
                if route.path in ("/api/screen", "/api/files", "/api/files/download"):
                    self.session()
                    if route.path == "/api/screen":
                        if not companion.remote:
                            raise Problem("Enable desktop sharing in the PC companion.", 409)
                        return self.reply(200, companion.remote.jpeg(), "image/jpeg")
                    if not companion.shared:
                        raise Problem("File sharing is unavailable.", 409)
                    if route.path == "/api/files":
                        return self.reply(200, {"files": companion.shared.list(), "limit": MAX_FILE})
                    name = parse_qs(route.query).get("name", [""])[0]
                    return self.reply(200, companion.shared.read(name), "application/octet-stream")
                if self.path == "/download/orbit.apk":
                    apk = WEB.parent / "artifacts" / "orbit.apk"
                    if not apk.is_file(): raise Problem("APK not built yet.", 404)
                    return self.reply(200, apk.read_bytes(), "application/vnd.android.package-archive")
                if self.path == "/api/status":
                    session = self.session()
                    return self.reply(200, companion.status(session))
                files = {"/": ("index.html", "text/html; charset=utf-8"),
                         "/app.js": ("app.js", "text/javascript"),
                         "/style.css": ("style.css", "text/css"),
                         "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
                         "/icon.svg": ("icon.svg", "image/svg+xml")}
                if self.path not in files:
                    raise Problem("Not found.", 404)
                name, mime = files[self.path]
                self.reply(200, (WEB / name).read_bytes(), mime)
            except Problem as error:
                self.reply(error.status, {"error": str(error)})
            except (RuntimeError, ValueError, OSError) as error:
                self.reply(409, {"error": str(error)})

        def do_POST(self):
            try:
                self.guard(write=True)
                if self.headers.get("Transfer-Encoding"):
                    raise Problem("Transfer encoding is not supported.")
                length = int(self.headers.get("Content-Length", "0"))
                if self.path.startswith('/api/files/upload?'):
                    self.session()
                    if not companion.shared: raise Problem("File sharing is unavailable.", 409)
                    if not 0 <= length <= MAX_FILE: raise Problem("File limit is 25 MB.", 413)
                    name = parse_qs(urlsplit(self.path).query).get("name", [""])[0]
                    companion.shared.name(name)
                    content = self.rfile.read(length)
                    if len(content) != length: raise Problem("Incomplete upload.")
                    companion.shared.write(name, content)
                    with companion.lock: companion.event("File received: " + name)
                    return self.reply(200, {"ok": True})
                if not 0 < length <= 4096:
                    raise Problem("Invalid request size.", 413)
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise Problem("Expected a JSON object.")
                if self.path == "/api/pair":
                    remember = body.get("remember", False)
                    token = companion.pair(body.get("code"), remember)
                    return self.reply(200, {"ok": True, "remembered": remember}, cookie=token, cookie_age=TRUST_SECONDS if remember else 43200)
                session = self.session()
                if self.path == "/api/trust":
                    expires = companion.trust(session)
                    cookies = SimpleCookie(self.headers.get("Cookie", ""))
                    return self.reply(200, {"ok": True, "remembered_until": expires},
                                      cookie=cookies["orbit"].value, cookie_age=TRUST_SECONDS)
                if self.path == "/api/input":
                    with companion.lock:
                        if not companion.active(session):
                            raise Problem("Device disconnected.", 401)
                        if not companion.remote or companion.demo:
                            raise Problem("Enable desktop sharing in the PC companion.", 409)
                        companion.remote.input(body)
                    return self.reply(200, {"ok": True})
                if self.path == "/api/logout":
                    companion.logout(session)
                    return self.reply(200, {"ok": True}, cookie="")
                if self.path == "/api/prepare":
                    token = companion.prepare(session, body.get("action"), body.get("app"))
                    return self.reply(200, {"confirmation": token})
                if self.path == "/api/execute":
                    return self.reply(200, companion.execute(session, body.get("confirmation")))
                raise Problem("Not found.", 404)
            except (ValueError, TypeError):
                self.reply(400, {"error": "Invalid request."})
            except Problem as error:
                self.reply(error.status, {"error": str(error)})
            except (RuntimeError, OSError) as error:
                self.reply(409, {"error": str(error)})

    return Handler


def load_config(path):
    config = json.loads(Path(path).read_text())
    port = config.get("port", 8765)
    origin = config.get("origin", "")
    parsed = urlsplit(origin)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise ValueError("Use a port between 1024 and 65535.")
    if not isinstance(config.get("allow_power", False), bool):
        raise ValueError("allow_power must be true or false, not a string.")
    if (parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password or
            not parsed.hostname or
            (parsed.scheme != "https" and origin != f"http://127.0.0.1:{port}")):
        raise ValueError("Origin must be an HTTPS origin, or the exact loopback URL for local testing.")
    for setting in ("code_free_access", "auto_share"):
        if type(config.get(setting, False)) is not bool:
            raise ValueError(setting + " must be true or false.")
    if config.get("code_free_access", False):
        addresses = config.get("allowed_phone_ips")
        if not isinstance(addresses, list) or not addresses or not config.get("allowed_phone_id"):
            raise ValueError("Code-free access requires a specific phone identity and addresses.")
        for address in addresses:
            ipaddress.ip_address(address)
    for app in config.get("apps", {}).values():
        if (not isinstance(app.get("name"), str) or not isinstance(app.get("command"), list) or
                not app["command"] or not all(isinstance(s, str) and s for s in app["command"])):
            raise ValueError("Apps require a name and a nonempty command argument list.")
    config["port"] = port
    return config


def desktop(companion, server):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Orbit · PC companion")
    root.geometry("640x560")
    panel = ttk.Frame(root, padding=24)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="Your PC. Within reach.", font=("Sans", 22, "bold")).pack(anchor="w")
    ttk.Label(panel, text="Private companion • " + ("DEMO — no actions run" if companion.demo else "LIVE controls")).pack(anchor="w", pady=10)
    ttk.Label(panel, text="Open on your phone: " + companion.config["origin"]).pack(anchor="w")
    code = tk.StringVar(value=companion.pair_code)
    ttk.Entry(panel, textvariable=code, state="readonly", width=48).pack(fill="x", pady=15)
    ttk.Label(panel, text="Single-use pairing code • expires after 5 minutes").pack(anchor="w")
    ttk.Button(panel, text="New pairing code", command=lambda: code.set(companion.rotate_pairing())).pack(fill="x", pady=8)
    def revoke():
        companion.revoke()
        code.set("Access revoked. Generate a new code to pair again.")
    ttk.Button(panel, text="Disconnect every device", command=revoke).pack(fill="x")
    share_status = tk.StringVar(value="Desktop sharing is OFF")
    ttk.Label(panel, textvariable=share_status).pack(anchor="w", pady=12)
    def toggle_sharing():
        try:
            if companion.demo:
                share_status.set("Desktop control is unavailable in demo mode.")
                return
            if companion.remote is None:
                from .remote import RemoteDesktop
                companion.remote = RemoteDesktop()
            if companion.remote.enabled:
                companion.remote.stop()
                share_status.set("Desktop sharing is OFF")
            else:
                companion.remote.start()
                share_status.set("Desktop sharing is ON — paired devices can view and control this PC")
        except Exception as error:
            share_status.set("Could not enable sharing: " + str(error)[:90])
    ttk.Button(panel, text="Enable / stop desktop sharing", command=toggle_sharing).pack(fill="x", pady=5)
    if companion.shared:
        ttk.Button(panel, text="Open shared files folder", command=lambda: subprocess.Popen(["xdg-open", str(companion.shared.root.resolve())])).pack(fill="x", pady=5)
    power = tk.BooleanVar(value=companion.config.get("allow_power", False))
    ttk.Checkbutton(panel, text="Allow paired devices to restart / shut down this PC", variable=power,
                    command=lambda: companion.config.update(allow_power=power.get())).pack(anchor="w", pady=6)
    ttk.Label(panel, text="Android APK: " + companion.config["origin"] + "/download/orbit.apk").pack(anchor="w", pady=8)
    ttk.Label(panel, text="Closing this window stops remote access.").pack(anchor="w", pady=15)
    def show_sharing_state():
        if companion.remote:
            state = companion.remote.status()
            share_status.set(("Desktop sharing ON · " if state["enabled"] else "Desktop sharing OFF · ") + state["message"])
        root.after(1000, show_sharing_state)
    root.after(1000, show_sharing_state)
    def close():
        companion.shutdown()
        server.shutdown()
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="Orbit Linux companion")
    parser.add_argument("--config", default="config.example.json")
    parser.add_argument("--demo", action="store_true", help="Never execute OS actions")
    parser.add_argument("--desktop", action="store_true", help="Show the PC companion window")
    args = parser.parse_args()
    config = load_config(args.config)
    companion = Companion(config, args.demo, None if args.demo else WEB.parent / ".runtime" / "devices.json")
    companion.shared = SharedFiles(WEB.parent / "shared")
    server = Server(("127.0.0.1", config["port"]), handler_for(companion))
    if config.get("auto_share", False) and not args.demo:
        from .remote import RemoteDesktop
        companion.remote = RemoteDesktop()
        companion.remote.start()
    print("Orbit " + ("DEMO" if args.demo else "LIVE") + " at " + config["origin"], flush=True)
    try:
        if args.desktop:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            desktop(companion, server)
        else:
            if config.get("code_free_access", False):
                print("Code-free private Tailscale access enabled.", flush=True)
            else:
                print("Pairing code (single use, 5 minutes): " + companion.pair_code, flush=True)
            print("Ctrl+C stops access. Restart to pair another device.", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        companion.shutdown()
        server.server_close()
