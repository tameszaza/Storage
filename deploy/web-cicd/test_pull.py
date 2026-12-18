import importlib.util
import json
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent))
import pull
class Deployment(unittest.TestCase):
    def scenario(self, drift=False, fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir()
            state=Path(tmp)/'state';state.mkdir()
            before=b'print("before")\n';after=b'print("after")\n'
            (root/'app.py').write_bytes(before)
            (root/'lib').mkdir()
            (root/'lib/fixed.py').write_bytes(b'# unchanged')
            old={'commit':'old','files':{'app.py':pull.digest(before),'lib/fixed.py':pull.digest(b'# unchanged')}}
            (state/'current.json').write_text(json.dumps(old))
            if drift:(root/'app.py').write_bytes(b'# local edit')
            def fetch(url):
                if '/runs?' in url:return json.dumps({'workflow_runs':[dict(status='completed',conclusion='success',head_sha='a'*40,head_repository={'full_name':'tameszaza/Storage'},html_url='run')]}).encode()
                if '/git/trees/' in url:return json.dumps({'tree':[dict(path='app.py',mode='100644',type='blob',sha=hashlib.sha1(b'blob '+str(len(after)).encode()+b'\0'+after).hexdigest()),dict(path='lib/fixed.py',mode='100644',type='blob',sha=hashlib.sha1(b'blob 11\0# unchanged').hexdigest())]}).encode()
                if url.endswith('/files.json'):return b'["app.py","lib/fixed.py"]'
                return after
            original_write=Path.write_bytes
            def guarded_write(path,data):
                if path==root/'lib/fixed.py':raise PermissionError('Unchanged source must not be rewritten')
                return original_write(path,data)
            with patch.object(Path,'write_bytes',guarded_write),patch.object(pull,'ROOT',root),patch.object(pull,'STATE',state),patch.object(pull,'fetch',side_effect=fetch),patch.object(pull,'up',side_effect=[RuntimeError('unhealthy'),None] if fail else None) as up:
                if drift or fail:
                    with self.assertRaises(RuntimeError):pull.main()
                    self.assertEqual(json.loads((state/'current.json').read_text()),old)
                    if fail:self.assertEqual((root/'app.py').read_bytes(),before)
                    if drift:up.assert_not_called()
                else:
                    pull.main()
                    self.assertEqual((root/'app.py').read_bytes(),after)
                    up.assert_called_once()
    def test_deployment(self):self.scenario()
    def test_drift(self):self.scenario(drift=True)
    def test_rollback(self):self.scenario(fail=True)
if __name__=='__main__':unittest.main()
