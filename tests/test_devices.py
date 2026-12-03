import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from control_pc.server import Companion, Problem, Server, handler_for
from control_pc.devices import TRUST_SECONDS


class RememberedDevicesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'devices.json'
        self.config = {'origin': 'https://orbit.example.ts.net'}
        self.pc = self.restart()

    def tearDown(self): self.temp.cleanup()

    def restart(self): return Companion(self.config, demo=True, device_store=self.path)

    def test_remembered_survives_shutdown_and_restart(self):
        token = self.pc.pair(self.pc.pair_code, remember=True)
        key = self.pc.authenticate(token)
        self.pc.shutdown()
        restarted = self.restart()
        self.assertEqual(restarted.authenticate(token), key)
        self.assertTrue(restarted.status(key)['remembered_until'] > time.time())
        self.assertEqual(restarted.status()['devices'], 1)

    def test_temporary_session_is_not_persisted(self):
        token = self.pc.pair(self.pc.pair_code)
        with self.assertRaises(Problem): self.restart().authenticate(token)

    def test_remembered_session_can_execute_after_restart(self):
        token = self.pc.pair(self.pc.pair_code, remember=True)
        restarted = self.restart()
        session = restarted.authenticate(token)
        confirmation = restarted.prepare(session, 'lock', None)
        self.assertTrue(restarted.execute(session, confirmation)['demo'])

    def test_existing_session_can_be_remembered_without_code(self):
        token = self.pc.pair(self.pc.pair_code)
        self.pc.trust(self.pc.authenticate(token))
        self.restart().authenticate(token)
        with self.assertRaises(Problem): self.pc.trust('not-a-session')

    def test_only_hashes_are_stored_with_private_permissions(self):
        token = self.pc.pair(self.pc.pair_code, remember=True)
        saved = self.path.read_text()
        self.assertNotIn(token, saved)
        self.assertIn(hashlib.sha256(token.encode()).hexdigest(), saved)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_logout_and_revoke_survive_restart(self):
        first = self.pc.pair(self.pc.pair_code, remember=True)
        self.pc.rotate_pairing()
        second = self.pc.pair(self.pc.pair_code, remember=True)
        self.pc.logout(self.pc.authenticate(first))
        self.pc = self.restart()
        with self.assertRaises(Problem): self.pc.authenticate(first)
        self.pc.authenticate(second)
        self.pc.revoke()
        with self.assertRaises(Problem): self.restart().authenticate(second)

    def test_expired_trust_is_rejected(self):
        token = self.pc.pair(self.pc.pair_code, remember=True)
        with patch('time.time', return_value=time.time()+TRUST_SECONDS+1):
            with self.assertRaises(Problem): self.restart().authenticate(token)

    def test_corrupt_store_fails_closed(self):
        self.path.write_text('{"version":1,"devices":{"not-a-hash":9999999999}}')
        with self.assertRaises(ValueError): self.restart()

    def test_failed_persistence_does_not_grant_trust(self):
        with patch.object(self.pc.device_store, 'save', side_effect=OSError('write failed')):
            with self.assertRaises(OSError): self.pc.pair(self.pc.pair_code, remember=True)
        self.assertEqual(self.pc.sessions, {})
        self.assertEqual(self.pc.remembered, {})

    def test_http_trust_cookie_and_restart(self):
        server = Server(('127.0.0.1',0),handler_for(self.pc))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        def request(path, body=None, cookie=''):
            conn = http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            headers={'Host':'orbit.example.ts.net','Origin':'https://orbit.example.ts.net','Content-Type':'application/json','Cookie':cookie}
            conn.request('POST' if body is not None else 'GET',path,None if body is None else json.dumps(body),headers)
            r=conn.getresponse();result=r.status,dict(r.getheaders()),r.read();conn.close();return result
        try:
            self.assertEqual(request('/api/trust',{})[0],401)
            status,headers,_=request('/api/pair',{'code':self.pc.pair_code})
            self.assertEqual(status,200)
            cookie=headers['Set-Cookie'].split(';')[0]
            status,headers,_=request('/api/trust',{},cookie)
            self.assertEqual(status,200)
            self.assertIn('Max-Age='+str(TRUST_SECONDS),headers['Set-Cookie'])
            self.assertIn('; Secure',headers['Set-Cookie'])
            server.RequestHandlerClass=handler_for(self.restart())
            self.assertEqual(request('/api/status',cookie=cookie)[0],200)
            self.assertEqual(request('/api/logout',{},cookie)[0],200)
            server.RequestHandlerClass=handler_for(self.restart())
            self.assertEqual(request('/api/status',cookie=cookie)[0],401)
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__ == '__main__': unittest.main()
