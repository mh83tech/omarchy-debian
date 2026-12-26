"""Check shell syntax for all POSIX sh and bash scripts in the repository."""
from pathlib import Path
import subprocess
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class TestShellScripts(unittest.TestCase):
    def test_posix_sh_syntax(self):
        checked = 0
        targets = [PROJECT / 'base/install-base', PROJECT / 'mesa/build-inside.sh']
        for path in sorted((PROJECT / 'overlay').rglob('*')):
            if not path.is_file():
                continue
            head = path.read_bytes()[:30]
            if head.startswith(b'#!/bin/sh'):
                targets.append(path)
        for path in targets:
            checked += 1
            with self.subTest(script=str(path.relative_to(PROJECT))):
                res = subprocess.run(['sh', '-n', str(path)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
        self.assertGreater(checked, 8)

    def test_bashrc_syntax(self):
        bashrc = PROJECT / 'overlay/home/tablet/.bashrc'
        res = subprocess.run(['bash', '-n', str(bashrc)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == '__main__':
    unittest.main()
