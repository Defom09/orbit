import unittest
from control_pc.server import Companion, Problem


class CodeFreeTests(unittest.TestCase):
    def make_pc(self):
        return Companion({'origin': 'http://127.0.0.1:8765',
                          'code_free_access': True, 'apps': {}}, demo=True)

    def test_connect_without_cookie_across_restart(self):
        for pc in (self.make_pc(), self.make_pc()):
            session = pc.authenticate('')
            self.assertTrue(pc.active(session))
            confirmation = pc.prepare(session, 'lock', None)
            self.assertTrue(pc.execute(session, confirmation)['ok'])

    def test_revoke_stops_code_free_access(self):
        pc = self.make_pc()
        session = pc.authenticate('')
        pc.revoke()
        self.assertFalse(pc.active(session))
        with self.assertRaises(Problem):
            pc.authenticate('')

    def test_pair_endpoint_accepts_old_client_without_code(self):
        pc = self.make_pc()
        self.assertTrue(pc.authenticate(pc.pair('', remember=False)))

    def test_only_pinned_phone_identity_is_allowed(self):
        from email.message import Message
        from unittest.mock import patch
        pc = self.make_pc()
        pc.config.update(allowed_phone_ips=['100.83.161.81'], allowed_phone_id='phone-id')
        headers = Message()
        headers['X-Forwarded-For'] = '100.83.161.81'
        with patch.object(pc, 'phone_identity', return_value='phone-id'):
            pc.authorize_phone(headers)
        with patch.object(pc, 'phone_identity', return_value='another-device'):
            with self.assertRaises(Problem):
                pc.authorize_phone(headers)
        for value in ['', '100.100.100.100', '100.100.100.100, 100.83.161.81']:
            headers.replace_header('X-Forwarded-For', value)
            with self.assertRaises(Problem):
                pc.authorize_phone(headers)
        headers.replace_header('X-Forwarded-For', '100.83.161.81')
        headers['X-Forwarded-For'] = '100.83.161.81'
        with self.assertRaises(Problem):
            pc.authorize_phone(headers)

    def test_missing_phone_header_and_funnel_are_denied(self):
        from email.message import Message
        pc = self.make_pc()
        with self.assertRaises(Problem):
            pc.authorize_phone(Message())
        headers = Message()
        headers['X-Forwarded-For'] = '100.83.161.81'
        headers['Tailscale-Funnel-Request'] = '?1'
        with self.assertRaises(Problem):
            pc.authorize_phone(headers)
