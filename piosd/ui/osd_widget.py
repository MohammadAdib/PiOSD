from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
)

from ..osd.registry import PlacedElement, resolve_icon_path
from ..telemetry import TelemetryStore
from . import theme


# Font sizes are a percent of a single grid cell's height (taken from the
# canvas, not the element). So when the user makes an element span more
# cells, the box grows but the text stays the same size; when the viewport
# resizes (cells get bigger or smaller), the text scales with it.
TITLE_PCT_OF_CELL = 0.55
VALUE_PCT_OF_CELL = 0.85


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
        self.title_label = QLabel(placed.name)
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
        self.value_label = QLabel("--")
        self.value_label.setTextFormat(Qt.RichText)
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

        # Drop shadow on visible labels in overlay mode.
        if not draggable:
            for lbl in (self.title_label, self.value_label):
                eff = QGraphicsDropShadowEffect(lbl)
                eff.setBlurRadius(theme.ELEMENT_OVERLAY_SHADOW_BLUR)
                eff.setOffset(0, 0)
                eff.setColor(QColor(0, 0, 0, theme.ELEMENT_OVERLAY_SHADOW_ALPHA))
                lbl.setGraphicsEffect(eff)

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
        # Icon matches the value font's rendered line height so the icon and
        # value sit at the same Y with the same height inside the body row.
        fm = QFontMetrics(self.value_label.font())
        target = max(12, fm.height())
        scaled = self._raw_icon.scaled(
            target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        tinted = _tinted_pixmap(scaled, self.placed.color or "white")
        self.icon_label.setPixmap(tinted)
        # Force the label to match the value-line height exactly so the
        # QHBoxLayout's vertical centering produces identical Y for both.
        self.icon_label.setFixedSize(tinted.width(), target)

    # ----- style + fonts --------------------------------------------
    def apply_style(self) -> None:
        """Recompute label colours, alignment, fonts, icon tint, title
        visibility from ``self.placed``."""
        align_map = {
            "left": Qt.AlignLeft | Qt.AlignVCenter,
            "center": Qt.AlignCenter,
            "right": Qt.AlignRight | Qt.AlignVCenter,
        }
        align = align_map.get(self.placed.alignment, Qt.AlignCenter)

        self.title_label.setText(self.placed.name)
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

        self.title_label.setStyleSheet(
            f"color:{dim_color}; background:transparent;"
        )
        # Value label colour is set per-span in the HTML; the label itself
        # stays background-transparent.
        self.value_label.setStyleSheet("background:transparent;")

        self._update_fonts()
        self._refresh_icon_pixmap()
        self.refresh()           # rebuild value HTML with new fonts/colour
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
        val = self.telemetry.get(self.placed.field, None)
        value_str = "--" if val is None else self.placed.render(val)
        self.value_label.setText(self._build_value_html(value_str))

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
