from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..osd.registry import ElementRegistry, PlacedElement
from ..telemetry import TelemetryStore
from . import theme
from .osd_widget import OsdElementWidget

GRID_COLS = 40
GRID_ROWS = 30


class VideoCanvas(QWidget):
    """Editor canvas: live camera (or mock pattern) + 40x30 grid + placed elements."""

    elementsChanged = Signal()
    editRequested = Signal(str)             # instance_id — right-click → Edit…
    cellClicked = Signal(int, int)          # grid x, grid y — left click on empty cell

    def __init__(self, telemetry: TelemetryStore, registry: ElementRegistry, parent=None) -> None:
        super().__init__(parent)
        self.telemetry = telemetry
        self.registry = registry
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)            # hover highlight without mouse buttons held
        self.setStyleSheet(f"background:{theme.CANVAS_BG};")
        self._frame_pix: Optional[QPixmap] = None
        self._placed: List[PlacedElement] = []
        self._widgets: Dict[str, OsdElementWidget] = {}
        self._show_grid = True
        self._hover_cell: Optional[Tuple[int, int]] = None
        self._aspect_ratio = 16.0 / 9.0        # default; set via set_aspect_ratio

    # ----- aspect ratio + geometry ----------------------------------
    def set_aspect_ratio(self, ratio_str: str) -> None:
        """Switch the video area to 16:9 or 4:3. Repositions everything since
        cell sizes (and therefore element pixel positions / fonts) change."""
        if ratio_str == "16:9":
            ar = 16.0 / 9.0
        elif ratio_str == "4:3":
            ar = 4.0 / 3.0
        else:
            return
        if abs(ar - self._aspect_ratio) < 1e-6:
            return
        self._aspect_ratio = ar
        for pl in self._placed:
            self._update_widget_geometry(pl)
        self.update()

    def video_rect(self) -> QRect:
        """Largest rectangle of the chosen aspect ratio that fits the widget."""
        w = max(1, self.width())
        h = max(1, self.height())
        ar = self._aspect_ratio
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
            # Crop-fit: scale to fully fill the video rect (expanding past
            # the target if necessary), then clip + centre so the visible
            # area is exactly the video rect with the chosen aspect ratio.
            scaled = self._frame_pix.scaled(
                r.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            p.save()
            p.setClipRect(r)
            dx = r.x() - (scaled.width() - r.width()) // 2
            dy = r.y() - (scaled.height() - r.height()) // 2
            p.drawPixmap(dx, dy, scaled)
            p.restore()
        else:
            # CANVAS_BG already filled the full widget above, so the video
            # rect is already black — just label it.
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

        # Hover cell highlight (light accent fill + crisper outline).
        if self._hover_cell is not None:
            gx, gy = self._hover_cell
            cw, ch = self.cell_size()
            hx = int(r.x() + gx * cw)
            hy = int(r.y() + gy * ch)
            hw = max(1, int(cw))
            hh = max(1, int(ch))
            fill = QColor(theme.ACCENT)
            fill.setAlpha(70)
            p.fillRect(hx, hy, hw, hh, fill)
            outline = QColor(theme.ACCENT)
            outline.setAlpha(220)
            p.setPen(QPen(outline, 1))
            p.drawRect(hx, hy, hw - 1, hh - 1)

    # ----- mouse interaction ----------------------------------------
    def _grid_at(self, px: int, py: int) -> Optional[Tuple[int, int]]:
        gx, gy = self.pixel_to_grid(px, py)
        if 0 <= gx < GRID_COLS and 0 <= gy < GRID_ROWS:
            return gx, gy
        return None

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        cell = self._grid_at(e.position().toPoint().x(), e.position().toPoint().y())
        if cell != self._hover_cell:
            self._hover_cell = cell
            self.update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        if self._hover_cell is not None:
            self._hover_cell = None
            self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        # Clicks that land on a placed OsdElementWidget go to the child first
        # (for drag) — this fires only for clicks on the empty grid.
        if e.button() == Qt.LeftButton:
            cell = self._grid_at(e.position().toPoint().x(), e.position().toPoint().y())
            if cell is not None:
                self.cellClicked.emit(*cell)
                e.accept()
                return
        super().mousePressEvent(e)

    # ----- placement -------------------------------------------------
    def add_placed(self, placed: PlacedElement) -> None:
        """Place a fully-formed PlacedElement (centred-on logic is the caller's
        responsibility). Clamps to grid bounds before spawning."""
        placed.x = max(0, min(GRID_COLS - placed.width, placed.x))
        placed.y = max(0, min(GRID_ROWS - placed.height, placed.y))
        self._placed.append(placed)
        self._spawn_widget(placed)
        self.elementsChanged.emit()

    def replace_placed(self, instance_id: str, new_placed: PlacedElement) -> None:
        """Swap an existing placement with an edited version. Position +
        instance_id are carried over from the old one; everything else is
        whatever ``new_placed`` says."""
        old = self.find_placed(instance_id)
        if old is None:
            return
        new_placed.instance_id = instance_id
        new_placed.x = old.x
        new_placed.y = old.y
        # Re-clamp in case width/height changed.
        new_placed.x = max(0, min(GRID_COLS - new_placed.width, new_placed.x))
        new_placed.y = max(0, min(GRID_ROWS - new_placed.height, new_placed.y))

        self._placed = [pl for pl in self._placed if pl.instance_id != instance_id]
        w = self._widgets.pop(instance_id, None)
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()

        self._placed.append(new_placed)
        self._spawn_widget(new_placed)
        self.elementsChanged.emit()

    def _spawn_widget(self, placed: PlacedElement) -> None:
        w = OsdElementWidget(placed, self.telemetry, self, draggable=True)
        w.removed.connect(lambda iid=placed.instance_id: self._remove_element(iid))
        w.moved.connect(self._on_element_moved)
        w.editRequested.connect(
            lambda iid=placed.instance_id: self.editRequested.emit(iid)
        )
        self._widgets[placed.instance_id] = w
        self._update_widget_geometry(placed)
        w.show()

    def find_placed(self, instance_id: str) -> Optional[PlacedElement]:
        for pl in self._placed:
            if pl.instance_id == instance_id:
                return pl
        return None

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
            w.hide()  # avoid flashing as a top-level window during teardown
            w.setParent(None)
            w.deleteLater()
        self.elementsChanged.emit()

    def _update_widget_geometry(self, placed: PlacedElement) -> None:
        w = self._widgets.get(placed.instance_id)
        if w is None:
            return
        cw, ch = self.cell_size()
        r = self.video_rect()
        x = int(r.x() + placed.x * cw)
        y = int(r.y() + placed.y * ch)
        ww = int(placed.width * cw)
        hh = int(placed.height * ch)
        w.setGeometry(x, y, ww, hh)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        for pl in self._placed:
            self._update_widget_geometry(pl)

    def set_placed(self, placed: List[PlacedElement]) -> None:
        for iid in list(self._widgets.keys()):
            w = self._widgets.pop(iid)
            w.hide()  # avoid flashing as a top-level window during teardown
            w.setParent(None)
            w.deleteLater()
        self._placed = []
        for pl in placed:
            self._placed.append(pl)
            self._spawn_widget(pl)
        self.elementsChanged.emit()

    def placed_elements(self) -> List[PlacedElement]:
        return list(self._placed)

    def refresh_values(self) -> None:
        for w in self._widgets.values():
            w.refresh()

