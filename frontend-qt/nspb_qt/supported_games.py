"""Supported-games index, mirroring frontend/Sources/NXCore/SupportedGames.swift.

Reads every engine profile under ``<engineRoot>/dm/games/*/game.tsv``: only what
the profile states (name, edition from its first line, version, README notes).
No promise that a game runs, no download/buy action.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

NOTE_LIMIT = 320


@dataclass(frozen=True)
class SupportedGame:
    title_id: str
    name: str
    edition: str  # 'switch1' | 'switch2' | 'unknown'
    version: str | None
    notes: str


def _edition(first_line: str) -> str:
    if not first_line.startswith('#'):
        return 'unknown'
    if '(Switch 2' in first_line:
        return 'switch2'
    if '(Switch' in first_line:
        return 'switch1'
    return 'unknown'


def _notes(readme: Path) -> str:
    try:
        text = readme.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    paragraph: list[str] = []
    for raw in text.split('\n'):
        line = raw.strip()
        if line.startswith(('#', '|', '- ')):
            if paragraph:
                break
            continue
        if not line:
            if paragraph:
                break
            continue
        paragraph.append(line)
    out = ' '.join(paragraph).replace('`', '')
    out = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', out)
    if len(out) > NOTE_LIMIT:
        cut = out[:NOTE_LIMIT]
        end = cut.rfind('.')
        out = cut[:end + 1] if end > NOTE_LIMIT // 2 else cut.rstrip() + '…'
    return out


def read_profile(folder: Path) -> SupportedGame | None:
    try:
        text = (folder / 'game.tsv').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    title_id = name = package = first = ''
    builds: dict[str, str] = {}
    for index, line in enumerate(text.split('\n')):
        if index == 0:
            first = line
        cols = line.split('\t')
        if len(cols) < 2 or cols[0].startswith('#'):
            continue
        if cols[0] == 'title_id':
            title_id = cols[1].strip().upper()
        elif cols[0] == 'name':
            name = cols[1].strip()
        elif cols[0] == 'package' and not package:
            package = cols[1].strip()
        elif cols[0] == 'build' and len(cols) >= 3:
            builds.setdefault(cols[1].strip(), cols[2].strip())
    if len(title_id) != 16 or not name:
        return None
    shown = builds.get(package) or None
    if shown in ('', '?'):
        shown = None
    version = shown or (package or None)
    return SupportedGame(title_id, name, _edition(first), version, _notes(folder / 'README.md'))


def list_supported(engine_root: str) -> list[SupportedGame]:
    if not engine_root:
        return []
    games_dir = Path(engine_root) / 'dm' / 'games'
    try:
        folders = sorted(p for p in games_dir.iterdir() if p.is_dir())
    except OSError:
        return []
    out = [g for g in (read_profile(f) for f in folders) if g is not None]
    return sorted(out, key=lambda g: (g.name.casefold(), g.title_id))
