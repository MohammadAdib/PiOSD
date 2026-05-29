from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QLabel, QMenu, QVBoxLayout

from ..osd.registry import ElementStyle, OsdElementType, PlacedElement
from ..telemetry import TelemetryStore
from . import theme


DEFAULT_TITLE_PCT = 0.28
DEFAULT_VALUE_PCT = 0.50


class OsdElementWidget(QFrame):
    """Visual OSD element: small title above a larger value.

    In edit mode (``draggable=True``) shows a dashed outline and supports
    drag-to-move + right-click menu (Style.../Remove). In overlay mode it
    renders only the title and value, with a soft text shadow for legibility.
    """

    moved = Signal(str, int, int)
    removed = Signal()
    styleEdit = Signal()

    def __init__(
        self,
        placed: PlacedElement,
        element_type: OsdElementType,
        telemetry: TelemetryStore,
        canvas,
        draggable: bool = True,
    ) -> None:
        super().__init__(canvas)
        self.placed = placed
        self.element_type = element_type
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
        v.setSpacing(0)

        self.title_label = QLabel(element_type.name)
        self.value_label = QLabel("--")
        v.addWidget(self.title_label)
        v.addWidget(self.value_label, 1)

        self.apply_style()
        self.refresh()

    # ----- style + fonts --------------------------------------------
    def _effective_style(self) -> ElementStyle:
        return self.placed.style or ElementStyle()

    def apply_style(self) -> None:
        """Recompute label colors, alignment, and fonts from placed.style."""
        s = self._effective_style()

        align_map = {
            "left": Qt.AlignLeft | Qt.AlignVCenter,
            "center": Qt.AlignCenter,
            "right": Qt.AlignRight | Qt.AlignVCenter,
        }
        align = align_map.get(s.alignment, Qt.AlignCenter)
        self.title_label.setAlignment(align)
        self.value_label.setAlignment(align)

        value_color = s.color or "white"
        # Title is a touch dimmer than the value for visual hierarchy.
        title_color = self._dim(value_color, 0.78 if self.draggable else 0.85)

        self.title_label.setStyleSheet(
            f"color:{title_color}; background:transparent;"
        )
        self.value_label.setStyleSheet(
            f"color:{value_color}; background:transparent; font-weight:800;"
        )

        self._update_fonts()
        self.update()

    @staticmethod
    def _dim(color_str: str, factor: float) -> str:
        c = QColor(color_str)
        if not c.isValid():
            return color_str
        c.setAlphaF(max(0.0, min(1.0, factor)))
        return c.name(QColor.HexArgb)

    def _update_fonts(self) -> None:
        h = max(self.height(), 24)
        scale = max(0.5, min(2.0, self._effective_style().scale))
        title_px = max(8, int(h * DEFAULT_TITLE_PCT * scale))
        value_px = max(11, int(h * DEFAULT_VALUE_PCT * scale))
        tf = QFont()
        tf.setPixelSize(title_px)
        vf = QFont()
        vf.setPixelSize(value_px)
        vf.setBold(True)
        self.title_label.setFont(tf)
        self.value_label.setFont(vf)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._update_fonts()

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self.draggable:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(*theme.ELEMENT_SHADOW_RGBA), 3))
        for off in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            r = self.title_label.geometry().translated(*off)
            p.drawText(r, self.title_label.alignment(), self.title_label.text())
            r = self.value_label.geometry().translated(*off)
            p.drawText(r, self.value_label.alignment(), self.value_label.text())

    # ----- data ------------------------------------------------------
    def refresh(self) -> None:
        val = self.telemetry.get(self.element_type.field, None)
        if val is None:
            self.value_label.setText("--")
            return
        self.value_label.setText(self.element_type.render(val))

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
            new_pos.x(), new_pos.y(), self.element_type.width, self.element_type.height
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
        act_style = menu.addAction("Style…")
        menu.addSeparator()
        act_remove = menu.addAction("Remove")
        chosen = menu.exec(e.globalPos())
        if chosen is act_remove:
            self.removed.emit()
        elif chosen is act_style:
            self.styleEdit.emit()
