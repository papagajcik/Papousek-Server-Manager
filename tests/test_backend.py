import unittest
from unittest.mock import patch
from backend import action, remote_path, transfer, quote_sftp
class BackendTests(unittest.TestCase):
    def test_action(self):
        self.assertEqual(action('docker','logs','web'),'docker logs --tail 200 -- web')
        self.assertEqual(action('services','restart','nginx.service'),'systemctl restart --no-pager -- nginx.service')
        for name in ['x;id','--help','a b']:
            with self.assertRaises(ValueError): action('docker','start',name)
    def test_paths(self):
        self.assertEqual(remote_path('/tmp','a b'),'/tmp/a b')
        for name in ['..','a/b','a\nb']:
            with self.assertRaises(ValueError): remote_path('/',name)
        with self.assertRaises(ValueError):quote_sftp('a\nb')
    @patch('backend.subprocess.run')
    def test_transfer(self,run):
        transfer(dict(host='::1',user='me',port=22),'get','/a b','/tmp/b')
        args,kw=run.call_args
        self.assertIn('StrictHostKeyChecking=yes',args[0]); self.assertEqual(args[0][-1],'me@[::1]'); self.assertEqual(kw['input'],'get "/a b" "/tmp/b"\n')
if __name__=='__main__':unittest.main()
