from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDropEvent,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from ..osd.registry import ElementRegistry, PlacedElement
from ..telemetry import TelemetryStore
from . import theme
from .osd_widget import OsdElementWidget

GRID_COLS = 40
GRID_ROWS = 30
MIME_TYPE = "application/x-piosd-element"


class VideoCanvas(QWidget):
    """Editor canvas: live camera (or mock pattern) + 40x30 grid + placed elements."""

    elementsChanged = Signal()
    styleEditRequested = Signal(str)  # instance_id

    def __init__(self, telemetry: TelemetryStore, registry: ElementRegistry, parent=None) -> None:
        super().__init__(parent)
        self.telemetry = telemetry
        self.registry = registry
        self.setMinimumSize(640, 360)
        self.setAcceptDrops(True)
        self.setStyleSheet(f"background:{theme.CANVAS_BG};")
        self._frame_pix: Optional[QPixmap] = None
        self._placed: List[PlacedElement] = []
        self._widgets: Dict[str, OsdElementWidget] = {}
        self._show_grid = True

    # ----- geometry --------------------------------------------------
    def video_rect(self) -> QRect:
        """Largest 16:9 rectangle that fits the widget (letterboxed)."""
        w = max(1, self.width())
        h = max(1, self.height())
        ar = 16 / 9
        if w / h > ar:
            new_w = int(h * ar)
            return QRect((w - new_w) // 2, 0, new_w, h)
        new_h = int(w / ar)
        return QRect(0, (h - new_h) // 2, w, new_h)

    def cell_size(self) -> Tuple[float, float]:
        r = self.video_rect()
        return r.width() / GRID_COLS, r.height() / GRID_ROWS

    def grid_to_pixel(self, gx: int, gy: int) -> Tuple[int, int]:
        cw, ch = self.cell_size()
        r = self.video_rect()
        return int(r.x() + gx * cw), int(r.y() + gy * ch)

    def pixel_to_grid(self, px: int, py: int) -> Tuple[int, int]:
        cw, ch = self.cell_size()
        r = self.video_rect()
        gx = int((px - r.x()) / max(1e-6, cw))
        gy = int((py - r.y()) / max(1e-6, ch))
        return gx, gy

    def snap_position(self, px: int, py: int, ew: int, eh: int) -> Tuple[int, int]:
        cw, ch = self.cell_size()
        r = self.video_rect()
        gx = round((px - r.x()) / max(1e-6, cw))
        gy = round((py - r.y()) / max(1e-6, ch))
        gx = max(0, min(GRID_COLS - ew, gx))
        gy = max(0, min(GRID_ROWS - eh, gy))
        return gx, gy

    # ----- live frame ------------------------------------------------
    def set_frame(self, bgr_frame: np.ndarray) -> None:
        try:
            rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
            self._frame_pix = QPixmap.fromImage(img)
        except Exception:
            return
        self.update()

    def clear_frame(self) -> None:
        self._frame_pix = None
        self.update()

    # ----- painting --------------------------------------------------
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.CANVAS_BG))
        r = self.video_rect()

        if self._frame_pix is not None:
            scaled = self._frame_pix.scaled(
                r.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            p.drawPixmap(r, scaled)
        else:
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            grad.setColorAt(0.0, QColor(theme.MOCK_GRAD_START))
            grad.setColorAt(1.0, QColor(theme.MOCK_GRAD_END))
            p.fillRect(r, QBrush(grad))
            p.setPen(QPen(QColor(*theme.MOCK_CROSSHAIR), 1))
            cx = r.center().x()
            cy = r.center().y()
            p.drawLine(cx, r.top(), cx, r.bottom())
            p.drawLine(r.left(), cy, r.right(), cy)
            p.setPen(QColor(*theme.MOCK_LABEL_RGBA))
            f = p.font()
            f.setPointSize(13)
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, "No camera — preview")

        # Editor dim: 50% black over the video so OSD elements pop. Drawn
        # before the grid so the grid keeps its full visibility on top.
        p.fillRect(r, QColor(0, 0, 0, theme.CANVAS_DIM_ALPHA))

        if self._show_grid:
            cw, ch = self.cell_size()
            for c in range(1, GRID_COLS):
                x = int(r.x() + c * cw)
                p.setPen(QPen(QColor(*(theme.GRID_MAJOR_RGBA if c % 5 == 0 else theme.GRID_MINOR_RGBA)), 1))
                p.drawLine(x, r.top(), x, r.bottom())
            for ro in range(1, GRID_ROWS):
                y = int(r.y() + ro * ch)
                p.setPen(QPen(QColor(*(theme.GRID_MAJOR_RGBA if ro % 5 == 0 else theme.GRID_MINOR_RGBA)), 1))
                p.drawLine(r.left(), y, r.right(), y)

        p.setPen(QPen(QColor(*theme.VIDEO_BORDER_RGBA), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))

    # ----- placement -------------------------------------------------
    def add_element_at_pixel(self, type_id: str, px: int, py: int) -> None:
        et = self.registry.get(type_id)
        if et is None:
            return
        gx_raw, gy_raw = self.pixel_to_grid(px, py)
        gx = max(0, min(GRID_COLS - et.width, gx_raw - et.width // 2))
        gy = max(0, min(GRID_ROWS - et.height, gy_raw - et.height // 2))
        placed = PlacedElement.new(type_id, gx, gy)
        self._placed.append(placed)
        self._spawn_widget(placed)
        self.elementsChanged.emit()

    def _spawn_widget(self, placed: PlacedElement) -> None:
        et = self.registry.get(placed.type_id)
        if et is None:
            return
        w = OsdElementWidget(placed, et, self.telemetry, self, draggable=True)
        w.removed.connect(lambda iid=placed.instance_id: self._remove_element(iid))
        w.moved.connect(self._on_element_moved)
        w.styleEdit.connect(
            lambda iid=placed.instance_id: self.styleEditRequested.emit(iid)
        )
        self._widgets[placed.instance_id] = w
        self._update_widget_geometry(placed)
        w.show()

    def find_placed(self, instance_id: str) -> Optional[PlacedElement]:
        for pl in self._placed:
            if pl.instance_id == instance_id:
                return pl
        return None

    def apply_style_changed(self, instance_id: str) -> None:
        """Call after mutating a placed element's style externally."""
        w = self._widgets.get(instance_id)
        if w is not None:
            w.apply_style()
        self.elementsChanged.emit()

    def _on_element_moved(self, instance_id: str, gx: int, gy: int) -> None:
        for pl in self._placed:
            if pl.instance_id == instance_id:
                pl.x = gx
                pl.y = gy
                break
        self.elementsChanged.emit()

    def _remove_element(self, instance_id: str) -> None:
        self._placed = [pl for pl in self._placed if pl.instance_id != instance_id]
        w = self._widgets.pop(instance_id, None)
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        self.elementsChanged.emit()

    def _update_widget_geometry(self, placed: PlacedElement) -> None:
        et = self.registry.get(placed.type_id)
        if et is None:
            return
        w = self._widgets.get(placed.instance_id)
        if w is None:
            return
        cw, ch = self.cell_size()
        r = self.video_rect()
        x = int(r.x() + placed.x * cw)
        y = int(r.y() + placed.y * ch)
        ww = int(et.width * cw)
        hh = int(et.height * ch)
        w.setGeometry(x, y, ww, hh)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        for pl in self._placed:
            self._update_widget_geometry(pl)

    def set_placed(self, placed: List[PlacedElement]) -> None:
        for iid in list(self._widgets.keys()):
            w = self._widgets.pop(iid)
            w.setParent(None)
            w.deleteLater()
        self._placed = []
        for pl in placed:
            if self.registry.get(pl.type_id) is None:
                continue
            self._placed.append(pl)
            self._spawn_widget(pl)
        self.elementsChanged.emit()

    def placed_elements(self) -> List[PlacedElement]:
        return list(self._placed)

    def refresh_values(self) -> None:
        for w in self._widgets.values():
            w.refresh()

    # ----- drag and drop --------------------------------------------
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasFormat(MIME_TYPE):
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasFormat(MIME_TYPE):
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent) -> None:  # noqa: N802
        if not e.mimeData().hasFormat(MIME_TYPE):
            return
        type_id = bytes(e.mimeData().data(MIME_TYPE)).decode("utf-8", errors="ignore")
        pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
        self.add_element_at_pixel(type_id, pos.x(), pos.y())
        e.acceptProposedAction()
