"""Verify all Omarchy Debian themes render cleanly and desktop configs parse validly."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
OVERLAY = PROJECT / 'overlay'
THEME_SCRIPT = OVERLAY / 'usr/local/bin/omarchy-theme-set'
DATA_DIR = OVERLAY / 'usr/share/omarchy-debian'
EXPECTED_THEMES = (
    'tokyo-night', 'catppuccin-mocha', 'gruvbox-dark', 'nord', 'kanagawa', 'obsidian-mono',
)
EXPECTED_FILES = (
    '.local/share/themes/Omarchy-Current/openbox-3/themerc',
    '.config/waybar/colors.css',
    '.config/fuzzel/fuzzel.ini',
    '.config/foot/colors.ini',
    '.config/mako/config',
    '.config/nvim/colors/omarchy.lua',
    '.config/btop/themes/omarchy.theme',
    '.config/tmux/omarchy-theme.conf',
    '.config/omarchy/theme',
    '.config/omarchy/background',
)


class TestThemesAndConfigs(unittest.TestCase):
    def test_all_themes_render(self):
        listing = subprocess.check_output(
            [sys.executable, str(THEME_SCRIPT), '--list', '--data-dir', str(DATA_DIR)],
            text=True,
        ).splitlines()
        self.assertEqual(sorted(listing), sorted(EXPECTED_THEMES))

        for theme in EXPECTED_THEMES:
            with self.subTest(theme=theme), tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                subprocess.run(
                    [sys.executable, str(THEME_SCRIPT), theme,
                     '--home', str(home), '--data-dir', str(DATA_DIR), '--no-reload'],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
                for rel in EXPECTED_FILES:
                    target = home / rel
                    self.assertTrue(target.is_file(), f'missing {rel} for {theme}')
                    content = target.read_text()
                    self.assertIsNone(re.search(r'\{[a-z][a-z0-9_]*\}', content), rel)
                self.assertEqual((home / '.config/omarchy/theme').read_text().strip(), theme)

    def test_labwc_rc_xml_valid_and_upstream_compatible(self):
        rc_path = OVERLAY / 'home/tablet/.config/labwc/rc.xml'
        tree = ET.parse(rc_path)
        root = tree.getroot()
        self.assertEqual(root.tag, 'labwc_config')
        text = rc_path.read_text()
        for patched_tag in ('<handoverDirectory>', '<overview', '<onScreenKeyboard', '<startupPicture>'):
            self.assertNotIn(patched_tag, text, f'unexpected Orchard-patched tag {patched_tag}')

    def test_waybar_config_valid_json(self):
        cfg_path = OVERLAY / 'home/tablet/.config/waybar/config.jsonc'
        parsed = json.loads(cfg_path.read_text())
        self.assertIn('custom/omarchy', parsed['modules-left'])
        self.assertIn('custom/kbd', parsed['modules-left'])
        self.assertIn('battery', parsed['modules-right'])


if __name__ == '__main__':
    unittest.main()
