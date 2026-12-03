import http.client
import json
import threading
import time
import unittest
from unittest.mock import patch

from control_pc.server import Companion, Problem, Server, handler_for


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.pc = Companion({"name": "Test", "origin": "http://127.0.0.1:8765",
                             "allow_power": False,
                             "apps": {"files": {"name": "Files", "command": ["nautilus"]}}}, demo=True)

    def paired(self):
        return self.pc.authenticate(self.pc.pair(self.pc.pair_code))

    def test_pairing_is_single_use_and_expires(self):
        code = self.pc.pair_code
        self.pc.pair(code)
        with self.assertRaises(Problem): self.pc.pair(code)
        self.pc.rotate_pairing()
        self.pc.pair_until = time.monotonic() - 1
        with self.assertRaises(Problem): self.pc.pair(self.pc.pair_code)

    def test_invalid_pairing_is_rate_limited(self):
        for _ in range(10):
            with self.assertRaises(Problem): self.pc.pair("wrong")
        with self.assertRaises(Problem) as caught: self.pc.pair(self.pc.pair_code)
        self.assertEqual(caught.exception.status, 429)

    def test_malformed_unicode_pairing_is_rejected(self):
        with self.assertRaises(Problem): self.pc.pair("\ud800")

    def test_session_expiry_and_revocation(self):
        token = self.pc.pair(self.pc.pair_code)
        key = self.pc.authenticate(token)
        self.pc.sessions[key] = 0
        with self.assertRaises(Problem): self.pc.authenticate(token)
        self.pc.rotate_pairing()
        token = self.pc.pair(self.pc.pair_code)
        self.pc.revoke()
        with self.assertRaises(Problem): self.pc.authenticate(token)
        self.assertEqual(self.pc.pair_code, "")

    def test_no_shell_or_unapproved_apps(self):
        session = self.paired()
        for action, app in [("shell", None), ("launch", "sh -c bad"), ("launch", ["files"])]:
            with self.assertRaises(Problem): self.pc.prepare(session, action, app)
        for action in ("reboot", "poweroff"):
            with self.assertRaises(Problem): self.pc.prepare(session, action, None)

    def test_confirmation_is_single_use_session_bound_and_expires(self):
        session = self.paired()
        token = self.pc.prepare(session, "lock", None)
        self.pc.execute(session, token)
        with self.assertRaises(Problem): self.pc.execute(session, token)
        token = self.pc.prepare(session, "lock", None)
        with self.assertRaises(Problem): self.pc.execute("other-session", token)
        token = self.pc.prepare(session, "lock", None)
        self.pc.confirmations[token] = (session, "lock", None, 0)
        with self.assertRaises(Problem): self.pc.execute(session, token)

    def test_revocation_prevents_prepared_action(self):
        session = self.paired()
        token = self.pc.prepare(session, "lock", None)
        self.pc.revoke()
        with self.assertRaises(Problem): self.pc.execute(session, token)

    def test_demo_never_runs_commands(self):
        session = self.paired()
        with patch("subprocess.Popen") as popen, patch("subprocess.run") as run:
            for action, app in [("launch", "files"), ("lock", None)]:
                self.pc.execute(session, self.pc.prepare(session, action, app))
            popen.assert_not_called()
            run.assert_not_called()


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.pc = Companion({"origin": "http://127.0.0.1:8765"}, demo=True)
        self.server = Server(("127.0.0.1", 0), handler_for(self.pc))
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, body=None, **extra):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765", "Content-Type": "application/json"}
        headers.update(extra)
        conn.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
        response = conn.getresponse()
        result = (response.status, dict(response.getheaders()), response.read())
        conn.close()
        return result

    def test_auth_csrf_and_dns_rebinding(self):
        self.assertEqual(self.request("/api/status")[0], 401)
        self.assertEqual(self.request("/", Host="evil.example")[0], 403)
        self.assertEqual(self.request("/api/pair", {"code": self.pc.pair_code}, Origin="https://evil.example")[0], 403)
        status, headers, _ = self.request("/api/pair", {"code": self.pc.pair_code})
        self.assertEqual(status, 200)
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertEqual(self.request("/api/status", Cookie=cookie.split(";")[0])[0], 200)

    def test_static_allowlist_and_headers(self):
        status, headers, _ = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request("/../config.example.json")[0], 404)
        self.assertEqual(self.request("/api/pair", ["bad"])[0], 400)

    def test_secure_cookie_on_https(self):
        pc = Companion({"origin": "https://pc.example"}, demo=True)
        self.server.RequestHandlerClass = handler_for(pc)
        status, headers, _ = self.request("/api/pair", {"code": pc.pair_code}, Host="pc.example", Origin="https://pc.example")
        self.assertEqual(status, 200)
        self.assertIn("; Secure", headers["Set-Cookie"])


if __name__ == "__main__":
    unittest.main()
