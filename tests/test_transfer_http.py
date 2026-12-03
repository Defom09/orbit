import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from control_pc.files import SharedFiles
from control_pc.server import Companion, Server, handler_for


class TransferHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.pc=Companion({'origin':'https://orbit.example.ts.net'}, demo=True)
        self.pc.shared=SharedFiles(Path(self.temp.name)/'shared')
        self.cookie='orbit='+self.pc.pair(self.pc.pair_code)
        self.server=Server(('127.0.0.1',0),handler_for(self.pc))
        self.thread=threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()

    def request(self,path,body=None,paired=True,origin='https://orbit.example.ts.net'):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        headers={'Host':'orbit.example.ts.net','Origin':origin,
                 'Content-Type':'application/octet-stream' if path.startswith('/api/files/upload?') else 'application/json'}
        if paired:headers['Cookie']=self.cookie
        conn.request('POST' if body is not None else 'GET',path,body,headers)
        r=conn.getresponse();result=r.status,r.read();conn.close();return result

    def test_authenticated_file_roundtrip_and_revoke(self):
        self.assertEqual(self.request('/api/files/upload?name=hello.txt',b'hello')[0],200)
        self.assertEqual(self.request('/api/files/download?name=hello.txt'),(200,b'hello'))
        self.assertEqual(json.loads(self.request('/api/files')[1])['files'][0]['name'],'hello.txt')
        self.pc.revoke()
        self.assertEqual(self.request('/api/files/download?name=hello.txt')[0],401)

    def test_unpaired_and_cross_site_requests_cannot_transfer(self):
        self.assertEqual(self.request('/api/files/upload?name=bad',b'data',paired=False)[0],401)
        self.assertEqual(self.request('/api/files/upload?name=bad',b'data',origin='https://evil.example')[0],403)
        self.assertEqual(self.request('/api/files',paired=False)[0],401)
        self.assertEqual(self.pc.shared.list(),[])

    def test_control_requires_auth_and_local_enable(self):
        self.assertEqual(self.request('/api/screen',paired=False)[0],401)
        self.assertEqual(self.request('/api/input',b'{"kind":"key","key":"enter"}',paired=False)[0],401)
        self.assertEqual(self.request('/api/screen')[0],409)
        self.assertEqual(self.request('/api/input',b'{"kind":"key","key":"enter"}')[0],409)


if __name__=='__main__':unittest.main()
