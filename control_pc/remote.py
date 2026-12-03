"""GNOME Wayland capture/input. Enabled explicitly from the local companion."""
from concurrent.futures import Future
import math
import threading
import time


class RemoteDesktop:
    def __init__(self):
        self.lock = threading.RLock()
        self.enabled = False
        self.frame = None
        self.frame_time = 0
        self.width = self.height = 0
        self.error = "Enable desktop sharing in the PC companion."
        self.session = self.pipeline = self.bus = None
        self.dragging = False
        self.last_input = 0
        self.ready = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst, GLib
            import dbus
            from dbus.mainloop.glib import DBusGMainLoop
            self.Gst, self.GLib, self.dbus = Gst, GLib, dbus
            Gst.init(None)
            self.bus = dbus.SessionBus(private=True, mainloop=DBusGMainLoop())
            GLib.timeout_add(500, self._release_idle_drag)
            self.ready.set()
            GLib.MainLoop().run()
        except Exception as error:
            self.error = "Desktop backend unavailable: " + str(error)
            self.ready.set()

    def dispatch(self, fn):
        if not self.ready.wait(5) or self.bus is None:
            raise RuntimeError(self.error)
        future = Future()
        def run():
            if not future.set_running_or_notify_cancel():
                return False
            try: future.set_result(fn())
            except Exception as error: future.set_exception(RuntimeError(str(error)))
            return False
        self.GLib.idle_add(run)
        try: return future.result(timeout=10)
        except TimeoutError:
            future.cancel()
            raise RuntimeError("Desktop request timed out.")

    def status(self):
        with self.lock:
            return {"enabled": self.enabled, "ready": self.enabled and self.frame is not None,
                    "width": self.width, "height": self.height, "message": self.error}

    def start(self):
        return self.dispatch(self._start)

    def _start(self):
        if self.enabled: return
        dbus = self.dbus
        rd = "org.gnome.Mutter.RemoteDesktop"
        sc = "org.gnome.Mutter.ScreenCast"
        try:
            path = self.bus.get_object(rd, "/org/gnome/Mutter/RemoteDesktop").CreateSession(dbus_interface=rd)
            obj = self.bus.get_object(rd, path)
            self.session = dbus.Interface(obj, rd + ".Session")
            sid = obj.Get(rd + ".Session", "SessionId", dbus_interface="org.freedesktop.DBus.Properties")
            cast_path = self.bus.get_object(sc, "/org/gnome/Mutter/ScreenCast").CreateSession(
                {"remote-desktop-session-id": sid}, dbus_interface=sc)
            cast = dbus.Interface(self.bus.get_object(sc, cast_path), sc + ".Session")
            self.stream_path = cast.RecordMonitor("", {"cursor-mode": dbus.UInt32(1)})
            stream = self.bus.get_object(sc, self.stream_path)
            props = stream.Get(sc + ".Stream", "Parameters", dbus_interface="org.freedesktop.DBus.Properties")
            self.width, self.height = map(int, props["size"])
            self.stream_signal = stream.connect_to_signal("PipeWireStreamAdded", self._stream, dbus_interface=sc + ".Stream")
            self.closed_signal = obj.connect_to_signal("Closed", self._closed, dbus_interface=rd + ".Session")
            self.session.Start()
            with self.lock:
                self.enabled = True
                self.error = "Waiting for the first frame…"
        except Exception:
            self._stop()
            raise

    def _stream(self, node):
        try:
            Gst = self.Gst
            self.pipeline = Gst.parse_launch(
                f"pipewiresrc path={int(node)} do-timestamp=true ! "
                "queue max-size-buffers=1 leaky=downstream ! videorate drop-only=true max-rate=10 ! videoconvert ! "
                "videoscale ! video/x-raw,width=1280 ! jpegenc quality=65 ! "
                "appsink name=frames emit-signals=true max-buffers=1 drop=true sync=false")
            self.pipeline.get_by_name("frames").connect("new-sample", self._sample)
            bus = self.pipeline.get_bus()
            bus.add_signal_watch()
            bus.connect("message::error", self._pipeline_error)
            self.pipeline.set_state(Gst.State.PLAYING)
        except Exception as error:
            self.error = "Capture failed: " + str(error)
            self._stop()

    def _sample(self, sink):
        sample = sink.emit("pull-sample")
        buffer = sample.get_buffer()
        with self.lock:
            if self.enabled:
                self.frame = buffer.extract_dup(0, buffer.get_size())
                self.frame_time = time.monotonic()
                self.error = "Desktop sharing active"
        return self.Gst.FlowReturn.OK

    def _pipeline_error(self, bus, message):
        self.error = "Capture stopped: " + str(message.parse_error()[0])
        self._stop()

    def _closed(self):
        self.error = "Desktop sharing stopped. Enable it again on the PC."
        self.session = None
        self._stop()

    def stop(self):
        if self.bus is not None: self.dispatch(self._stop)

    def _stop(self):
        with self.lock:
            self.enabled = False
            self.frame = None
            self.dragging = False
            if self.error in ("Desktop sharing active", "Waiting for the first frame…"):
                self.error = "Enable desktop sharing in the PC companion."
        if self.pipeline:
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline = None
        session, self.session = self.session, None
        for name in ("stream_signal", "closed_signal"):
            signal = getattr(self, name, None)
            if signal:
                signal.remove()
                setattr(self, name, None)
        if session:
            try: session.Stop()
            except Exception: pass

    def jpeg(self):
        with self.lock:
            if not self.enabled or self.frame is None:
                raise RuntimeError(self.error)
            return self.frame

    def _release_idle_drag(self):
        if self.dragging and self.session and time.monotonic() - self.last_input > 2:
            try: self.session.NotifyPointerButton(272, False)
            except Exception: pass
            self.dragging = False
        return True

    def input(self, event):
        # Validate the complete event before sending any desktop input.
        kind = event.get("kind")
        if kind in ("tap", "right", "move", "drag_start", "drag_end"):
            x, y = event.get("x"), event.get("y")
            if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in (x, y)):
                raise ValueError("Coordinates must be between 0 and 1.")
        elif kind == "scroll":
            amount = event.get("amount")
            if type(amount) is not int or not -10 <= amount <= 10:
                raise ValueError("Invalid scroll amount.")
        elif kind == "text":
            value = event.get("text")
            if not isinstance(value, str) or not 1 <= len(value) <= 256 or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise ValueError("Enter up to 256 characters.")
        elif kind == "key":
            if event.get("key") not in KEYS:
                raise ValueError("Unknown shortcut.")
        else: raise ValueError("Unknown input event.")
        def send():
            if not self.enabled or not self.session:
                raise RuntimeError("Enable desktop sharing on the PC first.")
            s = self.session
            self.last_input = time.monotonic()
            if kind in ("tap", "right", "move", "drag_start", "drag_end"):
                s.NotifyPointerMotionAbsolute(str(self.stream_path), float(x * (self.width - 1)), float(y * (self.height - 1)))
                if kind in ("tap", "right"):
                    button = 273 if kind == "right" else 272
                    s.NotifyPointerButton(button, True)
                    s.NotifyPointerButton(button, False)
                if kind == "drag_start":
                    s.NotifyPointerButton(272, True)
                    self.dragging = True
                if kind == "drag_end":
                    s.NotifyPointerButton(272, False)
                    self.dragging = False
            elif kind == "scroll": s.NotifyPointerAxisDiscrete(0, amount)
            else:
                keys = KEYS[event["key"]] if kind == "key" else [ord(c) if ord(c) <= 255 else 0x01000000 | ord(c) for c in value]
                if kind == "text":
                    for key in keys:
                        if key == 10: key = 0xff0d
                        s.NotifyKeyboardKeysym(key, True)
                        s.NotifyKeyboardKeysym(key, False)
                else:
                    pressed = []
                    try:
                        for key in keys:
                            s.NotifyKeyboardKeysym(key, True)
                            pressed.append(key)
                    finally:
                        for key in reversed(pressed): s.NotifyKeyboardKeysym(key, False)
        return self.dispatch(send)


KEYS = {"enter": [0xff0d], "escape": [0xff1b], "backspace": [0xff08],
        "tab": [0xff09], "switch": [0xffe9, 0xff09], "overview": [0xffeb],
        "copy": [0xffe3, ord('c')], "paste": [0xffe3, ord('v')],
        "undo": [0xffe3, ord('z')], "select_all": [0xffe3, ord('a')],
        "left": [0xff51], "up": [0xff52], "right": [0xff53], "down": [0xff54]}
