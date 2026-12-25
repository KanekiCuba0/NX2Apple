"""Builds opens empty (only prod.keys survives); a game picked from the
Library preloads; a selected .nup shows clean name + photo, with a manual
photo/name that persists."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from PySide6.QtWidgets import QApplication  # noqa: F401
    HAS_QT = True
except Exception:
    HAS_QT = False

from nspb_qt import library as lib


class CleanNameTests(unittest.TestCase):
    def test_site_junk_stripped(self) -> None:
        self.assertEqual(
            lib.clean_game_name('Crash Bandicoot 4 It s About Time ROMSNS.COM.nsp'),
            "Crash Bandicoot 4 It's About Time")

    def test_sibling_artwork(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            nup = Path(td) / 'Mario Kart World.nup'
            nup.write_bytes(b'x')
            self.assertEqual(lib.sibling_artwork_path(str(nup)), '')
            cover = Path(td) / 'cover.jpg'
            cover.write_bytes(b'x')
            self.assertEqual(lib.sibling_artwork_path(str(nup)), str(cover))
            own = Path(td) / 'Mario Kart World.png'
            own.write_bytes(b'x')
            self.assertEqual(lib.sibling_artwork_path(str(nup)), str(own))


@unittest.skipUnless(HAS_QT, 'needs PySide6')
class BuildFormResetUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, td: Path):
        from unittest import mock
        from nspb_qt import model as model_mod
        from nspb_qt.model import Model
        from nspb_qt.ui import MainWindow
        from PySide6.QtCore import QSettings
        with mock.patch.object(lib, 'default_state_dir', return_value=td), \
             mock.patch.object(model_mod, 'QSettings',
                               lambda *a, **k: QSettings(str(td / 's.ini'),
                                                         QSettings.IniFormat)), \
             mock.patch.object(Model, 'check_deps', lambda self: None):
            m = Model()
            w = MainWindow(m)
        w._init_timer.stop()
        self.addCleanup(w.deleteLater)
        self.addCleanup(m.deleteLater)
        return m, w

    def test_entering_builds_clears_form_keeps_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            keys = Path(td) / 'prod.keys'
            keys.write_text('k')
            game = lib.LibraryGame(
                title_id='0100000000010000', name='Crash Bandicoot 4 ROMSNS.COM',
                inputs={'base': [str(Path(td) / 'crash.nsp')]})
            m.library.upsert(game)
            m.library.select(game.title_id)
            m.base_path = str(Path(td) / 'crash.nsp')
            m.update_path = str(Path(td) / 'upd.nsp')
            m.dlc_paths = [str(Path(td) / 'dlc.nsp')]
            m.out_dir = str(Path(td) / 'out')
            m.keys_path = str(keys)
            w._switch_page('builds')
            self.assertEqual(m.base_path, '')
            self.assertEqual(m.update_path, '')
            self.assertEqual(m.dlc_paths, [])
            self.assertEqual(m.out_dir, '')
            self.assertEqual(m.keys_path, str(keys))
            self.assertTrue(w.build_header.isHidden())
            self.assertFalse(w.build_heading.isHidden())
            self.assertEqual(len(m.library.games), 1)  # library untouched

    def test_library_preload_keeps_game_and_manual_photo_name(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            nup = Path(td) / 'Mario Kart World ROMSNS.COM.nup'
            nup.write_bytes(b'x')
            cover = Path(td) / 'cover.png'
            cover.write_bytes(b'x')
            m.base_path = str(nup)
            w._open_builds_keeping_form()
            self.assertEqual(m.base_path, str(nup))
            self.assertEqual(w.build_title.text(), 'Mario Kart World')
            self.assertFalse(w.build_art_btn.isHidden())
            self.assertFalse(w.build_rename_btn.isHidden())
            self.assertEqual(w._build_icon_art, str(cover))
            # manual photo persists keyed by the game, used in Library too
            game = w._ensure_build_library_game()
            self.assertIsNotNone(game)
            photo = Path(td) / 'mine.jpg'
            photo.write_bytes(b'x')
            m.artwork.set_custom(game.title_id, str(photo))
            w._build_icon_art = None
            w._refresh_build_header()
            self.assertEqual(w._build_icon_art, str(photo))
            self.assertEqual(m.artwork.image_path(game.title_id), str(photo))


if __name__ == '__main__':
    unittest.main()
