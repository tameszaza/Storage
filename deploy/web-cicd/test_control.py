import io
import unittest
from unittest.mock import patch
from control import Handler
class Control(unittest.TestCase):
    def call(self,data):
        h=Handler.__new__(Handler);h.request=type('Connection',(),{'settimeout':lambda *a:None})()
        h.rfile=io.BytesIO(data);h.wfile=io.BytesIO()
        h.handle()
        return h.wfile.getvalue()
    @patch('control.subprocess.run')
    def test_fixed_command(self,run):
        self.assertIn(b'"ok":true',self.call(b'{"action":"recheck"}\n'))
        run.assert_called_once_with(['systemctl','--user','start','--no-block','tamestorage-web-deploy.service'],check=True,timeout=5)
    @patch('control.subprocess.run')
    def test_reject_other_operations(self,run):
        self.assertIn(b'"ok":false',self.call(b'{"action":"restart","command":"bad"}\n'))
        run.assert_not_called()
if __name__=='__main__':unittest.main()
