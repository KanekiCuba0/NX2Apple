import tempfile
import unittest
from pathlib import Path

from nspb_qt.supported_games import list_supported


class SupportedGamesTest(unittest.TestCase):
    def test_reads_profiles_like_swift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / 'dm' / 'games' / 'kirby'
            game.mkdir(parents=True)
            (game / 'game.tsv').write_text(
                '# Game profile of Kirby (Switch 2, update 1.1.0)\n'
                'title_id\t0100abcdef000000\nname\tKirby Demo\n'
                'package\tv393216\nbuild\tv393216\t1.4.1\n', encoding='utf-8')
            (game / 'README.md').write_text('# Kirby\n\nRuns `well` [here](x).\n\nMore.\n', encoding='utf-8')
            bad = root / 'dm' / 'games' / 'bad'
            bad.mkdir()
            (bad / 'game.tsv').write_text('name\tNo ID\n', encoding='utf-8')
            games = list_supported(str(root))
            self.assertEqual(len(games), 1)
            self.assertEqual(games[0].title_id, '0100ABCDEF000000')
            self.assertEqual(games[0].edition, 'switch2')
            self.assertEqual(games[0].version, '1.4.1')
            self.assertEqual(games[0].notes, 'Runs well here.')

    def test_missing_root_is_empty(self):
        self.assertEqual(list_supported(''), [])
        self.assertEqual(list_supported('/nonexistent-xyz'), [])


if __name__ == '__main__':
    unittest.main()
