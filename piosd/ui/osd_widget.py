from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPixmap,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
)

from ..osd.registry import PlacedElement, resolve_icon_path
from ..script_runner import ScriptRunner
from ..telemetry import TelemetryStore
from . import theme


# Font sizes are a percent of a single grid cell's height (taken from the
# canvas, not the element). So when the user makes an element span more
# cells, the box grows but the text stays the same size; when the viewport
# resizes (cells get bigger or smaller), the text scales with it.
TITLE_PCT_OF_CELL = 0.55
VALUE_PCT_OF_CELL = 0.85


def _luminance(color: QColor) -> float:
    """Rec.709 relative luminance, 0..1."""
    return 0.2126 * color.redF() + 0.7152 * color.greenF() + 0.0722 * color.blueF()


def _smart_outline_color(text_color_str: str) -> QColor:
    """Black outline for light text, white outline for dark text."""
    c = QColor(text_color_str)
    if not c.isValid():
        return QColor("black")
    return QColor("black") if _luminance(c) > 0.5 else QColor("white")


class OutlinedLabel(QLabel):
    """QLabel that paints its (rich) text with a thick contrasting outline so
    the content reads cleanly over any video. The outline colour is set by
    the caller (see _smart_outline_color); ``outline_width = 0`` short-
    circuits back to plain QLabel rendering for editor mode."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.RichText)
        self._outline_width = 0
        self._outline_color = QColor("black")
        # Cache the rasterised text + outline so we don't re-render every paint.
        self._cache_key = None
        self._text_img: Optional[QImage] = None
        self._outline_img: Optional[QImage] = None

    def setOutlineWidth(self, w: int) -> None:
        w = max(0, int(w))
        if w != self._outline_width:
            self._outline_width = w
            self._cache_key = None
            self.update()

    def setOutlineColor(self, color) -> None:
        c = QColor(color)
        if c.rgba() != self._outline_color.rgba():
            self._outline_color = c
            self._cache_key = None
            self.update()

    def setText(self, text) -> None:  # noqa: N802
        super().setText(text)
        self._cache_key = None
        self.updateGeometry()

    def setFont(self, font) -> None:  # noqa: N802
        super().setFont(font)
        self._cache_key = None
        self.updateGeometry()

    def _text_doc_size(self) -> QSize:
        text = self.text()
        if not text:
            return QSize(0, 0)
        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        if self.textFormat() == Qt.PlainText:
            doc.setPlainText(text)
        else:
            doc.setHtml(text)
        doc.setTextWidth(-1)
        return doc.size().toSize()

    def sizeHint(self) -> QSize:  # noqa: N802
        s = self._text_doc_size()
        ow = self._outline_width
        return QSize(s.width() + 2 * ow, s.height() + 2 * ow)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def _build_cache(self) -> None:
        text = self.text()
        if not text:
            self._text_img = None
            self._outline_img = None
            return

        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        if self.textFormat() == Qt.PlainText:
            doc.setPlainText(text)
        else:
            doc.setHtml(text)
        doc.setTextWidth(-1)
        size = doc.size().toSize()
        if size.width() <= 0 or size.height() <= 0:
            self._text_img = None
            self._outline_img = None
            return

        text_img = QImage(size, QImage.Format_ARGB32_Premultiplied)
        text_img.fill(Qt.transparent)
        tp = QPainter(text_img)
        tp.setRenderHint(QPainter.Antialiasing)
        tp.setRenderHint(QPainter.TextAntialiasing)
        doc.drawContents(tp)
        tp.end()
        self._text_img = text_img

        if self._outline_width <= 0:
            self._outline_img = None
            return

        outline_img = QImage(text_img.size(), QImage.Format_ARGB32_Premultiplied)
        outline_img.fill(Qt.transparent)
        op = QPainter(outline_img)
        op.drawImage(0, 0, text_img)
        op.setCompositionMode(QPainter.CompositionMode_SourceIn)
        op.fillRect(outline_img.rect(), self._outline_color)
        op.end()
        self._outline_img = outline_img

    def paintEvent(self, _e) -> None:  # noqa: N802
        if self._outline_width <= 0:
            # No outline requested — fall back to normal QLabel rendering
            # (uses QSS colour, supports rich text, etc.).
            super().paintEvent(_e)
            return

        key = (
            self.text(),
            self.font().pixelSize(),
            self.font().bold(),
            self._outline_color.rgba(),
            self._outline_width,
        )
        if key != self._cache_key:
            self._cache_key = key
            self._build_cache()
        if self._text_img is None:
            return

        text_img = self._text_img
        outline_img = self._outline_img
        align = self.alignment()
        tw, th = text_img.width(), text_img.height()
        ow = self._outline_width
        # Inset by ow at the edges so the outline stamps don't get clipped by
        # the widget's bounds on left/right/top/bottom-aligned text.
        if align & Qt.AlignRight:
            x = self.width() - tw - ow
        elif align & Qt.AlignHCenter:
            x = (self.width() - tw) // 2
        else:
            x = ow
        if align & Qt.AlignBottom:
            y = self.height() - th - ow
        elif align & Qt.AlignVCenter:
            y = (self.height() - th) // 2
        else:
            y = ow

        painter = QPainter(self)
        ow2 = ow * ow
        for dx in range(-ow, ow + 1):
            for dy in range(-ow, ow + 1):
                if dx == 0 and dy == 0:
                    continue
                if dx * dx + dy * dy > ow2:
                    continue
                painter.drawImage(x + dx, y + dy, outline_img)
        painter.drawImage(x, y, text_img)


def _tinted_pixmap(pix: QPixmap, color_str: str) -> QPixmap:
    """Recolour a white-on-transparent icon to ``color_str`` while preserving
    its alpha mask. Used so icons inherit the element's text colour."""
    if pix is None or pix.isNull():
        return pix
    color = QColor(color_str)
    if not color.isValid():
        return pix
    out = QPixmap(pix.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pix)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(out.rect(), color)
    p.end()
    return out


class OsdElementWidget(QFrame):
    """Visual OSD element: optional title above an optional-icon-plus-value row.

    Reads everything from its ``PlacedElement`` — name, field, format, icon,
    color, scale, alignment — so a single dialog can configure every aspect.

    In edit mode (``draggable=True``) shows a dashed outline and supports
    drag-to-move + right-click menu (Edit…/Remove). In overlay mode it renders
    just the text + icon with a real Qt drop shadow per label for legibility
    over video.

    Title row is hidden when ``placed.name`` is blank.
    """

    moved = Signal(str, int, int)
    removed = Signal()
    editRequested = Signal()

    def __init__(
        self,
        placed: PlacedElement,
        telemetry: TelemetryStore,
        canvas,
        draggable: bool = True,
    ) -> None:
        super().__init__(canvas)
        self.placed = placed
        self.telemetry = telemetry
        self.canvas = canvas
        self.draggable = draggable
        self._press_global = None
        self._press_origin = None
        self._pending_grid: Optional[tuple] = None

        if draggable:
            self.setCursor(Qt.OpenHandCursor)
            self.setStyleSheet(theme.element_editor_frame_qss())
        else:
            self.setStyleSheet(theme.element_overlay_frame_qss())

        v = QVBoxLayout(self)
        v.setContentsMargins(4, 2, 4, 2)
        v.setSpacing(-2)  # pull title and body close together vertically

        # Stretchers above + below the title/body pair so the whole group is
        # vertically centered inside the element box (rather than top-aligned
        # with empty space below).
        v.addStretch(1)

        # Title row — hidden when name is blank.
        self.title_label = OutlinedLabel()
        self.title_label.setText(placed.name)
        # Bottom-align title text so the title sits right above the value row,
        # minimising the visual gap.
        self.title_label.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        v.addWidget(self.title_label, 0)

        # Body row: stretchers either side of an icon-plus-value group that is
        # sized to its content. Two setStretch() calls on the stretchers
        # reposition the group as left / centre / right per placed.alignment.
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)

        body.addStretch(1)   # 0: left stretcher

        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.icon_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        # Without this the QLabel fills its area with QPalette::Window first,
        # and the icon PNG's transparent corners reveal that solid dark fill
        # instead of letting the canvas show through.
        self.icon_label.setStyleSheet("background: transparent;")
        body.addWidget(self.icon_label)  # 1

        # Value + unit live as rich text inside a single label so they sit
        # adjacent to each other regardless of alignment. The two spans use
        # different font sizes (value large, unit at the title size).
        self.value_label = OutlinedLabel()
        self.value_label.setText("--")
        # Top-align value text so it sits flush under the title.
        self.value_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        # Size to content so the stretchers can push the group around.
        self.value_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
        body.addWidget(self.value_label)  # 2

        body.addStretch(1)   # 3: right stretcher

        v.addLayout(body, 0)
        v.addStretch(1)
        self._body = body

        self._title_px = 8
        self._value_px = 11

        # Cache the raw icon pixmap so style changes only need to re-tint, not
        # re-load from disk every refresh.
        self._raw_icon: Optional[QPixmap] = None
        self._load_icon()

        # Overlay mode (Screen B) gets a thick contrasting text outline so the
        # value/title read cleanly over arbitrary video. Editor mode keeps the
        # backdrop for contrast and leaves outline width at 0.
        self._overlay_outline_width = 3 if not draggable else 0

        # Script mode: when placed.script is set the label/icon stack is hidden
        # and paintEvent runs the user's render() instead.
        self._script_runner: Optional[ScriptRunner] = None
        self._script_values: dict = {}
        if placed.script:
            self._script_runner = ScriptRunner(placed.script)
            self.title_label.hide()
            self.icon_label.hide()
            self.value_label.hide()

        self.apply_style()
        self.refresh()

    # ----- icon ------------------------------------------------------
    def _load_icon(self) -> None:
        self._raw_icon = None
        icon_path = resolve_icon_path(self.placed.icon)
        if icon_path is not None:
            pm = QPixmap(str(icon_path))
            if not pm.isNull():
                self._raw_icon = pm
        if self._raw_icon is None:
            self.icon_label.hide()
        else:
            self.icon_label.show()

    def _refresh_icon_pixmap(self) -> None:
        if self._raw_icon is None:
            return
        # Match the icon to the value label's actual rendered text size, not
        # just the font ascent — QTextDocument adds line spacing on top.
        vl = self.value_label
        if isinstance(vl, OutlinedLabel):
            text_size = vl._text_doc_size()
            text_h = text_size.height()
            ow = vl._outline_width
        else:
            text_h = QFontMetrics(vl.font()).height()
            ow = 0
        if text_h <= 0:
            text_h = QFontMetrics(vl.font()).height()

        pixmap_target = max(12, text_h)
        scaled = self._raw_icon.scaled(
            pixmap_target, pixmap_target,
            Qt.KeepAspectRatio, Qt.SmoothTransformation,
        )
        text_color = self.placed.color or "white"
        tinted = _tinted_pixmap(scaled, text_color)

        if ow <= 0:
            final = tinted
        else:
            # Add the same contrasting border the text gets: stamp the icon
            # in the outline colour at every offset within a radius of ow,
            # then drop the tinted icon on top. Composite is bigger than the
            # raw icon by ow on every side.
            outline = _smart_outline_color(text_color)
            outline_pix = _tinted_pixmap(scaled, outline.name())
            final = QPixmap(tinted.width() + 2 * ow, tinted.height() + 2 * ow)
            final.fill(Qt.transparent)
            p = QPainter(final)
            ow2 = ow * ow
            for dx in range(-ow, ow + 1):
                for dy in range(-ow, ow + 1):
                    if dx == 0 and dy == 0:
                        continue
                    if dx * dx + dy * dy > ow2:
                        continue
                    p.drawPixmap(ow + dx, ow + dy, outline_pix)
            p.drawPixmap(ow, ow, tinted)
            p.end()

        self.icon_label.setPixmap(final)
        # icon_label height matches value_label.sizeHint().height() so the
        # HBoxLayout aligns them at the same Y. Width includes the outline
        # padding too.
        self.icon_label.setFixedSize(final.width(), text_h + 2 * ow)

    # ----- style + fonts --------------------------------------------
    def apply_style(self) -> None:
        """Recompute label colours, alignment, fonts, icon tint, title
        visibility from ``self.placed``."""
        if self._script_runner is not None:
            # Script mode owns the entire interior — keep all labels hidden
            # and trigger a repaint.
            self.title_label.hide()
            self.icon_label.hide()
            self.value_label.hide()
            self.update()
            return
        align_map = {
            "left": Qt.AlignLeft | Qt.AlignVCenter,
            "center": Qt.AlignCenter,
            "right": Qt.AlignRight | Qt.AlignVCenter,
        }
        align = align_map.get(self.placed.alignment, Qt.AlignCenter)

        # Title goes through OutlinedLabel as rich text — wrap in a span so
        # the QTextDocument rasteriser picks up the dim colour. Editor mode
        # (outline_width=0) falls back to plain QLabel rendering which uses
        # the QSS colour set below.
        if self.placed.name.strip():
            self.title_label.setText(
                f'<span style="color:{self._dim(self.placed.color or "white", 0.78 if self.draggable else 0.85)};">'
                f'{self.placed.name}</span>'
            )
        else:
            self.title_label.setText("")
        self.title_label.setAlignment(align)
        # Hide the title row entirely when the user left it blank.
        self.title_label.setVisible(bool(self.placed.name.strip()))
        self.value_label.setAlignment(align)

        # Body stretchers (indices 0 and 3 — see __init__): adjust their
        # stretch factors so the icon+value group is left/centre/right pinned.
        if self.placed.alignment == "left":
            self._body.setStretch(0, 0)
            self._body.setStretch(3, 1)
        elif self.placed.alignment == "right":
            self._body.setStretch(0, 1)
            self._body.setStretch(3, 0)
        else:
            self._body.setStretch(0, 1)
            self._body.setStretch(3, 1)

        value_color = self.placed.color or "white"
        dim_color = self._dim(value_color, 0.78 if self.draggable else 0.85)

        # Title gets its colour via a wrapper span (used by OutlinedLabel's
        # rich-text raster). Editor mode also relies on QSS for plain rendering.
        self.title_label.setStyleSheet(
            f"color:{dim_color}; background:transparent;"
        )
        # Value label colour is set per-span in the HTML; the label itself
        # stays background-transparent.
        self.value_label.setStyleSheet("background:transparent;")

        # Overlay-mode outline: thick contrasting border, colour flips based
        # on the value's luminance (black outline on light text, white on dark).
        outline_color = _smart_outline_color(value_color)
        for lbl in (self.title_label, self.value_label):
            lbl.setOutlineColor(outline_color)
            lbl.setOutlineWidth(self._overlay_outline_width)

        self._update_fonts()
        # refresh() rebuilds the value HTML with the new fonts/colour so
        # _refresh_icon_pixmap can measure the actual rendered text size.
        self.refresh()
        self._refresh_icon_pixmap()
        self.update()

    @staticmethod
    def _dim(color_str: str, factor: float) -> str:
        c = QColor(color_str)
        if not c.isValid():
            return color_str
        c.setAlphaF(max(0.0, min(1.0, factor)))
        return c.name(QColor.HexArgb)

    def _update_fonts(self) -> None:
        # Font size is a percent of one canvas cell's pixel height, NOT the
        # element's own height. So a wider/taller element keeps the same font
        # size, but a bigger viewport (bigger cells) does scale text up.
        try:
            _cw, ch = self.canvas.cell_size()
        except Exception:
            ch = 36.0  # sensible fallback if canvas isn't fully wired yet
        scale = max(0.5, min(2.0, self.placed.scale))
        self._title_px = max(7, int(ch * TITLE_PCT_OF_CELL * scale))
        self._value_px = max(8, int(ch * VALUE_PCT_OF_CELL * scale))
        tf = QFont()
        tf.setPixelSize(self._title_px)
        self.title_label.setFont(tf)
        bf = QFont()
        bf.setPixelSize(self._value_px)
        bf.setBold(True)
        self.value_label.setFont(bf)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._update_fonts()
        self._refresh_icon_pixmap()

    # ----- data ------------------------------------------------------
    def refresh(self) -> None:
        if self._script_runner is not None:
            # Pre-fetch only the fields the script declared so render() can be
            # a pure function of (size, values).
            self._script_values = {
                f: self.telemetry.get(f, None) for f in self._script_runner.fields()
            }
            self.update()
            return
        val = self.telemetry.get(self.placed.field, None)
        value_str = "--" if val is None else self.placed.render(val)
        self.value_label.setText(self._build_value_html(value_str))

    # ----- script mode: custom paint --------------------------------
    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self._script_runner is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setClipRect(self.rect())
        err = self._script_runner.render(
            p, self.width(), self.height(), self._script_values
        )
        p.end()
        if err is not None:
            ep = QPainter(self)
            ep.setPen(QColor("#FF5A5F"))
            f = QFont()
            f.setPixelSize(max(9, min(11, self.height() // 6)))
            ep.setFont(f)
            ep.drawText(self.rect().adjusted(4, 2, -4, -2),
                        Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap,
                        err)
            ep.end()

    def _build_value_html(self, value_str: str) -> str:
        """Compose the value + unit as a single rich-text string so they sit
        next to each other no matter what alignment the user picked."""
        value_color = self.placed.color or "white"
        unit_color = self._dim(value_color, 0.78 if self.draggable else 0.85)
        unit_html = ""
        unit = (self.placed.unit or "").strip()
        if unit:
            # Small thin-space character between value and unit instead of a
            # full nbsp — keeps them closer together.
            unit_html = (
                f' <span style="font-size:{self._title_px}px;'
                f'color:{unit_color};font-weight:400;">{unit}</span>'
            )
        return (
            f'<span style="font-size:{self._value_px}px;'
            f'color:{value_color};font-weight:800;">{value_str}</span>'
            + unit_html
        )

    # ----- interaction ----------------------------------------------
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.draggable:
            return
        if e.button() == Qt.LeftButton:
            self._press_global = e.globalPosition().toPoint()
            self._press_origin = self.pos()
            self.raise_()
            self.setCursor(Qt.ClosedHandCursor)
            e.accept()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self.draggable or self._press_global is None:
            return
        delta = e.globalPosition().toPoint() - self._press_global
        new_pos = self._press_origin + delta
        gx, gy = self.canvas.snap_position(
            new_pos.x(), new_pos.y(), self.placed.width, self.placed.height
        )
        self._pending_grid = (gx, gy)
        snap_px = self.canvas.grid_to_pixel(gx, gy)
        self.move(*snap_px)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if not self.draggable:
            return
        self.setCursor(Qt.OpenHandCursor)
        if self._pending_grid is not None:
            gx, gy = self._pending_grid
            self.placed.x = gx
            self.placed.y = gy
            self.moved.emit(self.placed.instance_id, gx, gy)
            self._pending_grid = None
        self._press_global = None
        self._press_origin = None

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        if not self.draggable:
            return
        menu = QMenu(self)
        act_edit = menu.addAction("Edit…")
        menu.addSeparator()
        act_remove = menu.addAction("Remove")
        chosen = menu.exec(e.globalPos())
        if chosen is act_remove:
            self.removed.emit()
        elif chosen is act_edit:
            self.editRequested.emit()
