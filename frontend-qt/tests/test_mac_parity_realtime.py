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
try:
    from PySide6.QtCore import QObject  # noqa: F401
    HAS_QTCORE = True
except Exception:
    HAS_QTCORE = False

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
            self.assertEqual(w.build_stop_btn.objectName(), 'amberPill')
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
            # .4 Mac video: no Show-all-steps button, done detail stays visible
            self.assertTrue(w.show_all_steps_btn.isHidden())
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


    def test_audit_hero_radio_minibars_output_queue_log(self) -> None:
        from nspb_qt.model import Stage
        with tempfile.TemporaryDirectory() as td:
            m, w = self._window(Path(td))
            # Hero: one status chip, no extra chips, Manage labelled beside
            # the cream primary.
            w.hero.set_data(
                title_id='010015100B514000', title='Wonder', subtitle='',
                status_text=m.t('library.chip.notBuilt'), status_color='#ffc73d',
                primary_label=m.t('library.setUpBuild'), primary_enabled=True,
                manage_label=m.t('library.manage'), image_path=None,
                is_switch2=True, update_badge_text='1.5.8',
                unverified_label='unverified')
            self.assertFalse(w.hero.status_chip.isHidden())
            self.assertTrue(w.hero.unverified_chip.isHidden())
            self.assertTrue(w.hero.sw2_badge.isHidden())
            self.assertTrue(w.hero.update_badge.isHidden())
            self.assertEqual(w.hero.manage_btn.text(), m.t('library.manage'))
            self.assertFalse(w.hero.manage_btn.isHidden())
            self.assertEqual(w.hero.primary_btn.objectName(), 'heroPlay')
            # Jugar en: radios, not checks.
            w._refresh_target()
            for parts in (w._target_pc_parts, w._target_ios_parts):
                self.assertTrue(parts['radio_mode'])
                self.assertFalse(parts['radio'].isHidden())
                self.assertTrue(parts['check'].isHidden())
            # Status cards + ProgressCard.swift bars: short amber bar on the
            # right of the header (200px) and of the running row only (92px);
            # done/pending rows carry no bar (no white full-width lines).
            m.base_path = str(Path(td) / 'Game.nsp')
            m.out_dir = str(Path(td) / 'out')
            m.total_stages = 3
            m.stages = [
                Stage('extract', 'done', '', 100, 1),
                Stage('shaders', 'running', '', 50, 2),
                Stage('pack', 'pending', '', 0, 3),
            ]
            m.running = True
            w._refresh_stages()
            self.assertEqual(len(w._stage_bars), len(w._stage_rows))
            self.assertEqual(w.overall_bar.width(), 200)
            self.assertEqual(w.overall_bar.height(), 7)
            self.assertTrue(all(b.width() == 92 and b.height() == 6
                                for b in w._stage_bars))
            self.assertTrue(w._stage_bars[0].isHidden())   # done: no bar
            self.assertFalse(w._stage_bars[1].isHidden())  # running: 92px bar
            self.assertTrue(w._stage_bars[2].isHidden())   # pending: no bar
            self.assertAlmostEqual(w._stage_bars[1]._value, 0.5)
            self.assertTrue(all(w._status_card_values[k].text()
                                for k in ('target', 'progress', 'output')))
            # Salida + its footer stay visible while building, footer names it.
            w.running_setup.setChecked(False)
            w._refresh_build_inputs()
            self.assertFalse(w.destination_group.isHidden())
            self.assertFalse(w.destination_group.footer_label.isHidden())
            w._refresh_running()
            self.assertEqual(w.footer.text(), m.t('status.output', m.out_dir))
            self.assertEqual(w.build_btn.objectName(), 'amberPill')
            # Cola / registro estilo Mac.
            self.assertEqual(w.queue_card.stop_btn.objectName(), 'amberPill')
            self.assertEqual(w.queue_card.select_btn.objectName(), 'glassPill')
            self.assertEqual(w.log.objectName(), 'buildLog')
            self.assertEqual(w.copy_log_btn.objectName(), 'glassPill')

@unittest.skipUnless(HAS_QTCORE, 'model imports PySide6.QtCore')
class JsonProgressRealtimeTests(unittest.TestCase):
    """--progress json: the shader count moves little by little, not in 30 s jumps."""

    def _model(self):
        from nspb_qt.model import Model
        m = Model.__new__(Model)
        m.stages = []
        m.total_stages = 0
        m.log_tail = ''
        m._last_error = ''
        m.ipa_path = ''
        m.logs = []
        m.log = m.logs.append
        m.emits = 0
        class _Sig:
            def emit(inner):
                m.emits += 1
        m.stagesChanged = _Sig()
        return m

    def test_shader_count_updates_every_event_and_log_is_summarised(self) -> None:
        import json as _json
        m = self._model()
        m._on_line(_json.dumps({'ev': 'stage', 'k': 4, 'n': 6, 'name': 'iOS shaders'}))
        m._on_line(_json.dumps({'ev': 'step', 'k': 4, 'name': 'iOS shaders', 'step': 'compiling'}))
        for done in (563, 580, 601, 645, 707):
            m._on_line(_json.dumps({'ev': 'progress', 'k': 4, 'name': 'iOS shaders',
                                    'step': 'compiling', 'done': done, 'total': 11174,
                                    'unit': 'shaders', 'note': '10,631 not cached',
                                    'elapsed': 46.0}))
            st = m.stages[0]
            self.assertIn(f'{done:,} / 11,174 shaders', st.detail)
            self.assertNotIn('ETA', st.detail)  # clock/estimate live in the row clock, not the detail
            self.assertAlmostEqual(st.percent, done / 11174 * 100, places=3)
        # every event reached the window, the log kept only a summary
        self.assertGreaterEqual(m.emits, 7)
        progress_logs = [x for x in m.logs if 'compiling:' in x]
        self.assertEqual(len(progress_logs), 1)
        m._on_line(_json.dumps({'ev': 'stage_end', 'k': 4, 'name': 'iOS shaders',
                                'ok': True, 'summary': '11,174 shaders', 'elapsed': 600}))
        self.assertEqual(m.stages[0].state, 'done')
        self.assertEqual(m.stages[0].percent, 100.0)

    def test_eta_is_smoothed_not_swinging(self) -> None:
        from unittest import mock
        m = self._model()
        key = (4, 'compiling')
        with mock.patch('nspb_qt.model.time.monotonic', side_effect=[0, 31, 62, 93, 124]):
            self.assertIsNone(m._eta_smoothed(key, 563, 11174))
            etas = [m._eta_smoothed(key, d, 11174) for d in (645, 707, 900, 950)]
        # raw rates swing wildly; the smoothed ETA must not jump by 10x
        for a, b in zip(etas, etas[1:]):
            self.assertLess(max(a, b) / min(a, b), 3.0, etas)

    def test_say_event_reaches_log_and_ipa_path(self) -> None:
        import json as _json
        m = self._model()
        m._on_line(_json.dumps({'ev': 'say', 'msg': '[01:40:00] output IPA: /tmp/Game.ipa'}))
        self.assertEqual(m.ipa_path, '/tmp/Game.ipa')
        self.assertTrue(any('output IPA' in x for x in m.logs))


if __name__ == '__main__':
    unittest.main()
