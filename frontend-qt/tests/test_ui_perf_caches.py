"""UI performance: artwork/SVG caches, card reuse, progress repaint guards.

The Dark Glass look is unchanged; these pin the mechanisms that keep it fluid:
artwork is decoded/scaled once to display size, identical icons are shared,
a reused card updates in place, and sub-pixel progress does not repaint.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication
    HAS_QT = True
except Exception:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, 'needs PySide6')
class UiPerfCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _banner(self) -> str:
        fd, path = tempfile.mkstemp(suffix='.png')
        os.close(fd)
        pm = QPixmap(1920, 1080)
        pm.fill(QColor(40, 60, 90))
        assert pm.save(path)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        return path

    def test_artwork_cached_at_display_size(self) -> None:
        from nspb_qt import widgets
        path = self._banner()
        a = widgets.cached_artwork_pixmap(path, 220, 122)
        b = widgets.cached_artwork_pixmap(path, 220, 122)
        self.assertIs(a, b)  # decoded/scaled once
        self.assertEqual((a.width(), a.height()), (440, 244))  # 2x HiDPI exact
        self.assertEqual(a.devicePixelRatio(), 2.0)

    def test_svg_pixmap_cached(self) -> None:
        from nspb_qt import widgets
        a = widgets.render_svg_pixmap(widgets.svg_gamepad(), 30)
        b = widgets.render_svg_pixmap(widgets.svg_gamepad(), 30)
        self.assertIs(a, b)

    def test_card_update_state_in_place(self) -> None:
        from nspb_qt import style
        from nspb_qt.widgets import GameCardWidget
        card = GameCardWidget(title_id='0100', title='A', image_path=None,
                              selected=False, dot_color=style.NEUTRAL_DOT,
                              is_switch2=False, built=False)
        card.update_state(title='A', image_path=None, selected=True,
                          dot_color=style.GREEN, is_switch2=False,
                          switch2_label='Switch 2', built=True, building=False,
                          queued=False, has_ios=False, missing=False)
        self.assertTrue(card.selected)
        self.assertTrue(card.built)
        self.assertEqual(card.status_text, '')  # built: no attention chip

    def test_segmented_bar_skips_subpixel_repaint(self) -> None:
        from nspb_qt.widgets import SegmentedProgressBar
        bar = SegmentedProgressBar()
        bar.set_progress(0.5000, [(1.0, 0.5000, 'running')])
        first = bar._segments
        bar.set_progress(0.5001, [(1.0, 0.5001, 'running')])
        self.assertIs(bar._segments, first)  # no visible change, no repaint
        bar.set_progress(0.5100, [(1.0, 0.5100, 'running')])
        self.assertIsNot(bar._segments, first)


if __name__ == '__main__':
    unittest.main()
