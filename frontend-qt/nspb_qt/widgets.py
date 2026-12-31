"""Custom QPainter widgets, inline vector icons, and card primitives aligned with Dark Glass tokens."""
from __future__ import annotations

import os
import re
from collections import OrderedDict

from PySide6.QtCore import QByteArray, QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QSyntaxHighlighter,
    QTextCharFormat,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

try:
    import shiboken6
except ImportError:  # pragma: no cover - headless stub environments
    shiboken6 = None  # type: ignore[assignment]

from . import style


def apply_float_shadow(widget: QWidget) -> None:
    """Deep shadow for floating popovers/menus (LauncherPalette.dropdownShadow:
    black 0.5, Swift radius 18, y 6; Qt blurRadius is roughly twice Swift's radius)."""
    if widget.graphicsEffect() is not None:
        return
    shadow = QGraphicsDropShadowEffect(widget)
    # 24 vs 36: blur cost grows with radius squared; at this alpha/offset the
    # difference is invisible on the dark glass, the repaint is not.
    shadow.setBlurRadius(24.0)
    shadow.setOffset(0.0, 6.0)
    shadow.setColor(QColor(0, 0, 0, 128))
    widget.setGraphicsEffect(shadow)


_KEYBOARD_FOCUS_REASONS = (
    Qt.TabFocusReason,
    Qt.BacktabFocusReason,
    Qt.ShortcutFocusReason,
)

_FOCUS_FILTER_EVENTS = (
    QEvent.Type.FocusIn,
    QEvent.Type.FocusOut,
    QEvent.Type.MouseButtonPress,
)


def _is_valid_qobject(obj: object) -> bool:
    if obj is None:
        return False
    if shiboken6 is not None:
        try:
            return bool(shiboken6.isValid(obj))
        except Exception:
            return False
    return True


class KeyboardFocusFilter(QObject):
    """Widget-scoped event filter providing CSS :focus-visible semantics via dynamic property `kbFocus`."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event is None:
            return False
        etype = event.type()
        if etype not in _FOCUS_FILTER_EVENTS:
            return False
        if not _is_valid_qobject(watched) or not isinstance(watched, QWidget):
            return False
        if isinstance(watched, (QLineEdit, QPlainTextEdit)):
            return False
        if etype == QEvent.Type.FocusIn:
            reason_fn = getattr(event, 'reason', None)
            reason = reason_fn() if callable(reason_fn) else None
            is_kb = reason in _KEYBOARD_FOCUS_REASONS
            self._set_kb_focus(watched, is_kb, repolish=True)
        elif etype == QEvent.Type.FocusOut:
            try:
                had_kb = bool(watched.property('kbFocus'))
            except RuntimeError:
                return False
            if had_kb:
                # On FocusOut, skip unpolish/polish to avoid touching half-destroyed widgets
                # during ~QWidget(), and mark _kbPolishDirty so a subsequent pointer FocusIn
                # or MouseButtonPress repolishes away the cached cream border.
                self._set_kb_focus(watched, False, repolish=False)
        elif etype == QEvent.Type.MouseButtonPress:
            try:
                had_kb = bool(watched.property('kbFocus'))
                dirty = bool(watched.property('_kbPolishDirty'))
            except RuntimeError:
                return False
            if had_kb or dirty:
                self._set_kb_focus(watched, False, repolish=True)
        return False

    @staticmethod
    def _set_kb_focus(widget: QWidget, active: bool, *, repolish: bool = True) -> None:
        if not _is_valid_qobject(widget):
            return
        try:
            cur_kb = bool(widget.property('kbFocus'))
            dirty = bool(widget.property('_kbPolishDirty'))
            if cur_kb == active and (not repolish or not dirty):
                return
            widget.setProperty('kbFocus', active)
            if not repolish:
                if cur_kb != active:
                    widget.setProperty('_kbPolishDirty', True)
            else:
                did_repolish = False
                if widget.isVisible():
                    win = widget.window()
                    if _is_valid_qobject(win) and win.isVisible() and not getattr(win, '_window_closed', False):
                        st = widget.style()
                        if _is_valid_qobject(st):
                            st.unpolish(widget)
                            st.polish(widget)
                            did_repolish = True
                if did_repolish or not dirty:
                    widget.setProperty('_kbPolishDirty', False)
            if widget.isVisible():
                widget.update()
        except RuntimeError:
            pass


def install_keyboard_focus_filter(target: QObject | None = None) -> KeyboardFocusFilter | None:
    """Install `KeyboardFocusFilter` on interactive child controls under a `QWidget` subtree.

    Never installs an application-wide filter on `QApplication` because routing every internal C++
    `QObject` event (`ChildRemoved`, `Destroy`, `DeferredDelete`, platform backing stores) through a
    Shiboken Python wrapper triggers polymorphic RTTI / half-destroyed vtable crashes on Windows MSVC.
    """
    if target is None or not isinstance(target, QWidget) or not _is_valid_qobject(target):
        return None
    win = target.window()
    host = win if isinstance(win, QWidget) and _is_valid_qobject(win) else target
    existing = getattr(host, '_nspb_kb_focus_filter', None)
    if isinstance(existing, KeyboardFocusFilter) and _is_valid_qobject(existing):
        flt = existing
    else:
        flt = KeyboardFocusFilter(host)
        setattr(host, '_nspb_kb_focus_filter', flt)

    candidates: list[QWidget] = []
    if isinstance(target, (QAbstractButton, QComboBox)):
        candidates.append(target)
    candidates.extend(target.findChildren(QAbstractButton))
    candidates.extend(target.findChildren(QComboBox))

    for w in candidates:
        if not _is_valid_qobject(w):
            continue
        if w.objectName().startswith('qt_') or isinstance(w.parentWidget(), (QLineEdit, QPlainTextEdit)):
            continue
        if not getattr(w, '_nspb_kb_flt_attached', False):
            w.installEventFilter(flt)
            setattr(w, '_nspb_kb_flt_attached', True)
    return flt


# ---------------------------------------------------------------- inline monochrome SVG icons


_SVG_PIXMAP_CACHE: OrderedDict[tuple[str, int, float], QPixmap] = OrderedDict()
_ARTWORK_CACHE: OrderedDict[tuple[str, int, int, int], QPixmap] = OrderedDict()
_ARTWORK_CACHE_MAX = 96


def cached_artwork_pixmap(path: str, width: int, height: int) -> QPixmap | None:
    """Artwork decoded and smooth-scaled ONCE to its exact display size (2x for
    HiDPI), centre-cropped like the paint code did. Painting then blits 1:1
    instead of rescaling a full-resolution banner on every hover/scroll/frame,
    which was the main library jank. Same pixels, same crop, cached by
    path+mtime+size so a replaced banner still refreshes."""
    if not path or width <= 0 or height <= 0:
        return None
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return None
    key = (path, mtime, width, height)
    hit = _ARTWORK_CACHE.get(key)
    if hit is not None:
        _ARTWORK_CACHE.move_to_end(key)
        return hit
    pm = QPixmap(path)
    if pm.isNull():
        return None
    tw, th = width * 2, height * 2
    scaled = pm.scaled(tw, th, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width() - tw) // 2)
    y = max(0, (scaled.height() - th) // 2)
    out = scaled.copy(x, y, tw, th)
    out.setDevicePixelRatio(2.0)
    _ARTWORK_CACHE[key] = out
    while len(_ARTWORK_CACHE) > _ARTWORK_CACHE_MAX:
        _ARTWORK_CACHE.popitem(last=False)
    return out


def cached_scaled_pixmap(path: str, max_width: int) -> QPixmap | None:
    """Full-aspect artwork capped at max_width device px (hero banner): the
    paint crop/focal point stays identical, the source it rescales per frame
    is just no longer a multi-megapixel original."""
    if not path:
        return None
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return None
    key = (path, mtime, max_width, 0)
    hit = _ARTWORK_CACHE.get(key)
    if hit is not None:
        _ARTWORK_CACHE.move_to_end(key)
        return hit
    pm = QPixmap(path)
    if pm.isNull():
        return None
    if pm.width() > max_width:
        pm = pm.scaledToWidth(max_width, Qt.SmoothTransformation)
    _ARTWORK_CACHE[key] = pm
    while len(_ARTWORK_CACHE) > _ARTWORK_CACHE_MAX:
        _ARTWORK_CACHE.popitem(last=False)
    return pm


def render_svg_pixmap(svg_markup: str, size: int, *, dpr: float = 2.0) -> QPixmap:
    """Render an inline monochrome SVG string to a crisp HiDPI QPixmap (cached:
    the same icons are requested on every card/refresh)."""
    cache_key = (svg_markup, size, dpr)
    hit = _SVG_PIXMAP_CACHE.get(cache_key)
    if hit is not None:
        _SVG_PIXMAP_CACHE.move_to_end(cache_key)
        return hit
    pm = _render_svg_pixmap_uncached(svg_markup, size, dpr=dpr)
    _SVG_PIXMAP_CACHE[cache_key] = pm
    while len(_SVG_PIXMAP_CACHE) > 128:
        _SVG_PIXMAP_CACHE.popitem(last=False)
    return pm


def _render_svg_pixmap_uncached(svg_markup: str, size: int, *, dpr: float = 2.0) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        return pm
    renderer = QSvgRenderer(QByteArray(svg_markup.encode('utf-8')))
    if not renderer.isValid():
        return pm
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    renderer.render(p, QRectF(0.0, 0.0, float(size), float(size)))
    p.end()
    return pm


def render_svg_icon(svg_markup: str, size: int, *, dpr: float = 2.0) -> QIcon:
    return QIcon(render_svg_pixmap(svg_markup, size, dpr=dpr))


def _svg_wrap(body: str, viewbox: str = '0 0 24 24') -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}" fill="none">{body}</svg>'


def svg_gamepad(color: str = style.ACCENT) -> str:
    return _svg_wrap(
        f'<rect x="2.5" y="6.5" width="19" height="11" rx="5.5" stroke="{color}" stroke-width="1.6"/>'
        f'<path d="M8.5 9.5v5M6 12h5" stroke="{color}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<circle cx="15.7" cy="10.7" r="1.1" fill="{color}"/>'
        f'<circle cx="17.8" cy="13.1" r="1.1" fill="{color}"/>'
    )


def svg_settings(color: str = style.MUTED) -> str:
    return _svg_wrap(
        f'<circle cx="12" cy="12" r="3.2" stroke="{color}" stroke-width="1.6"/>'
        f'<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
        f'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
        f'a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06'
        f'a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09'
        f'a1.65 1.65 0 0 0 1.51-1.08 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06'
        f'a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09'
        f'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06'
        f'a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09'
        f'a1.65 1.65 0 0 0-1.51 1Z" stroke="{color}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def svg_win_minimize(color: str = '#c7c7cc') -> str:
    return _svg_wrap(f'<path d="M5 12h14" stroke="{color}" stroke-width="1.7" stroke-linecap="round"/>')


def svg_win_maximize(color: str = '#c7c7cc') -> str:
    return _svg_wrap(f'<rect x="5.5" y="5.5" width="13" height="13" rx="2" stroke="{color}" stroke-width="1.6"/>')


def svg_win_restore(color: str = '#c7c7cc') -> str:
    return _svg_wrap(
        f'<rect x="5" y="8" width="10.5" height="10.5" rx="1.8" stroke="{color}" stroke-width="1.5"/>'
        f'<path d="M8.5 8V6.8A1.8 1.8 0 0 1 10.3 5h6.9A1.8 1.8 0 0 1 19 6.8v6.9a1.8 1.8 0 0 1-1.8 1.8H15.5" '
        f'stroke="{color}" stroke-width="1.5" stroke-linecap="round"/>'
    )


def svg_win_close(color: str = '#c7c7cc') -> str:
    return _svg_wrap(
        f'<path d="M6 6l12 12M18 6L6 18" stroke="{color}" stroke-width="1.7" stroke-linecap="round"/>'
    )


def svg_chevron_left(color: str = '#e5e5ea') -> str:
    return _svg_wrap(
        f'<path d="M14.5 6.5L9 12l5.5 5.5" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def svg_chevron_right(color: str = '#e5e5ea') -> str:
    return _svg_wrap(
        f'<path d="M9.5 6.5L15 12l-5.5 5.5" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def svg_chevron_down(color: str = style.MUTED) -> str:
    return _svg_wrap(
        f'<path d="M6.5 9.5L12 15l5.5-5.5" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def svg_search(color: str = style.MUTED) -> str:
    return _svg_wrap(
        f'<circle cx="10.5" cy="10.5" r="6.5" stroke="{color}" stroke-width="1.8"/>'
        f'<path d="M15.5 15.5L21 21" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
    )


def svg_list(color: str = style.MUTED) -> str:
    return _svg_wrap(
        f'<path d="M8.5 6h12M8.5 12h12M8.5 18h12" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        f'<circle cx="4" cy="6" r="1.3" fill="{color}"/><circle cx="4" cy="12" r="1.3" fill="{color}"/>'
        f'<circle cx="4" cy="18" r="1.3" fill="{color}"/>'
    )


def svg_activity(color: str = style.MUTED) -> str:
    return _svg_wrap(
        f'<path d="M3 12h4l2.5-6 4 12L16 12h5" stroke="{color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def _stroke(color: str, body: str) -> str:
    return _svg_wrap(
        body.replace('{c}', color)
    )


def svg_hammer(color: str = style.ACCENT_INK) -> str:
    return _stroke(color, '<path d="M14.5 4.5l5 5M12 3l9 9-3.5 3.5-9-9zM11 9.5L4 16.5a2.1 2.1 0 1 0 3 3l7-7" '
                          'stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>')


def svg_refresh(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 3v5h-5" stroke="{c}" stroke-width="1.7" '
                          'stroke-linecap="round" stroke-linejoin="round"/>')


def svg_sliders(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M5 7h9M18 7h1M5 12h3M12 12h7M5 17h11M20 17h-1" stroke="{c}" '
                          'stroke-width="1.7" stroke-linecap="round"/>'
                          '<circle cx="16" cy="7" r="2" stroke="{c}" stroke-width="1.7"/>'
                          '<circle cx="10" cy="12" r="2" stroke="{c}" stroke-width="1.7"/>'
                          '<circle cx="18" cy="17" r="2" stroke="{c}" stroke-width="1.7"/>')


def svg_save(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M5 4h11l3 3v13H5zM8 4v5h8V4M8 20v-7h8v7" stroke="{c}" stroke-width="1.6" '
                          'stroke-linejoin="round"/>')


def svg_wand(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M5 19L16 8M15 3l.7 1.8L17.5 5.5l-1.8.7L15 8l-.7-1.8L12.5 5.5l1.8-.7z'
                          'M20 10l.5 1.3L21.8 11.8l-1.3.5L20 13.6l-.5-1.3-1.3-.5 1.3-.5z" stroke="{c}" '
                          'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>')


def svg_image(color: str = style.MUTED) -> str:
    return _stroke(color, '<rect x="3.5" y="5" width="17" height="14" rx="2" stroke="{c}" stroke-width="1.6"/>'
                          '<circle cx="9" cy="10" r="1.6" fill="{c}"/>'
                          '<path d="M4 17l5-4 3.5 3L17 12l3.5 3" stroke="{c}" stroke-width="1.6" '
                          'stroke-linecap="round" stroke-linejoin="round"/>')


def svg_pencil(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19zM14.5 6.5l3 3" stroke="{c}" '
                          'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')


def svg_trash(color: str = style.DANGER) -> str:
    return _stroke(color, '<path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v6M14 11v6" stroke="{c}" '
                          'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')


def svg_eject(color: str = style.DANGER) -> str:
    return _stroke(color, '<path d="M12 4l7 8H5zM5 19h14" stroke="{c}" stroke-width="1.6" '
                          'stroke-linecap="round" stroke-linejoin="round"/>')


def svg_monitor(color: str = style.MUTED) -> str:
    return _stroke(color, '<rect x="3" y="4.5" width="18" height="12" rx="2" stroke="{c}" stroke-width="1.6"/>'
                          '<path d="M9 20.5h6M12 16.5v4" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>')


def svg_phone(color: str = style.MUTED) -> str:
    return _stroke(color, '<rect x="7" y="2.5" width="10" height="19" rx="2.5" stroke="{c}" stroke-width="1.6"/>'
                          '<path d="M10.5 18.8h3" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>')


def svg_folder(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" '
                          'stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>')


def svg_cube(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9" stroke="{c}" '
                          'stroke-width="1.6" stroke-linejoin="round"/>')


def svg_layers(color: str = style.MUTED) -> str:
    return _stroke(color, '<path d="M12 3l9 5-9 5-9-5zM3.5 13L12 17.5 20.5 13M3.5 17L12 21.5 20.5 17" '
                          'stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>')


def svg_info(color: str = style.MUTED) -> str:
    return _stroke(color, '<circle cx="12" cy="12" r="9" stroke="{c}" stroke-width="1.6"/>'
                          '<path d="M12 11v5" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/>'
                          '<circle cx="12" cy="8" r="1.2" fill="{c}"/>')


# ---------------------------------------------------------------- utility primitives


class CenteredColumnWidget(QWidget):
    """Host page widget that centers its layout within a readable max width (920px).

    Uses a pure Qt `QHBoxLayout` with balanced side stretches and a `maxWidth`-capped
    column container rather than mutating `contentsMargins` inside `resizeEvent`.
    Mutating layout margins during `resizeEvent` inside `QScrollArea(widgetResizable=True)`
    inflates `minimumSizeHint()` by `2 * side`, triggering a positive-feedback resize loop
    that overflows the 1 MB Win32 main-thread stack (`0xC00000FD`).
    """

    def __init__(
        self,
        *,
        max_width: int = 920,
        min_h_margin: int = 28,
        top_margin: int = 28,
        bottom_margin: int = 36,
        spacing: int = 20,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.max_width = max_width
        self._min_h_margin = min_h_margin
        self._top_margin = top_margin
        self._bottom_margin = bottom_margin
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(min_h_margin, top_margin, min_h_margin, bottom_margin)
        outer.setSpacing(0)

        self.column_host = QWidget(self)
        self.column_host.setMaximumWidth(max_width)
        self.column_host.setMinimumWidth(0)
        self.column_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        self.body_col = QVBoxLayout(self.column_host)
        self.body_col.setContentsMargins(0, 0, 0, 0)
        self.body_col.setSpacing(spacing)

        outer.addStretch(1)
        outer.addWidget(self.column_host, 1000)
        outer.addStretch(1)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())


class LauncherCheckBox(QCheckBox):
    """Dark Glass QCheckBox that paints a crisp ink checkmark or partial dash inside the cream indicator."""

    def nextCheckState(self) -> None:
        if self.isTristate():
            self.setCheckState(
                Qt.CheckState.Unchecked
                if self.checkState() == Qt.CheckState.Checked
                else Qt.CheckState.Checked
            )
        else:
            super().nextCheckState()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        state = self.checkState()
        if state == Qt.CheckState.Unchecked:
            return
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self)
        if not ind.isValid():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink = QColor(style.ACCENT_INK if self.isEnabled() else style.FAINT)
        pen = QPen(ink, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        cx = float(ind.center().x())
        cy = float(ind.center().y())
        if state == Qt.CheckState.PartiallyChecked:
            p.drawLine(QPointF(cx - 3.6, cy), QPointF(cx + 3.6, cy))
        else:
            p.drawLine(QPointF(cx - 3.6, cy + 0.2), QPointF(cx - 1.0, cy + 3.0))
            p.drawLine(QPointF(cx - 1.0, cy + 3.0), QPointF(cx + 4.0, cy - 2.8))
        p.end()


class LauncherComboBox(QComboBox):
    """Dark Glass QComboBox with crisp anti-aliased chevron indicator."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._show_focus_ring = False
        self.setObjectName('launcherDropdown')
        self.setFocusPolicy(Qt.StrongFocus)

    def focusInEvent(self, event) -> None:
        self._show_focus_ring = event.reason() in _KEYBOARD_FOCUS_REASONS
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._show_focus_ring = False
        self.update()
        super().focusOutEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._show_focus_ring = False
        self.update()
        super().mousePressEvent(event)

    def showPopup(self) -> None:
        super().showPopup()
        popup = self.view().parentWidget()
        if popup is not None and popup is not self:
            apply_float_shadow(popup)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx = float(self.width()) - 15.0
        cy = float(self.height()) / 2.0
        color = QColor(style.ACCENT if (self.hasFocus() and self._show_focus_ring) else style.MUTED)
        if not self.isEnabled():
            color = QColor(style.FAINT)
        pen = QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.5))
        p.drawLine(QPointF(cx, cy + 2.5), QPointF(cx + 4.0, cy - 2.0))
        p.end()


class BuildLogHighlighter(QSyntaxHighlighter):
    """Lightweight QSyntaxHighlighter coloring ERROR, WARN, and completion lines in build logs."""

    _ERR_RE = re.compile(
        r'\b(?:ERROR|FATAL|CRITICAL|FAILED|Traceback|Exception|RuntimeError|OSError|ValueError|AssertionError)\b',
        re.IGNORECASE,
    )
    _WARN_RE = re.compile(r'\b(?:WARN|WARNING)\b', re.IGNORECASE)

    def __init__(self, document) -> None:
        super().__init__(document)
        self._err_fmt = QTextCharFormat()
        self._err_fmt.setForeground(QColor(style.DANGER))
        self._err_fmt.setFontWeight(QFont.Weight.DemiBold)

        self._warn_fmt = QTextCharFormat()
        self._warn_fmt.setForeground(QColor(style.AMBER))

        self._ok_fmt = QTextCharFormat()
        self._ok_fmt.setForeground(QColor(style.GREEN))

    def highlightBlock(self, text: str) -> None:
        if not text:
            return
        if self._ERR_RE.search(text):
            self.setFormat(0, len(text), self._err_fmt)
        elif self._WARN_RE.search(text):
            self.setFormat(0, len(text), self._warn_fmt)
        elif '✓' in text:
            self.setFormat(0, len(text), self._ok_fmt)


class StatusDot(QWidget):
    """A 7px status indicator circle (LauncherTone)."""

    def __init__(self, color: str = style.NEUTRAL_DOT, size: int = 8, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = color
        self._size = size
        self.setFixedSize(size + 4, size + 4)

    def set_color(self, color: str) -> None:
        if self._color != color:
            self._color = color
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._color))
        off = 2.0
        p.drawEllipse(QRectF(off, off, self._size, self._size))


class ElidedLabel(QLabel):
    """Single-line QLabel that shrinks cleanly and elides in the middle so trailing ETA stays visible."""

    def __init__(
        self,
        text: str = '',
        elide_mode: Qt.TextElideMode = Qt.ElideMiddle,
        alignment: Qt.AlignmentFlag = Qt.AlignLeft | Qt.AlignVCenter,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._elide_mode = elide_mode
        self.setAlignment(alignment)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def displayed_text(self, width: int | None = None) -> str:
        raw = self.text()
        if not raw:
            return ''
        avail = max(0, self.contentsRect().width() if width is None else width)
        return self.fontMetrics().elidedText(raw, self._elide_mode, avail)

    def paintEvent(self, event) -> None:
        QFrame.paintEvent(self, event)
        raw = self.text()
        if not raw:
            return
        rect = self.contentsRect()
        if rect.width() <= 0:
            return
        elided = self.displayed_text(rect.width())
        p = QPainter(self)
        p.setFont(self.font())
        self.style().drawItemText(
            p,
            rect,
            int(self.alignment()),
            self.palette(),
            self.isEnabled(),
            elided,
            self.foregroundRole(),
        )
        p.end()


class LauncherSwitch(QWidget):
    """Pill toggle switch matching SwiftUI's LauncherSwitchStyle (40x24 track + 2px focus ring)."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = bool(checked)
        self._show_focus_ring = False
        self.setFixedSize(42, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def focusInEvent(self, event) -> None:
        self._show_focus_ring = event.reason() in _KEYBOARD_FOCUS_REASONS
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._show_focus_ring = False
        self.update()
        super().focusOutEvent(event)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool) -> None:
        val = bool(val)
        if self._checked != val:
            self._checked = val
            self.update()

    def _flip(self) -> None:
        if not self.isEnabled():
            return
        self._checked = not self._checked
        self.update()
        self.toggled.emit(self._checked)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._show_focus_ring = False
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._flip()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            if self.hasFocus():
                self._show_focus_ring = True
            self._flip()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        track_rect = QRectF(3.0, 3.0, self.width() - 6.0, self.height() - 6.0)
        radius = track_rect.height() / 2.0

        if not self.isEnabled():
            track = QColor(255, 255, 255, 20)
            knob = QColor(255, 255, 255, 90)
        elif self._checked:
            track = QColor(style.ACCENT)
            knob = QColor(style.ACCENT_INK)
        else:
            track = QColor(255, 255, 255, 36)
            knob = QColor(255, 255, 255, 230)

        p.setPen(QPen(QColor(255, 255, 255, 25 if not self._checked else 0), 1.0))
        p.setBrush(track)
        p.drawRoundedRect(track_rect, radius, radius)

        knob_d = 16.0
        knob_y = track_rect.y() + (track_rect.height() - knob_d) / 2.0
        knob_x = (track_rect.right() - knob_d - 3.0) if self._checked else (track_rect.left() + 3.0)
        p.setPen(Qt.NoPen)
        p.setBrush(knob)
        p.drawEllipse(QRectF(knob_x, knob_y, knob_d, knob_d))

        if self.hasFocus() and self._show_focus_ring:
            focus_rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            p.setPen(QPen(QColor(style.ACCENT), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(focus_rect, focus_rect.height() / 2.0, focus_rect.height() / 2.0)


class LauncherSegmented(QWidget):
    """Capsule segmented control matching SwiftUI's LauncherSegmented (cream active pill + keyboard focus)."""

    changed = Signal(str)
    _VISUAL_H = 34  # control.height; pill is height-6 inside padding 3 (LauncherSegmented)
    _RING = 0.0
    _PAD = 3.0
    _GAP = 2.0

    def __init__(
        self,
        items: list[tuple[str, str]] | None = None,
        selected: str = '',
        parent: QWidget | None = None,
        *,
        hit_vpad: int = 0,
    ) -> None:
        super().__init__(parent)
        self._items: list[tuple[str, str]] = list(items or [])
        self._selected = selected
        self._hover_key = ''
        self._show_focus_ring = False
        self._hit_vpad = max(0, int(hit_vpad))
        self.setFixedHeight(self._VISUAL_H + self._hit_vpad * 2)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.updateGeometry()

    def focusInEvent(self, event) -> None:
        self._show_focus_ring = event.reason() in _KEYBOARD_FOCUS_REASONS
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._show_focus_ring = False
        self.update()
        super().focusOutEvent(event)

    def set_items(self, items: list[tuple[str, str]], selected: str | None = None) -> None:
        self._items = list(items)
        if selected is not None:
            self._selected = selected
        elif self._items and self._selected and all(k != self._selected for k, _ in self._items):
            self._selected = self._items[0][0]
        if self._hover_key and all(k != self._hover_key for k, _ in self._items):
            self._hover_key = ''
        self.updateGeometry()
        self.update()

    def selected(self) -> str:
        return self._selected

    def set_selected(self, key: str) -> None:
        if self._selected != key:
            self._selected = key
            self.update()

    def _measure_segments(self) -> tuple[list[float], float]:
        f = QFont(self.font())
        if f.pointSize() <= 0 and f.pixelSize() <= 0:
            f.setPointSizeF(9.5)
        f.setBold(True)
        fm = QFontMetrics(f)
        widths: list[float] = []
        for _, label in self._items:
            widths.append(max(68.0, float(fm.horizontalAdvance(label) + 32)))
        if not widths:
            return [], 120.0
        inset = self._RING + self._PAD
        total = inset * 2.0 + sum(widths) + self._GAP * max(0, len(widths) - 1)
        return widths, max(120.0, total)

    def sizeHint(self) -> QSize:
        _, total = self._measure_segments()
        default_h = self._VISUAL_H + self._hit_vpad * 2
        return QSize(int(total + 0.5), self.height() or default_h)

    def minimumSizeHint(self) -> QSize:
        default_h = self._VISUAL_H + self._hit_vpad * 2
        if not self._items:
            return QSize(96, self.height() or default_h)
        inset = self._RING + self._PAD
        min_w = inset * 2.0 + len(self._items) * 58.0 + self._GAP * max(0, len(self._items) - 1)
        return QSize(int(min_w + 0.5), self.height() or default_h)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event is None:
            return
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ApplicationFontChange,
        ):
            self.updateGeometry()
        elif event.type() == QEvent.Type.EnabledChange and not self.isEnabled() and self._hover_key:
            self._hover_key = ''
            self.update()

    def _segment_rects(self) -> list[tuple[str, str, QRectF]]:
        widths, total = self._measure_segments()
        if not widths:
            return []
        avail_w = float(self.width()) if self.width() > 0 else total
        inset = self._RING + self._PAD
        vp = float(self._hit_vpad)
        visual_h = max(float(self._VISUAL_H), float(self.height()) - vp * 2.0) if self.height() > 0 else float(self._VISUAL_H)
        h = max(12.0, visual_h - inset * 2.0)
        gaps = self._GAP * max(0, len(widths) - 1)
        inner_avail = max(float(len(widths)) * 32.0, avail_w - inset * 2.0 - gaps)
        sum_w = sum(widths)

        if avail_w >= total:
            seg_widths = [inner_avail / len(widths)] * len(widths)
        else:
            scale = inner_avail / max(1.0, sum_w)
            seg_widths = [max(32.0, w * scale) for w in widths]

        x = inset
        y = vp + inset
        out: list[tuple[str, str, QRectF]] = []
        for (key, label), seg_w in zip(self._items, seg_widths):
            out.append((key, label, QRectF(x, y, seg_w, h)))
            x += seg_w + self._GAP
        return out

    def _key_at_x(self, px: float) -> str | None:
        rects = self._segment_rects()
        if not rects:
            return None
        for key, _label, r in rects:
            if r.left() - self._GAP / 2.0 <= px <= r.right() + self._GAP / 2.0:
                return key
        return rects[0][0] if px < rects[0][2].left() else rects[-1][0]

    def _activate_at_x(self, px: float) -> None:
        if not self.isEnabled() or not self._items:
            return
        chosen_key = self._key_at_x(px)
        if chosen_key and chosen_key != self._selected:
            self._selected = chosen_key
            self.update()
            self.changed.emit(chosen_key)

    def _select_index(self, idx: int) -> None:
        if not self._items or not self.isEnabled():
            return
        idx = idx % len(self._items)
        chosen_key = self._items[idx][0]
        if chosen_key != self._selected:
            self._selected = chosen_key
            self.update()
            self.changed.emit(chosen_key)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._items or not self.isEnabled():
            super().keyPressEvent(event)
            return
        cur_idx = next((i for i, (k, _) in enumerate(self._items) if k == self._selected), -1)
        key = event.key()
        if key == Qt.Key_Left:
            if self.hasFocus():
                self._show_focus_ring = True
            self._select_index((cur_idx - 1) if cur_idx >= 0 else 0)
            event.accept()
            return
        if key == Qt.Key_Right:
            if self.hasFocus():
                self._show_focus_ring = True
            self._select_index((cur_idx + 1) if cur_idx >= 0 else 0)
            event.accept()
            return
        if key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            if self.hasFocus():
                self._show_focus_ring = True
            if cur_idx < 0:
                self._select_index(0)
            else:
                self._select_index(cur_idx + 1)
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Commit selection immediately on left press so frameless title-bar dragging
        # (TopBarFrame.startSystemMove) or pointer jitter before release cannot drop a tab click.
        had_ring = self._show_focus_ring
        self._show_focus_ring = False
        if event.button() == Qt.LeftButton:
            self._activate_at_x(float(event.position().x()))
            if had_ring:
                self.update()
            event.accept()
            return
        if had_ring:
            self.update()
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # Keep rapid clicks from toggling maximize in TopBarFrame while still honoring the second click.
        had_ring = self._show_focus_ring
        self._show_focus_ring = False
        if event.button() == Qt.LeftButton:
            self._activate_at_x(float(event.position().x()))
        if had_ring:
            self.update()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hovered = (self._key_at_x(float(event.position().x())) or '') if self.isEnabled() else ''
        if hovered != self._hover_key:
            self._hover_key = hovered
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # Selection already committed on press, accept release so it never leaks to the parent bar.
        event.accept()

    def leaveEvent(self, event) -> None:
        if self._hover_key:
            self._hover_key = ''
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        vp = float(self._hit_vpad)
        visual_h = max(float(self._VISUAL_H), float(self.height()) - vp * 2.0)
        outer = QRectF(
            self._RING + 0.5,
            vp + self._RING + 0.5,
            max(1.0, self.width() - (self._RING + 0.5) * 2.0),
            max(1.0, visual_h - (self._RING + 0.5) * 2.0),
        )
        # segmentTrack #242427 + segmentTrackBorder white 8%
        p.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        p.setBrush(QColor(style.SEGMENT_TRACK))
        p.drawRoundedRect(outer, outer.height() / 2.0, outer.height() / 2.0)

        for key, label, r in self._segment_rects():
            active = key == self._selected
            hovered = (not active) and key == self._hover_key and self.isEnabled()
            f = QFont(self.font())
            f.setBold(active)
            p.setFont(f)
            if active:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(style.ACCENT))
                p.drawRoundedRect(r, r.height() / 2.0, r.height() / 2.0)
                p.setPen(QColor(style.ACCENT_INK))
            elif hovered:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 15))
                p.drawRoundedRect(r, r.height() / 2.0, r.height() / 2.0)
                p.setPen(QColor(style.TEXT))
            else:
                p.setPen(QColor(style.SEGMENT_TEXT if self.isEnabled() else style.FAINT))
            fm = QFontMetrics(f)
            elided = fm.elidedText(label, Qt.ElideRight, max(12, int(r.width()) - 10))
            p.drawText(r, Qt.AlignCenter, elided)

        if self.hasFocus() and self._show_focus_ring:
            focus_rect = QRectF(1.0, vp + 1.0, self.width() - 2.0, visual_h - 2.0)
            p.setPen(QPen(QColor(style.ACCENT), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(focus_rect, focus_rect.height() / 2.0, focus_rect.height() / 2.0)


class CardPageHeading(QWidget):
    """Large page heading + optional subtitle note (CardPageHeading in LauncherCard.swift)."""

    def __init__(self, title: str = '', note: str = '', parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(6)
        self.title_label = QLabel(title)
        self.title_label.setObjectName('pageTitle')
        self.note_label = QLabel(note)
        self.note_label.setObjectName('pageNote')
        self.note_label.setWordWrap(True)
        lay.addWidget(self.title_label)
        lay.addWidget(self.note_label)
        self.note_label.setVisible(bool(note))

    def set_text(self, title: str, note: str = '') -> None:
        self.title_label.setText(title)
        self.note_label.setText(note)
        self.note_label.setVisible(bool(note))


class CardGroup(QWidget):
    """Rounded dark card with optional section header and footer (CardGroup in LauncherCard.swift)."""

    def __init__(self, title: str = '', footer: str = '', parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        self.header_row = QHBoxLayout()
        self.header_row.setContentsMargins(4, 0, 4, 0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName('sectionTitle')
        self.header_row.addWidget(self.title_label)
        self.header_row.addStretch(1)
        outer.addLayout(self.header_row)
        self.title_label.setVisible(bool(title))

        self.card = QFrame()
        self.card.setObjectName('card')
        self.body_layout = QVBoxLayout(self.card)
        self.body_layout.setContentsMargins(0, 2, 0, 2)
        self.body_layout.setSpacing(0)
        outer.addWidget(self.card)

        self.footer_label = QLabel(footer)
        self.footer_label.setObjectName('sectionFoot')
        self.footer_label.setWordWrap(True)
        self.footer_label.setContentsMargins(4, 0, 4, 0)
        outer.addWidget(self.footer_label)
        self.footer_label.setVisible(bool(footer))

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)
        self.title_label.setVisible(bool(title))

    def set_footer(self, footer: str) -> None:
        self.footer_label.setText(footer)
        self.footer_label.setVisible(bool(footer))

    def add_row(self, widget: QWidget) -> None:
        self.body_layout.addWidget(widget)

    def add_divider(self) -> QFrame:
        div_wrap = QWidget()
        h = QHBoxLayout(div_wrap)
        h.setContentsMargins(18, 0, 18, 0)
        d = QFrame()
        d.setObjectName('divider')
        h.addWidget(d)
        self.body_layout.addWidget(div_wrap)
        return d


def make_divider() -> QFrame:
    d = QFrame()
    d.setObjectName('divider')
    return d


def _fallback_gradient_colors(title_id: str = '') -> tuple[QColor, QColor]:
    """No-artwork fallback: surface fading to the page background (LibraryGameCard
    paints LauncherPalette.surface under a muted symbol, never initials)."""
    return QColor(style.SURFACE), QColor(style.BG)


class HeroBannerWidget(QWidget):
    """Full-bleed Hero showcase for the selected game (one solid cream primary CTA)."""

    primaryClicked = Signal()
    manageClicked = Signal(QWidget)
    refreshClicked = Signal()
    batchRefreshClicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)  # paint fills every pixel
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pixmap: QPixmap | None = None
        self._image_path: str = ''
        self._title_id: str = ''
        self._title_text: str = ''
        self._status_text: str = ''
        self._status_color: str = style.NEUTRAL_DOT
        self._is_switch2: bool = False
        self._switch2_text: str = 'Switch 2'

        lay = QVBoxLayout(self)
        lay.setContentsMargins(34, 28, 34, 24)
        lay.setSpacing(10)
        lay.addStretch(1)

        # One status chip only (Mac hero): Switch 2 / unverified / update
        # badges are kept as data holders for callers but never shown as
        # extra chips crowding the hero.
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        # Mac hero status chip: dark pill, coloured dot, amber/neutral outline
        self.status_chip = QFrame()
        self.status_chip.setObjectName('heroStatusChip')
        chip_lay = QHBoxLayout(self.status_chip)
        chip_lay.setContentsMargins(9, 3, 11, 3)
        chip_lay.setSpacing(6)
        self.dot = StatusDot(style.AMBER, size=7)
        self.status_lbl = QLabel('')
        self.status_lbl.setStyleSheet('font-size: 11px; font-weight: 600; color: #ffffff;')
        chip_lay.addWidget(self.dot)
        chip_lay.addWidget(self.status_lbl)
        self.unverified_chip = QLabel('')
        self.unverified_chip.setStyleSheet(
            'background: rgba(0,0,0,0.45); color: rgba(255,255,255,0.85);'
            'border: 1px solid rgba(255,255,255,0.35); border-radius: 11px;'
            'padding: 3px 10px; font-size: 11px; font-weight: 600;'
        )
        self.unverified_chip.hide()
        self.sw2_badge = QLabel('Switch 2')
        self.sw2_badge.setStyleSheet(
            f'background: rgba(255, 240, 214, 0.16); color: {style.ACCENT}; '
            f'border: 1px solid rgba(255, 240, 214, 0.42); border-radius: {style.RADIUS_CHIP}px; '
            f'padding: 2px 9px; font-size: 8.5pt; font-weight: 700;'
        )
        self.sw2_badge.hide()

        self.update_badge = QLabel('')
        self.update_badge.setObjectName('mono')
        self.update_badge.hide()

        # Refresh action uses translucent secondary glass pill so primary_btn stays the sole solid cream CTA
        self.refresh_btn = QPushButton('')
        self.refresh_btn.setObjectName('heroSecondary')
        self.refresh_btn.setFixedHeight(48)
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refreshClicked.emit)
        self.refresh_btn.hide()

        self.batch_refresh_btn = QPushButton('')
        self.batch_refresh_btn.setObjectName('heroSecondary')
        self.batch_refresh_btn.setCursor(Qt.PointingHandCursor)
        self.batch_refresh_btn.clicked.connect(self.batchRefreshClicked.emit)
        self.batch_refresh_btn.hide()

        status_row.addWidget(self.status_chip)
        status_row.addStretch(1)
        lay.addLayout(status_row)

        # Giant game title
        self.title_lbl = QLabel('')
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setStyleSheet('font-size: 38pt; font-weight: 800; color: #ffffff; letter-spacing: -1px;')
        lay.addWidget(self.title_lbl)

        # Subtitle (Title ID / output path) is kept for callers/tests but never shown:
        # the Mac hero has no mono subtitle under the title.
        self.sub_lbl = QLabel('')
        self.sub_lbl.setObjectName('mono')
        self.sub_lbl.hide()

        self.refresh_note_lbl = QLabel('')
        self.refresh_note_lbl.setObjectName('muted')
        self.refresh_note_lbl.setWordWrap(True)
        self.refresh_note_lbl.hide()
        lay.addWidget(self.refresh_note_lbl)

        lay.addSpacing(6)

        # Action bar: sole primary cream CTA + translucent secondary actions
        act_row = QHBoxLayout()
        act_row.setSpacing(12)
        self.primary_btn = QPushButton('')
        self.primary_btn.setObjectName('heroPlay')
        self.primary_btn.setMinimumWidth(184)
        self.primary_btn.setFixedHeight(48)
        self.primary_btn.setCursor(Qt.PointingHandCursor)
        self.primary_btn.clicked.connect(self.primaryClicked.emit)

        # Manage carries its visible label as a glass pill right beside the
        # cream primary (Compilar/Jugar), same height, never an icon-only ⋯.
        self.manage_btn = QPushButton('')
        self.manage_btn.setObjectName('heroSecondary')
        self.manage_btn.setMinimumWidth(132)
        self.manage_btn.setFixedHeight(48)
        self.manage_btn.setCursor(Qt.PointingHandCursor)
        self.manage_btn.clicked.connect(lambda: self.manageClicked.emit(self.manage_btn))

        act_row.addWidget(self.primary_btn)
        act_row.addWidget(self.manage_btn)
        act_row.addWidget(self.refresh_btn)
        act_row.addStretch(1)
        lay.addLayout(act_row)

    def set_data(
        self,
        title_id: str,
        title: str,
        subtitle: str,
        status_text: str,
        status_color: str,
        primary_label: str,
        primary_enabled: bool,
        manage_label: str,
        image_path: str | None,
        is_switch2: bool = False,
        switch2_label: str = 'Switch 2',
        *,
        update_badge_text: str = '',
        refresh_label: str = '',
        batch_refresh_label: str = '',
        refresh_note: str = '',
        refresh_enabled: bool = True,
        batch_refresh_enabled: bool = True,
        unverified_label: str = '',
        primary_icon: str = '',
    ) -> None:
        self._title_id = title_id
        self._title_text = title
        self.title_lbl.setText(title)
        self.sub_lbl.setText(subtitle)
        self.status_lbl.setText(status_text)
        self.dot.set_color(status_color)
        self.status_chip.setStyleSheet(
            'QFrame#heroStatusChip { background: rgba(0,0,0,0.55);'
            f' border: 1px solid {status_color}; border-radius: 11px; }}'
        )
        self.status_chip.setVisible(bool(status_text))
        self.unverified_chip.setText(unverified_label)
        self.unverified_chip.hide()  # no extra chips in the hero
        if primary_icon == 'hammer':
            self.primary_btn.setIcon(render_svg_icon(svg_hammer(style.ACCENT_INK), 16))
            self.primary_btn.setIconSize(QSize(16, 16))
        else:
            self.primary_btn.setIcon(QIcon())
        self.primary_btn.setText(primary_label)
        self.primary_btn.setEnabled(primary_enabled)
        self.manage_btn.setText(manage_label)
        self.manage_btn.setVisible(bool(manage_label))
        self.manage_btn.setToolTip(manage_label)
        self.manage_btn.setAccessibleName(manage_label)
        self.sw2_badge.setText(switch2_label)
        self.sw2_badge.hide()  # no extra chips in the hero

        self.update_badge.setText(update_badge_text)
        self.update_badge.hide()  # refresh action carries this, not a chip

        self.refresh_btn.setText(refresh_label)
        self.refresh_btn.setEnabled(refresh_enabled)
        self.refresh_btn.setVisible(bool(refresh_label))

        self.batch_refresh_btn.setText(batch_refresh_label)
        self.batch_refresh_btn.setEnabled(batch_refresh_enabled)
        self.batch_refresh_btn.setVisible(bool(batch_refresh_label))

        self.refresh_note_lbl.setText(refresh_note)
        self.refresh_note_lbl.setVisible(bool(refresh_note))

        new_img = image_path or ''
        if new_img != self._image_path:
            self._image_path = new_img
            self._pixmap = cached_scaled_pixmap(new_img, 1920) if new_img else None
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0, 0, w, h)
        fill_rect = QRectF(0, 0, w + 2.0, h + 2.0)
        p.fillRect(fill_rect, QColor(0, 0, 0))

        p.save()
        p.setClipRect(QRectF(0, 0, w, max(0.0, h - 1.0)))
        if self._pixmap and not self._pixmap.isNull():
            pw, ph = float(self._pixmap.width()), float(self._pixmap.height())
            scale = max(w / max(1.0, pw), h / max(1.0, ph))
            sw, sh = pw * scale, ph * scale
            sx = (w - sw) * 0.5
            sy = (h - sh) * 0.25
            p.drawPixmap(QRectF(sx, sy, sw, sh), self._pixmap, QRectF(0, 0, pw, ph))
        else:
            c1, c2 = _fallback_gradient_colors(self._title_id)
            bg = QLinearGradient(0, 0, w, h)
            bg.setColorAt(0.0, c1)
            bg.setColorAt(1.0, c2)
            p.fillRect(rect, bg)
        p.restore()

        # Vertical gradient (fades cleanly to zero luminance at bottom edge without a 1px seam)
        vg = QLinearGradient(0, 0, 0, h)
        vg.setColorAt(0.0, QColor(0, 0, 0, 46))
        vg.setColorAt(0.45, QColor(0, 0, 0, 115))
        vg.setColorAt(0.85, QColor(0, 0, 0, 232))
        vg.setColorAt(0.98, QColor(0, 0, 0, 255))
        vg.setColorAt(1.0, QColor(0, 0, 0, 255))
        p.fillRect(fill_rect, vg)

        # Left readability scrim
        hg = QLinearGradient(0, 0, min(w, 620.0), 0)
        hg.setColorAt(0.0, QColor(0, 0, 0, 165))
        hg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, min(w, 620.0), h), hg)


class GameCardWidget(QWidget):
    """Game card in the Collection strip (LibraryGameCard on Mac): artwork at aspect 1.8
    with radius 5, a status chip top-leading, and muted art/title until hover/selection
    when the game is not built (LibraryArtworkTone)."""

    clicked = Signal(str)
    doubleClicked = Signal(str)
    navigateRequested = Signal(str, int)

    CARD_W = 232
    _INSET = 6.0  # LibraryCardLayout.inset
    ART_W = CARD_W - 12
    ART_H = round(ART_W / 1.8)  # LibraryCardLayout.aspect
    TOTAL_H = ART_H + 36
    _ART_RADIUS = 5.0  # LibraryCardLayout.radius
    _CHIP_INSET = 8.0  # interaction.chipInset

    def __init__(
        self,
        title_id: str,
        title: str,
        image_path: str | None,
        selected: bool,
        dot_color: str,
        is_switch2: bool = False,
        switch2_label: str = 'Switch 2',
        parent: QWidget | None = None,
        *,
        status_text: str = '',
        status_kind: str = '',
        built: bool | None = None,
        building: bool = False,
        queued: bool = False,
        has_ios: bool = False,
        missing: bool = False,
    ) -> None:
        super().__init__(parent)
        self.title_id = title_id
        self.title = title
        self.selected = selected
        self.dot_color = dot_color
        self.is_switch2 = is_switch2
        self.switch2_label = switch2_label
        # Built-ness: explicit flag wins, else infer from the dot the caller already
        # passes (green = has a build, neutral = not built; see ui.py strip rebuild).
        self.built = (dot_color.lower() == style.GREEN.lower()) if built is None else bool(built)
        self.building = bool(building)
        self.queued = bool(queued)
        self.has_ios = bool(has_ios)
        self.missing = bool(missing)
        self.status_text, self._chip_color = self._resolve_chip(status_text, status_kind)
        self._hovered = False
        self._pressed = False
        self._show_focus_ring = False
        self._image_path = image_path or ''
        self._pixmap: QPixmap | None = (
            cached_artwork_pixmap(image_path, self.ART_W, self.ART_H) if image_path else None
        )
        self._fallback_icon = (
            None if self._pixmap is not None
            else render_svg_pixmap(svg_gamepad(style.MUTED), 30)
        )
        self.setFixedSize(self.CARD_W, self.TOTAL_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        if self.status_text:
            self.setAccessibleDescription(self.status_text)

    def update_state(self, *, title: str, image_path: str | None, selected: bool,
                     dot_color: str, is_switch2: bool, switch2_label: str,
                     built: bool, building: bool, queued: bool, has_ios: bool,
                     missing: bool) -> None:
        """Refresh a reused card in place (library strip pooling): no widget
        churn, no artwork re-decode unless the image actually changed."""
        changed = (
            self.title != title or self.selected != selected
            or self.dot_color != dot_color or self.is_switch2 != is_switch2
            or self.switch2_label != switch2_label or self.built != built
            or self.building != building or self.queued != queued
            or self.has_ios != has_ios or self.missing != missing
            or self._image_path != (image_path or '')
        )
        if not changed:
            return
        self.title = title
        self.selected = selected
        self.dot_color = dot_color
        self.is_switch2 = is_switch2
        self.switch2_label = switch2_label
        self.built = built
        self.building = building
        self.queued = queued
        self.has_ios = has_ios
        self.missing = missing
        self.status_text, self._chip_color = self._resolve_chip('', '')
        if self._image_path != (image_path or ''):
            self._image_path = image_path or ''
            self._pixmap = (
                cached_artwork_pixmap(image_path, self.ART_W, self.ART_H) if image_path else None
            )
            self._fallback_icon = (
                None if self._pixmap is not None
                else render_svg_pixmap(svg_gamepad(style.MUTED), 30)
            )
        self.setAccessibleName(title)
        self.setAccessibleDescription(self.status_text)
        self.update()

    def _resolve_chip(self, status_text: str, status_kind: str) -> tuple[str, str]:
        """Chip text + colour, mirroring LibraryArtworkState.chipKey/color: attention
        states are amber, building/queued and iOS-only are neutral text colour."""
        kind = (status_kind or '').strip().lower()
        if not kind:
            if self.building:
                kind = 'building'
            elif self.queued:
                kind = 'queued'
            elif self.missing:
                kind = 'missing'
            elif not self.built and not self.has_ios:
                kind = 'notbuilt'
            elif self.has_ios and not self.built:
                kind = 'ios'
            elif self.has_ios and self.built:
                kind = 'both'
        labels = {
            'notbuilt': 'Not Built',
            'building': 'Building',
            'queued': 'Queued',
            'missing': 'Missing Data',
            'ios': 'iOS Only',
            'both': 'Mac/iOS',
        }
        text = status_text or labels.get(kind, '')
        if not text:
            return '', style.TEXT
        neutral = kind in ('building', 'queued', 'ios', 'both')
        return text, (style.TEXT if neutral else style.AMBER)

    @property
    def _muted(self) -> bool:
        """Art/title dimmed while the game needs attention (not built / missing),
        restored on hover or selection (LibraryArtworkTone, monochrome state)."""
        needs_attention = (not self.built and not self.has_ios) or self.missing
        return needs_attention and not (self._hovered or self.selected)

    def focusInEvent(self, event) -> None:
        self._show_focus_ring = event.reason() in _KEYBOARD_FOCUS_REASONS
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._show_focus_ring = False
        self.update()
        super().focusOutEvent(event)

    def enterEvent(self, _event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, _event) -> None:
        self._hovered = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self._show_focus_ring = False
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if event.button() == Qt.LeftButton and (was_pressed or self.rect().contains(event.position().toPoint())):
            self.clicked.emit(self.title_id)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.title_id)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key_Space:
            if self.hasFocus():
                self._show_focus_ring = True
            self.clicked.emit(self.title_id)
            event.accept()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if self.hasFocus():
                self._show_focus_ring = True
            self.doubleClicked.emit(self.title_id)
            event.accept()
            return
        if key == Qt.Key_Left:
            if self.hasFocus():
                self._show_focus_ring = True
            self.navigateRequested.emit(self.title_id, -1)
            event.accept()
            return
        if key == Qt.Key_Right:
            if self.hasFocus():
                self._show_focus_ring = True
            self.navigateRequested.emit(self.title_id, 1)
            event.accept()
            return
        super().keyPressEvent(event)

    def _draw_chip(self, p: QPainter, art_rect: QRectF) -> None:
        """ArtworkStatusChip: black capsule, 1px coloured stroke, 7px dot, 11px semibold."""
        if not self.status_text:
            return
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        text_w = fm.horizontalAdvance(self.status_text)
        chip_w = 8 + 7 + 6 + text_w + 8
        chip = QRectF(
            art_rect.left() + self._CHIP_INSET,
            art_rect.top() + self._CHIP_INSET,
            chip_w,
            11 + 8,
        )
        p.setBrush(QColor(0, 0, 0))
        p.setPen(QPen(QColor(self._chip_color), 1.0))
        p.drawRoundedRect(chip, chip.height() / 2.0, chip.height() / 2.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._chip_color))
        p.drawEllipse(QRectF(chip.left() + 8, chip.center().y() - 3.5, 7, 7))
        p.setPen(QColor(self._chip_color))
        p.drawText(
            QRectF(chip.left() + 21, chip.top(), text_w + 2, chip.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            self.status_text,
        )

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        art_rect = QRectF(self._INSET, self._INSET, float(self.ART_W), float(self.ART_H))
        path = QPainterPath()
        path.addRoundedRect(art_rect, self._ART_RADIUS, self._ART_RADIUS)

        # Surface under the art: muted art blends into it at 50% opacity.
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(style.SURFACE))
        p.drawRoundedRect(art_rect, self._ART_RADIUS, self._ART_RADIUS)

        p.save()
        p.setClipPath(path)
        if self._muted:
            p.setOpacity(0.50)  # LibraryArtworkTone.mutedArtworkOpacity
        if self._pixmap and not self._pixmap.isNull():
            pw, ph = float(self._pixmap.width()), float(self._pixmap.height())
            scale = max(art_rect.width() / max(1.0, pw), art_rect.height() / max(1.0, ph))
            sw, sh = pw * scale, ph * scale
            sx = art_rect.x() + (art_rect.width() - sw) * 0.5
            sy = art_rect.y() + (art_rect.height() - sh) * 0.5
            p.drawPixmap(QRectF(sx, sy, sw, sh), self._pixmap, QRectF(0, 0, pw, ph))
        else:
            c1, c2 = _fallback_gradient_colors(self.title_id)
            grad = QLinearGradient(art_rect.topLeft(), art_rect.bottomRight())
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            p.fillRect(art_rect, grad)
            if self._fallback_icon is not None:
                icon = self._fallback_icon
                dpr = icon.devicePixelRatio() or 1.0
                iw, ih = icon.width() / dpr, icon.height() / dpr
                p.drawPixmap(
                    QRectF(art_rect.center().x() - iw / 2.0, art_rect.center().y() - ih / 2.0, iw, ih),
                    icon,
                    QRectF(0, 0, icon.width(), icon.height()),
                )
        p.setOpacity(1.0)

        # Pointer interaction overlays (tokens.json: hoverOverlay 0.06, pressedOverlay 0.12)
        if self._pressed:
            p.fillRect(art_rect, QColor(255, 255, 255, 31))
        elif self._hovered:
            p.fillRect(art_rect, QColor(255, 255, 255, 15))

        # Status chip, top-leading (above the clip on Mac, same inset here)
        self._draw_chip(p, art_rect)

        # Top-trailing Switch 2 badge if applicable
        if self.is_switch2:
            f = QFont(self.font())
            f.setPixelSize(10)
            f.setBold(True)
            p.setFont(f)
            fm = QFontMetrics(f)
            bw = fm.horizontalAdvance(self.switch2_label) + 12
            brect = QRectF(art_rect.right() - self._CHIP_INSET - bw, art_rect.top() + self._CHIP_INSET, bw, 18)
            p.setBrush(QColor(0, 0, 0))
            p.setPen(QPen(QColor(style.ACCENT), 1.0))
            p.drawRoundedRect(brect, brect.height() / 2.0, brect.height() / 2.0)
            p.setPen(QColor(style.ACCENT))
            p.drawText(brect, Qt.AlignCenter, self.switch2_label)
        p.restore()

        # Selection ring / hairline around artwork (dsCardArt)
        if self.selected:
            p.setPen(QPen(QColor(style.ACCENT), 2.0))
        elif self._hovered:
            p.setPen(QPen(QColor(255, 255, 255, 95), 1.4))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(art_rect, self._ART_RADIUS, self._ART_RADIUS)

        # Keyboard focus ring with 3px gap outside artwork (tokens.json focusRing/focusRingGap)
        if self.hasFocus() and self._show_focus_ring:
            ring_rect = art_rect.adjusted(-3.0, -3.0, 3.0, 3.0)
            p.setPen(QPen(QColor(style.ACCENT), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(ring_rect, self._ART_RADIUS + 3.0, self._ART_RADIUS + 3.0)

        # Title below art; muted title at 52% until hover/selection
        f = QFont(self.font())
        f.setPointSizeF(10.5)
        f.setBold(True)
        p.setFont(f)
        title_color = QColor(style.TEXT)
        if self._muted:
            title_color.setAlphaF(0.52)  # LibraryArtworkTone.mutedTitleOpacity
        p.setPen(title_color)
        fm = QFontMetrics(f)
        elided = fm.elidedText(self.title, Qt.ElideRight, int(art_rect.width()))
        text_rect = QRectF(self._INSET, art_rect.bottom() + 8.0, art_rect.width(), 20.0)
        p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, elided)


class HorizontalStripViewport(QWidget):
    """Clipping viewport that hosts a horizontally scrollable card strip without expanding parent width."""

    overflowChanged = Signal(bool)

    def __init__(self, height: int = 176, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fixed_h = height
        self._scroll_x = 0
        self._last_overflow: bool | None = None
        self.setFixedHeight(height)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.strip = QWidget(self)
        self.strip.setFixedHeight(height)
        self.strip_layout = QHBoxLayout(self.strip)
        self.strip_layout.setContentsMargins(0, 4, 0, 4)
        self.strip_layout.setSpacing(14)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self._fixed_h)

    def sizeHint(self) -> QSize:
        return QSize(200, self._fixed_h)

    def _layout_strip(self) -> tuple[int, int]:
        if getattr(self, '_laying_out_strip', False):
            return self.strip_layout.sizeHint().width(), max(1, self.width())
        self._laying_out_strip = True
        try:
            for i in range(self.strip_layout.count()):
                w = self.strip_layout.itemAt(i).widget()
                if w is not None and not w.isVisibleTo(self.strip):
                    w.show()
            self.strip_layout.invalidate()
            self.strip_layout.activate()
            content_w = self.strip_layout.sizeHint().width()
            vw = max(1, self.width())
            self.strip.resize(max(vw, content_w), self._fixed_h)
            self.strip_layout.activate()
            overflow = content_w > vw + 1
            if overflow != self._last_overflow:
                self._last_overflow = overflow
                self.overflowChanged.emit(overflow)
            return content_w, vw
        finally:
            self._laying_out_strip = False

    def has_overflow(self) -> bool:
        return self.max_scroll() > 0

    def max_scroll(self) -> int:
        content_w, vw = self._layout_strip()
        return max(0, content_w - vw)

    def set_scroll_x(self, x: int) -> None:
        content_w, vw = self._layout_strip()
        self._scroll_x = max(0, min(max(0, content_w - vw), x))
        self.strip.move(-self._scroll_x, 0)

    def scroll_by(self, dx: int) -> None:
        self.set_scroll_x(self._scroll_x + dx)

    def sync_strip(self, ensure_visible: QWidget | None = None) -> None:
        content_w, vw = self._layout_strip()
        target_x = self._scroll_x
        if ensure_visible is not None and self.width() > 0:
            left = ensure_visible.x()
            right = left + ensure_visible.width()
            if left < target_x:
                target_x = left
            elif right > target_x + vw:
                target_x = right - vw
        self._scroll_x = max(0, min(max(0, content_w - vw), target_x))
        self.strip.move(-self._scroll_x, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.set_scroll_x(self._scroll_x)

    def wheelEvent(self, event: QWheelEvent) -> None:
        px = event.pixelDelta()
        ang = event.angleDelta()
        if not px.isNull() and (px.x() != 0 or px.y() != 0):
            dx = -px.x() if abs(px.x()) >= abs(px.y()) else -px.y()
        else:
            raw = ang.x() if abs(ang.x()) >= abs(ang.y()) else ang.y()
            dx = -int(raw * 0.8)
        if dx != 0 and self.max_scroll() > 0:
            self.scroll_by(dx)
            event.accept()
            return
        super().wheelEvent(event)


class DropOverlayWidget(QWidget):
    """Full-window drag-and-drop overlay matching GameFilesDropOverlay in SwiftUI."""

    def __init__(self, hint_text: str = '', parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hint_text = hint_text
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_hint(self, text: str) -> None:
        self.hint_text = text
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 185))
        box = QRectF(self.rect()).adjusted(36, 36, -36, -36)
        # Floating box shadow (dropdownShadow black 0.5, radius 18, y 6), painted
        # as fading offset copies since the overlay itself is full-window.
        p.setPen(Qt.NoPen)
        for i in range(6, 0, -1):
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(
                box.adjusted(-i * 3.0, -i * 3.0 + 6.0, i * 3.0, i * 3.0 + 6.0),
                float(style.RADIUS_SHEET) + i * 3.0,
                float(style.RADIUS_SHEET) + i * 3.0,
            )
        pen = QPen(QColor(style.ACCENT), 2.0, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(26, 26, 28, 215))
        p.drawRoundedRect(box, float(style.RADIUS_SHEET), float(style.RADIUS_SHEET))

        f = QFont(self.font())
        f.setPointSizeF(13.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(style.ACCENT))
        p.drawText(box, Qt.AlignCenter, self.hint_text)


# ---------------------------------------------------------------- build progress (Mac BuildProcessCard / BuildMetadataHero)

class SegmentedProgressBar(QWidget):
    """LauncherProgressBar: one 8px rounded track split into weighted stage segments.

    segments: list of (weight, fraction|None, state). fraction None on the running
    segment renders the calm indeterminate shimmer Mac shows while a stage counts
    nothing yet. value is the overall 0..1 fraction (None = indeterminate)."""

    def __init__(self, parent: QWidget | None = None, *, height: int = 8) -> None:
        super().__init__(parent)
        self._value: float | None = None
        self._complete = False
        self._segments: list[tuple[float, float | None, str]] = []
        self._phase = 0.0
        self.setFixedHeight(max(3, int(height)))  # 8 overall, 4 per-stage mini
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        from PySide6.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def set_progress(self, value: float | None, segments: list[tuple[float, float | None, str]], *, complete: bool = False) -> None:
        new_value = None if value is None else min(max(value, 0.0), 1.0)
        new_segments = list(segments)
        # Live progress emits far more often than a pixel changes: skip the
        # repaint when nothing visible moved (sub-pixel fraction included).
        def _key(v: float | None) -> int:
            return -1 if v is None else round(v * 2000)
        if (bool(complete) == self._complete and _key(new_value) == _key(self._value)
                and len(new_segments) == len(self._segments)
                and all(w1 == w2 and _key(f1) == _key(f2) and s1 == s2
                        for (w1, f1, s1), (w2, f2, s2) in zip(new_segments, self._segments))):
            return
        self._complete = bool(complete)
        self._value = new_value
        self._segments = new_segments
        indeterminate = self._value is None or any(
            state == 'running' and frac is None for _w, frac, state in self._segments)
        if indeterminate and self.isVisible():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._value is None or any(s == 'running' and f is None for _w, f, s in self._segments):
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.05 / 1.2) % 1.0  # one stripe period per 1.2s (Mac)
        self.update()

    def paintEvent(self, _event) -> None:
        # LauncherProgressBar segmentedBody, pixel for pixel: 2px gaps between
        # weighted stage segments, radius 2, track ink 12%, fill textPrimary
        # (white 90%) while building, amber when complete, red on the failed
        # segment, diagonal barber-pole stripes on an indeterminate segment.
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        if w <= 0:
            return
        track = QColor(255, 255, 255, 31)
        tint = QColor(255, 255, 255, 230)
        if self._complete:
            tint = QColor(style.AMBER)
        segments = self._segments if len(self._segments) > 1 else [
            (1.0, self._value, 'failed' if any(s == 'failed' for _w, _f, s in self._segments) else 'running')]
        spacing = 2.0
        usable = max(0.0, w - spacing * max(0, len(segments) - 1))
        total_w = max(0.1, sum(max(0.1, wt) for wt, _f, _s in segments))
        x = 0.0
        for wt, frac, state in segments:
            seg_w = max(2.0, usable * max(0.1, wt) / total_w)
            rect = QRectF(x, 0, seg_w, h)
            path = QPainterPath()
            path.addRoundedRect(rect, 2, 2)
            p.save()
            p.setClipPath(path)
            p.setPen(Qt.NoPen)
            if state == 'done':
                p.setBrush(tint)
                p.drawRect(rect)
            elif state == 'pending':
                p.setBrush(track)
                p.drawRect(rect)
            elif frac is None:
                base = QColor(tint)
                base.setAlpha(41)
                p.setBrush(base)
                p.drawRect(rect)
                stripe_c = QColor(tint)
                stripe_c.setAlpha(115)
                p.setBrush(stripe_c)
                period, stripe = h * 3, h * 1.5
                phase = self._phase * period
                sx = x - h + phase - period
                while sx < x + seg_w:
                    poly = QPainterPath()
                    poly.moveTo(sx, h)
                    poly.lineTo(sx + h, 0)
                    poly.lineTo(sx + h + stripe, 0)
                    poly.lineTo(sx + stripe, h)
                    poly.closeSubpath()
                    p.drawPath(poly)
                    sx += period
            else:
                p.setBrush(track)
                p.drawRect(rect)
                fill_w = max(min(seg_w, 2.0), seg_w * min(max(frac, 0.0), 1.0)) if frac > 0 else 0.0
                if fill_w > 0:
                    p.setBrush(QColor(style.RED) if state == 'failed' else tint)
                    p.drawRect(QRectF(x, 0, fill_w, h))
            p.restore()
            x += seg_w + spacing


class StageStatusIcon(QWidget):
    """BuildProcessRows leading slot (20px): spinner / checkmark.circle.fill /
    xmark.octagon.fill / circle, as in SwiftUI."""

    def __init__(self, state: str = 'pending', parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._angle = 0
        self.setFixedSize(20, 20)
        from PySide6.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        if state == 'running':
            self._timer.start()

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            if state == 'running' and self.isVisible():
                self._timer.start()
            else:
                self._timer.stop()
            self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._state == 'running':
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(10, 10)
        r = 7.5
        if self._state == 'done':
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(style.GREEN))
            p.drawEllipse(c, r, r)
            pen = QPen(QColor(10, 26, 16), 1.8)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawLine(QPointF(6.4, 10.2), QPointF(9.0, 12.8))
            p.drawLine(QPointF(9.0, 12.8), QPointF(13.8, 7.4))
        elif self._state == 'failed':
            import math
            path = QPainterPath()
            for i in range(8):
                a = math.radians(22.5 + i * 45)
                pt = QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            path.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(style.RED))
            p.drawPath(path)
            pen = QPen(QColor(255, 255, 255), 1.8)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(7.2, 7.2), QPointF(12.8, 12.8))
            p.drawLine(QPointF(12.8, 7.2), QPointF(7.2, 12.8))
        elif self._state == 'running':
            pen = QPen(QColor(255, 255, 255, 64), 2.0)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, r - 1, r - 1)
            pen = QPen(QColor(style.ACCENT), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(QRectF(c.x() - r + 1, c.y() - r + 1, (r - 1) * 2, (r - 1) * 2),
                      int((90 - self._angle) * 16), int(-110 * 16))
        else:
            pen = QPen(QColor(255, 255, 255, 102), 1.4)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, r - 0.7, r - 0.7)


class BuildIconReveal(QWidget):
    """BuildIconReveal: the 64px app icon, grey while building, colour sweeping
    in from the leading edge with overall progress; outcome badge on finish."""

    def __init__(self, size: int = 64, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._pixmap: QPixmap | None = None
        self._grey: QPixmap | None = None
        self._progress = 1.0
        self._outcome = ''  # '' | 'success' | 'warning' | 'failed'
        self.setFixedSize(size, size)

    def set_icon(self, pixmap: QPixmap | None) -> None:
        if pixmap is not None and not pixmap.isNull():
            scaled = pixmap.scaled(self._size, self._size,
                                   Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = max(0, (scaled.width() - self._size) // 2)
            y = max(0, (scaled.height() - self._size) // 2)
            self._pixmap = scaled.copy(x, y, self._size, self._size)
            img = self._pixmap.toImage().convertToFormat(
                self._pixmap.toImage().Format.Format_Grayscale8)
            self._grey = QPixmap.fromImage(img)
        else:
            self._pixmap = None
            self._grey = None
        self.update()

    def set_progress(self, progress: float, outcome: str = '') -> None:
        new = min(max(progress, 0.0), 1.0)
        if outcome == self._outcome and round(new * self._size) == round(self._progress * self._size):
            return  # reveal edge has not moved a pixel
        self._progress = new
        self._outcome = outcome
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = float(self._size)
        rect = QRectF(0, 0, s, s)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.save()
        p.setClipPath(path)
        if self._pixmap is not None:
            if self._grey is not None:
                p.drawPixmap(0, 0, self._grey)
                p.setOpacity(0.55)
                p.fillRect(rect, QColor(14, 14, 15))
                p.setOpacity(1.0)
            reveal_w = s * self._progress
            if reveal_w > 0:
                p.save()
                p.setClipRect(QRectF(0, 0, reveal_w, s), Qt.IntersectClip)
                p.drawPixmap(0, 0, self._pixmap)
                p.restore()
        else:
            grad = QLinearGradient(0, 0, s, s)
            grad.setColorAt(0.0, QColor(style.SURFACE_RAISED))
            grad.setColorAt(1.0, QColor(style.CARD))
            p.fillRect(rect, grad)
            f = QFont(self.font())
            f.setPointSizeF(22)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 140))
            p.drawText(rect, Qt.AlignCenter, '🎮')
        p.restore()
        pen = QPen(QColor(255, 255, 255, 26), 1.0)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        if self._outcome:
            color = {'success': style.GREEN, 'warning': style.AMBER}.get(self._outcome, style.RED)
            c = QPointF(s - 7, s - 7)
            p.setPen(QPen(QColor(style.BG), 2.0))
            p.setBrush(QColor(color))
            p.drawEllipse(c, 9, 9)
            pen = QPen(QColor(10, 26, 16) if self._outcome == 'success' else QColor(255, 255, 255), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            if self._outcome == 'success':
                p.drawLine(QPointF(c.x() - 4, c.y() + 0.4), QPointF(c.x() - 1.2, c.y() + 3.2))
                p.drawLine(QPointF(c.x() - 1.2, c.y() + 3.2), QPointF(c.x() + 4.4, c.y() - 3.2))
            elif self._outcome == 'warning':
                p.drawLine(QPointF(c.x(), c.y() - 4), QPointF(c.x(), c.y() + 1.4))
                p.drawPoint(QPointF(c.x(), c.y() + 4.2))
            else:
                p.drawLine(QPointF(c.x() - 3.4, c.y() - 3.4), QPointF(c.x() + 3.4, c.y() + 3.4))
                p.drawLine(QPointF(c.x() + 3.4, c.y() - 3.4), QPointF(c.x() - 3.4, c.y() + 3.4))
