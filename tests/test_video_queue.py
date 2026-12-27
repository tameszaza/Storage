import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from lib import video_downloads as jobs


class VideoQueue(unittest.TestCase):
    def test_link_scope(self):
        for path in ['youtu.be/abcdefghijk?t=1','www.youtube.com/watch?v=abcdefghijk&list=PL',
                     'youtube.com/shorts/abcdefghijk','m.youtube.com/live/abcdefghijk',
                     'www.youtube-nocookie.com/embed/abcdefghijk']:
            self.assertEqual(jobs.youtube_url('https://' + path), 'https://www.youtube.com/watch?v=abcdefghijk')
        for path in ['youtube.com/watch?v=bad','youtu.be/a/b','youtube.com/playlist?list=PL',
                     'user@youtube.com/watch?v=abcdefghijk']:
            with self.assertRaises(ValueError):
                jobs.youtube_url('https://' + path)
        self.assertIsNone(jobs.youtube_url('https://example.com/watch?v=abcdefghijk'))

    def test_drain_and_delete(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp)/'queue.sqlite'
            with patch.object(jobs, 'DB', db), patch.object(jobs, 'ROOT', Path(temp)/'Movies'):
                key = jobs.enqueue('Example', 'https://youtu.be/abcdefghijk')
                self.assertTrue(db.with_suffix('.wake').exists())
                with patch.object(jobs,'download_youtube',side_effect=ValueError('Unavailable')) as yt:
                    jobs.worker()
                    yt.assert_called_once()
                self.assertFalse(db.with_suffix('.wake').exists())
                self.assertEqual(jobs.items()[0]['status'],'failed')
                jobs.remove(key)
                self.assertTrue(db.with_suffix('.wake').exists())
                jobs.worker()
                self.assertEqual(jobs.items(),[])
                self.assertFalse(db.with_suffix('.wake').exists())
