#!/usr/bin/env python3
"""Generate the 14 built-in OSD element icons as 128x128 transparent PNGs.

Run from the repo root::

    python tools/generate_icons.py

Design rules:
  * Pure outline / line-art style. No big solid filled regions — the icons
    sit over live video, so we keep most of the area transparent and use
    strokes for the glyph. Small accents (filled dots, tiny arrows) are
    fine.
  * White strokes on transparent background. Runtime code tints them to the
    element's text color via Composition.SourceIn.
  * Format_ARGB32_Premultiplied so transparency round-trips cleanly through
    Qt's PNG writer.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Dict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)


SIZE = 128
STROKE_MAIN = 8
STROKE_DETAIL = 6
WHITE = QColor("white")
TRANSPARENT = QColor(0, 0, 0, 0)


def new_canvas() -> QImage:
    img = QImage(SIZE, SIZE, QImage.Format_ARGB32_Premultiplied)
    img.fill(TRANSPARENT)
    return img


def pen(width: float = STROKE_MAIN) -> QPen:
    p = QPen(WHITE, width)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def begin(img: QImage) -> QPainter:
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    return p


# ----- icons (outline-only) -----------------------------------------
def battery() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    body = QRectF(14, 42, 84, 44)
    p.drawRoundedRect(body, 6, 6)
    # cap
    p.drawRoundedRect(QRectF(100, 54, 10, 20), 3, 3)
    # 3 internal level bars (small strokes)
    p.setPen(pen(STROKE_DETAIL))
    for cx in (32, 52, 72):
        p.drawLine(int(cx), 54, int(cx), 74)
    p.end()
    return img


def lightning() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(76, 8)
    path.lineTo(34, 70)
    path.lineTo(58, 70)
    path.lineTo(50, 120)
    path.lineTo(94, 56)
    path.lineTo(70, 56)
    path.lineTo(78, 8)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return img


def battery_percent() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    body = QRectF(8, 38, 100, 52)
    p.drawRoundedRect(body, 6, 6)
    p.drawRoundedRect(QRectF(110, 52, 10, 22), 3, 3)
    # % drawn as stroked text (thin outline, not a solid fill)
    p.setPen(pen(5))
    f = QFont(); f.setPixelSize(34); f.setBold(True)
    text_path = QPainterPath()
    text_path.addText(45, 76, f, "%")
    p.drawPath(text_path)
    p.end()
    return img


def altitude() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(14, 102)
    path.lineTo(50, 38)
    path.lineTo(70, 70)
    path.lineTo(84, 56)
    path.lineTo(114, 102)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return img


def speedometer() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    arc = QRectF(14, 28, 100, 100)
    p.drawArc(arc, 0, 180 * 16)
    p.drawLine(64, 78, 96, 38)
    # small center pivot (kept as a tiny filled dot for clarity)
    p.setBrush(WHITE); p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(64, 78), 5, 5)
    p.end()
    return img


def wind() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    for ctrl in (
        ((14, 38), (50, 30), (78, 50), (114, 42)),
        ((10, 64), (50, 56), (80, 78), (108, 66)),
        ((20, 92), (50, 84), (82, 102), (114, 92)),
    ):
        pp = QPainterPath()
        pp.moveTo(*ctrl[0])
        pp.cubicTo(*ctrl[1], *ctrl[2], *ctrl[3])
        p.drawPath(pp)
    p.end()
    return img


def compass() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(64, 64), 50, 50)
    # outline pointer (closed triangle, no fill)
    path = QPainterPath()
    path.moveTo(64, 16)
    path.lineTo(50, 76)
    path.lineTo(64, 64)
    path.lineTo(78, 76)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return img


def satellite() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    p.drawLine(64, 22, 64, 106)
    p.drawLine(22, 64, 106, 64)
    # solar-panel outlines
    p.drawRect(QRectF(28, 48, 14, 32))
    p.drawRect(QRectF(86, 48, 14, 32))
    # tiny central body
    p.drawEllipse(QPointF(64, 64), 8, 8)
    p.end()
    return img


def airplane() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(64, 10)
    path.lineTo(72, 22)
    path.lineTo(72, 58)
    path.lineTo(118, 76)
    path.lineTo(118, 86)
    path.lineTo(72, 78)
    path.lineTo(72, 98)
    path.lineTo(84, 110)
    path.lineTo(84, 118)
    path.lineTo(64, 112)
    path.lineTo(44, 118)
    path.lineTo(44, 110)
    path.lineTo(56, 98)
    path.lineTo(56, 78)
    path.lineTo(10, 86)
    path.lineTo(10, 76)
    path.lineTo(56, 58)
    path.lineTo(56, 22)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return img


def lock() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    # shackle (top arc)
    p.drawArc(QRectF(38, 18, 52, 56), 0, 180 * 16)
    # vertical sides of shackle down to the body
    p.drawLine(38, 46, 38, 56)
    p.drawLine(90, 46, 90, 56)
    # body outline
    p.drawRoundedRect(QRectF(26, 56, 76, 60), 8, 8)
    # keyhole (small outline only)
    p.setPen(pen(STROKE_DETAIL))
    p.drawEllipse(QPointF(64, 80), 5, 5)
    p.drawLine(64, 83, 64, 100)
    p.end()
    return img


def signal_bars() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    for x, y, w, h in [
        (12, 92, 16, 24),
        (36, 76, 16, 40),
        (60, 60, 16, 56),
        (84, 44, 16, 72),
        (108, 28, 8, 88),
    ]:
        p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
    p.end()
    return img


def throttle() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    track = QRectF(54, 14, 20, 100)
    p.drawRoundedRect(track, 6, 6)
    # level marker as a horizontal stripe outline
    p.drawLine(54, 60, 74, 60)
    # tick marks
    p.setPen(pen(STROKE_DETAIL))
    for y in (30, 50, 70, 90, 106):
        p.drawLine(38, y, 48, y)
        p.drawLine(80, y, 90, y)
    p.end()
    return img


def roll_icon() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(64, 64), 50, 50)
    p.save()
    p.translate(64, 64)
    p.rotate(-22)
    p.drawLine(-58, 0, 58, 0)
    # wing-tick outlines (small open rectangles)
    p.drawRect(QRectF(-52, -3, 14, 6))
    p.drawRect(QRectF(38, -3, 14, 6))
    p.restore()
    p.end()
    return img


def pitch_icon() -> QImage:
    img = new_canvas()
    p = begin(img)
    p.setPen(pen()); p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(64, 64), 50, 50)
    for i, dy in enumerate([-24, 0, 24]):
        w = 22 if i != 1 else 44
        p.drawLine(64 - w, 64 + dy, 64 + w, 64 + dy)
    p.end()
    return img


ICONS: Dict[str, Callable[[], QImage]] = {
    "battery": battery,
    "lightning": lightning,
    "battery_percent": battery_percent,
    "altitude": altitude,
    "speedometer": speedometer,
    "wind": wind,
    "compass": compass,
    "satellite": satellite,
    "airplane": airplane,
    "lock": lock,
    "signal": signal_bars,
    "throttle": throttle,
    "roll": roll_icon,
    "pitch": pitch_icon,
}


def _verify_transparent(img: QImage, name: str) -> None:
    """Sanity-check: corners must be alpha=0 (no hidden background fill)."""
    for (x, y) in ((0, 0), (SIZE - 1, 0), (0, SIZE - 1), (SIZE - 1, SIZE - 1)):
        a = img.pixelColor(x, y).alpha()
        if a != 0:
            raise RuntimeError(
                f"{name}: corner ({x},{y}) has alpha={a}, expected 0"
            )


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    out_dir = Path(__file__).resolve().parent.parent / "piosd" / "icons"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, fn in ICONS.items():
        img = fn()
        _verify_transparent(img, name)
        path = out_dir / f"{name}.png"
        ok = img.save(str(path), "PNG")
        print(("wrote " if ok else "FAIL  "), path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
