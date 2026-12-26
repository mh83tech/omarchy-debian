"""Verify boot artwork generation (OSPL splash and m1n1_logo_256128)."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class TestArtwork(unittest.TestCase):
    def test_build_artwork_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'art'
            subprocess.run(
                [sys.executable, str(PROJECT / 'boot/build-artwork.py'), '--output', str(out)],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            splash = (out / 'splash').read_bytes()
            self.assertEqual(splash[:4], b'OSPL')
            width, height = struct.unpack_from('<II', splash, 4)
            self.assertGreater(width, 0)
            self.assertEqual(width, height)
            self.assertEqual(len(splash), 12 + width * height * 4)

            logo = (out / 'logo.bin').read_bytes()
            self.assertTrue(logo.startswith(b'm1n1_logo_256128'))
            self.assertEqual(len(logo), 16 + (256 * 256 + 128 * 128) * 4)


if __name__ == '__main__':
    unittest.main()
