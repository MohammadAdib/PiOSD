from typing import Dict, List, Optional

import cv2
import numpy as np
from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from ..osd.registry import PlacedElement
from .osd_widget import OsdElementWidget
from .video_canvas import GRID_COLS, GRID_ROWS


class FullscreenOverlay(QWidget):
    """Screen B: fullscreen camera feed with OSD elements rendered on top.
    Closes on ESC or mouse click.
    """

    closed = Signal()

    def __init__(self, app_ctx, placed: List[PlacedElement],
                 aspect_ratio: str = "16:9") -> None:
        super().__init__()
        self.ctx = app_ctx
        self.placed = list(placed)
        self.setWindowTitle("PiOSD")
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setStyleSheet("background:black;")
        self.setCursor(Qt.BlankCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

        self._aspect_ratio = 4.0 / 3.0 if aspect_ratio == "4:3" else 16.0 / 9.0
        self._frame_pix: Optional[QPixmap] = None
        self._widgets: Dict[str, OsdElementWidget] = {}

        for pl in self.placed:
            w = OsdElementWidget(pl, self.ctx.telemetry, self, draggable=False)
            self._widgets[pl.instance_id] = w
            w.show()

        try:
            self.ctx.camera.frame_ready.connect(self._on_frame)
        except Exception:
            pass

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_values)
        self._refresh_timer.start(120)

    # ----- geometry --------------------------------------------------
    def video_rect(self) -> QRect:
        w = max(1, self.width())
        h = max(1, self.height())
        ar = self._aspect_ratio
        if w / h > ar:
            new_w = int(h * ar)
            return QRect((w - new_w) // 2, 0, new_w, h)
        new_h = int(w / ar)
        return QRect(0, (h - new_h) // 2, w, new_h)

    def cell_size(self):
        r = self.video_rect()
        return r.width() / GRID_COLS, r.height() / GRID_ROWS

    # ----- camera ----------------------------------------------------
    def _on_frame(self, bgr: np.ndarray) -> None:
        try:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
            self._frame_pix = QPixmap.fromImage(img)
        except Exception:
            return
        self.update()

    def _refresh_values(self) -> None:
        for w in self._widgets.values():
            w.refresh()

    # ----- painting --------------------------------------------------
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("black"))
        r = self.video_rect()
        if self._frame_pix is not None:
            # Crop-fit so the chosen aspect ratio always fills regardless of
            # the camera's native AR.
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
            p.setPen(QColor(160, 160, 170))
            f = p.font()
            f.setPointSize(18)
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, "Waiting for camera…")

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        r = self.video_rect()
        cw, ch = self.cell_size()
        for pl in self.placed:
            w = self._widgets.get(pl.instance_id)
            if w is None:
                continue
            x = int(r.x() + pl.x * cw)
            y = int(r.y() + pl.y * ch)
            ww = int(pl.width * cw)
            hh = int(pl.height * ch)
            w.setGeometry(x, y, ww, hh)

    # ----- close on ESC or click ------------------------------------
    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self._close()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self._close()

    def closeEvent(self, e) -> None:  # noqa: N802
        try:
            self.ctx.camera.frame_ready.disconnect(self._on_frame)
        except Exception:
            pass
        self._refresh_timer.stop()
        super().closeEvent(e)

    def _close(self) -> None:
        self.closed.emit()
        self.close()
