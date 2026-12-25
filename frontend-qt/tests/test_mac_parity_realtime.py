"""Mac parity round: real-time build progress and the Mac-shaped surfaces.

The latency tests spawn a child exactly like Model does (python -u plus
PYTHONUNBUFFERED from child_env) that prints progress lines with wall-clock
timestamps and no explicit flush, then read it back through
stream_process_lines and require each line to land within a second of being
emitted, long before the child exits. That is the Windows "updates every
10 s" bug: block-buffered pipes.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from PySide6.QtWidgets import QApplication  # noqa: F401
    HAS_QT = True
except Exception:
    HAS_QT = False

from nspb_qt import platform_util as pu


class RealtimePipelineTests(unittest.TestCase):
    def test_child_env_forces_unbuffered_python(self) -> None:
        self.assertEqual(pu.child_env().get('PYTHONUNBUFFERED'), '1')

    def test_shim_env_forces_unbuffered_python(self) -> None:
        from nspb_qt.win import shim
        self.assertEqual(shim.build_env().get('PYTHONUNBUFFERED'), '1')

    @unittest.skipUnless(HAS_QT, 'model imports PySide6')
    def test_progress_lines_arrive_within_a_second(self) -> None:
        from nspb_qt.model import stream_process_lines
        child = (
            "import time\n"
            "for i in range(4):\n"
            "    print(f'[5/6] shader split {i * 25}% splitting · {i} / 3 files · {time.time():.3f}')\n"
            "    time.sleep(0.25)\n"
            "print('done')\n"
        )
        proc = subprocess.Popen(
            [sys.executable, '-u', '-c', child],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=pu.child_env(), text=True)
        seen: list[tuple[float, str]] = []
        try:
            stream_process_lines(proc, lambda line: seen.append((time.time(), line)))
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
        progress = [(at, line) for at, line in seen if 'shader split' in line]
        self.assertEqual(len(progress), 4)
        for arrived, line in progress:
            emitted = float(line.rsplit('·', 1)[1])
            self.assertLess(arrived - emitted, 1.0, line)
        # First line must arrive while the child is still running, not at EOF.
        self.assertLess(progress[0][0], progress[-1][0])

    @unittest.skipUnless(HAS_QT, 'model imports PySide6')
    def test_carriage_return_updates_stream_without_newline(self) -> None:
        from nspb_qt.model import stream_process_lines
        child = (
            "import sys, time\n"
            "for i in range(3):\n"
            "    sys.stdout.write(f'splitting {i}/2\\r')\n"
            "    time.sleep(0.15)\n"
            "sys.stdout.write('splitting 2/2\\n')\n"
        )
        proc = subprocess.Popen(
            [sys.executable, '-u', '-c', child],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=pu.child_env(), text=True)
        seen: list[tuple[float, str]] = []
        started = time.time()
        try:
            stream_process_lines(proc, lambda line: seen.append((time.time() - started, line)))
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
        self.assertEqual([line for _at, line in seen],
                         ['splitting 0/2', 'splitting 1/2', 'splitting 2/2', 'splitting 2/2'])
        self.assertLess(seen[0][0], 0.6)


@unittest.skipUnless(HAS_QT, 'needs PySide6')
class MacParityUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, td: Path):
        from unittest import mock
        from nspb_qt import library as lib
        from nspb_qt import model as model_mod
        from nspb_qt.model import Model
        from nspb_qt.ui import MainWindow
        with mock.patch.object(lib, 'default_state_dir', return_value=td), \
             mock.patch.object(model_mod, 'QSettings',
                               lambda *a, **k: __import__('PySide6.QtCore', fromlist=['QSettings']).QSettings(
                                   str(td / 's.ini'),
                                   __import__('PySide6.QtCore', fromlist=['QSettings']).QSettings.IniFormat)), \
             mock.patch.object(Model, 'check_deps', lambda self: None):
            m = Model()
            w = MainWindow(m)
        w._init_timer.stop()
        self.addCleanup(w.deleteLater)
        self.addCleanup(m.deleteLater)
        return m, w

    def test_game_menu_matches_mac_order(self) -> None:
        from nspb_qt import library as lib
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            game = lib.LibraryGame(title_id='010015100B514000', name='Wonder')
            menu = w._build_game_menu(game, card_context=False)
            labels = [a.text() for a in menu.actions() if a.text()]
            labels += [b.text() for b in menu.findChildren(
                __import__('PySide6.QtWidgets', fromlist=['QPushButton']).QPushButton)]
            self.assertEqual(labels[:6], [
                'Build game…', m.t('console.gamePage.options'),
                m.t('saves.menu'), m.t('cheats.menu'), 'Amiibo…',
                m.t('library.changeArtwork')])
            self.assertLess(labels.index(m.t('library.rename')), labels.index(m.t('library.remove')))
            self.assertLess(labels.index(m.t('library.remove')), labels.index(m.t('delete.menu')))
            self.assertIn(m.t('library.rename'), labels)

    def test_stop_build_is_red_outline_and_log_row(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            self.assertEqual(w.build_stop_btn.objectName(), 'dangerOutline')
            self.assertTrue(w.log_toggle_btn.text().startswith(m.t('build.log')))
            self.assertEqual(w.log_group.title_label.text(), m.t('section.log'))
            self.assertEqual(w.coll_supported_btn.text(), m.t('supported.title'))
            self.assertEqual(w.activity_bar.height(), 48)

    def test_stages_hide_pending_until_show_all_and_done_detail(self) -> None:
        from nspb_qt.model import Stage
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            m.total_stages = 3
            m.stages = [
                Stage('extract v0', 'done', '19,016 files', 100, 1),
                Stage('shader split', 'running', 'splitting · 1 / 2 files', 50, 2),
                Stage('IPA pack', 'pending', '', 0, 3),
            ]
            m.running = True
            w._refresh_stages()
            visible = [st.name for st, _i, _d, _p in w._stage_rows]
            self.assertEqual(visible, ['extract v0', 'shader split'])
            self.assertFalse(w.show_all_steps_btn.isHidden())
            self.assertEqual(w._stage_rows[0][2].text(), '19,016 files')
            w._toggle_show_all_steps()
            visible = [st.name for st, _i, _d, _p in w._stage_rows]
            self.assertEqual(len(visible), 3)
            m.running = False
            for st in m.stages:
                st.state = 'done'
            w._refresh_stages()
            self.assertTrue(not w.stage_badge.isHidden())
            self.assertEqual(w.overall_pct.text(), '100%')


if __name__ == '__main__':
    unittest.main()
