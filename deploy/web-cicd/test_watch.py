import unittest
from watch import Wake
class Notifications(unittest.TestCase):
    def test_ignore_untrusted_content(self):
        wake=Wake()
        for message in ('', 'touch /tmp/x', 'web:abc', 'web:1;echo x'):
            self.assertFalse(wake.event(dict(event='message',message=message),0))
        self.assertFalse(wake.event(dict(event='open',message='web:1'),0))
    def test_deduplicate(self):
        wake=Wake()
        self.assertTrue(wake.event(dict(event='message',message='web:1'),0))
        self.assertFalse(wake.event(dict(event='message',message='web:1'),1))
    def test_coalesce_bursts(self):
        wake=Wake()
        for n in range(3):self.assertTrue(wake.event(dict(event='message',message=f'web:{n}'),n))
        self.assertFalse(wake.event(dict(event='message',message='web:4'),4))
        self.assertTrue(wake.event(dict(event='keepalive'),301))
if __name__=='__main__': unittest.main()
