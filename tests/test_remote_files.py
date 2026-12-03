import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from control_pc.files import SharedFiles
from control_pc.remote import RemoteDesktop


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.files = SharedFiles(Path(self.temp.name) / 'shared')

    def tearDown(self): self.temp.cleanup()

    def test_roundtrip_no_overwrite(self):
        self.files.write('hello.txt', b'hello')
        self.assertEqual(self.files.read('hello.txt'), b'hello')
        self.assertEqual(self.files.list(), [{'name':'hello.txt','size':5}])
        with self.assertRaises(ValueError): self.files.write('hello.txt', b'changed')
        self.assertEqual(self.files.read('hello.txt'), b'hello')

    def test_traversal_and_hidden_names(self):
        for name in ['../secret','/etc/passwd','.hidden','a/b','a\\b','x\x00y','a\nb','']:
            with self.subTest(name=name), self.assertRaises(ValueError): self.files.read(name)

    def test_symlink_cannot_escape(self):
        secret=Path(self.temp.name)/'secret'
        secret.write_text('private')
        (self.files.root/'link').symlink_to(secret)
        self.assertEqual(self.files.list(), [])
        with self.assertRaises(OSError): self.files.read('link')


class InputTests(unittest.TestCase):
    def test_invalid_input_never_dispatches(self):
        remote=RemoteDesktop.__new__(RemoteDesktop)
        remote.dispatch=Mock()
        for event in [{'kind':'tap','x':float('nan'),'y':0}, {'kind':'move','x':2,'y':0},
                      {'kind':'key','key':'shell'}, {'kind':'scroll','amount':100},
                      {'kind':'text','text':'x'*257}, {'kind':'text','text':'\ud800'}]:
            with self.subTest(event=event), self.assertRaises(ValueError):remote.input(event)
        remote.dispatch.assert_not_called()

    def test_shortcut_releases_modifiers(self):
        remote=RemoteDesktop.__new__(RemoteDesktop)
        remote.enabled=True
        remote.session=Mock()
        remote.dispatch=lambda f:f()
        remote.input({'kind':'key','key':'switch'})
        self.assertEqual([c.args for c in remote.session.NotifyKeyboardKeysym.call_args_list],
                         [(0xffe9,True),(0xff09,True),(0xff09,False),(0xffe9,False)])


if __name__=='__main__':unittest.main()
