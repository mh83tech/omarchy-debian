"""Verify Orchard distribution contract: no build script imports orchard Python directly."""
import ast
import os
from pathlib import Path
import unittest

PROJECT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {'tests', '.orchard', '.venv', 'out', '.git', '__pycache__'}


def scripts():
    for root, dirs, files in os.walk(PROJECT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(root) / name
            if path.suffix == '.py' or (not path.suffix and path.read_bytes()[:30].startswith(b'#!/usr/bin/env python')):
                yield path


class TestNoOrchardImports(unittest.TestCase):
    def test_no_script_imports_orchard(self):
        checked = 0
        for path in scripts():
            checked += 1
            for node in ast.walk(ast.parse(path.read_text(), str(path))):
                names = (
                    [alias.name for alias in node.names] if isinstance(node, ast.Import)
                    else [node.module or ''] if isinstance(node, ast.ImportFrom) and not node.level
                    else []
                )
                for name in names:
                    with self.subTest(script=str(path.relative_to(PROJECT)), imports=name):
                        self.assertNotEqual(name.split('.')[0], 'orchard')
        self.assertGreater(checked, 4)


if __name__ == '__main__':
    unittest.main()
