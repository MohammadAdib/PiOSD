import os
import sys
from typing import Optional

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

try:
    from picamera2 import Picamera2  # type: ignore
    PICAMERA2_AVAILABLE = True
except Exception:  # pragma: no cover - import guard
    Picamera2 = None  # type: ignore
    PICAMERA2_AVAILABLE = False


def _is_raspberry_pi() -> bool:
    try:
        model_path = "/proc/device-tree/model"
        if not os.path.exists(model_path):
            return False
        with open(model_path, "rb") as f:
            model = f.read().decode(errors="ignore").lower()
        return "raspberry pi" in model
    except Exception:
        return False


def _opencv_backend() -> int:
    if sys.platform == "win32":
        return cv2.CAP_DSHOW
    return cv2.CAP_ANY


class CameraService(QThread):
    """Background camera capture with resilient open/reopen.

    On a Raspberry Pi with picamera2 installed, the native CSI camera is
    preferred. Otherwise the first working OpenCV index (0..3) is used. If the
    camera disappears or fails to read, the service marks itself disconnected
    and polls until something works again.
    """

    frame_ready = Signal(np.ndarray)  # BGR (uint8, HxWx3)
    status_changed = Signal(bool)

    MAX_OPENCV_INDEX = 4
    TARGET_FPS = 30
    REOPEN_BACKOFF_MS = 1500

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._running = True
        self._cap: Optional[cv2.VideoCapture] = None
        self._picam = None  # Picamera2 instance
        self._connected = False

    def stop(self) -> None:
        self._running = False
        self.wait(3000)
        self._close_all()

    def _close_all(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        if self._picam is not None:
            try:
                self._picam.stop()
            except Exception:
                pass
            try:
                self._picam.close()
            except Exception:
                pass
            self._picam = None

    # ----- backends --------------------------------------------------
    def _try_open_picamera2(self) -> bool:
        if not PICAMERA2_AVAILABLE or not _is_raspberry_pi():
            return False
        try:
            picam = Picamera2()
            cfg = picam.create_video_configuration(
                main={"size": (1280, 720), "format": "RGB888"}
            )
            picam.configure(cfg)
            picam.start()
            self._picam = picam
            return True
        except Exception:
            self._picam = None
            return False

    def _try_open_opencv(self) -> bool:
        backend = _opencv_backend()
        for idx in range(self.MAX_OPENCV_INDEX):
            try:
                cap = cv2.VideoCapture(idx, backend)
            except Exception:
                continue
            if not cap.isOpened():
                cap.release()
                continue
            ok, _ = cap.read()
            if ok:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                self._cap = cap
                return True
            cap.release()
        return False

    def _read_frame(self) -> Optional[np.ndarray]:
        if self._picam is not None:
            try:
                rgb = self._picam.capture_array("main")
                if rgb is None:
                    return None
                return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            except Exception:
                return None
        if self._cap is not None:
            ok, frame = self._cap.read()
            if not ok or frame is None:
                return None
            return frame
        return None

    def _set_connected(self, on: bool) -> None:
        if on != self._connected:
            self._connected = on
            self.status_changed.emit(on)

    def run(self) -> None:
        frame_interval_ms = max(1, int(1000 / self.TARGET_FPS))
        while self._running:
            if self._picam is None and self._cap is None:
                opened = self._try_open_picamera2() or self._try_open_opencv()
                if not opened:
                    self._set_connected(False)
                    if not self._running:
                        return
                    self.msleep(self.REOPEN_BACKOFF_MS)
                    continue
                self._set_connected(True)

            frame = self._read_frame()
            if frame is None:
                self._close_all()
                self._set_connected(False)
                self.msleep(500)
                continue
            self.frame_ready.emit(frame.copy())
            self.msleep(frame_interval_ms)
