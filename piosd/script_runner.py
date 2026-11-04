"""User-scriptable OSD elements.

Contract (what users author in the textbox):

    TELEMETRY_FIELDS = ["altitude", "battery_voltage"]   # optional, defaults to []

    def render(painter, width, height, values):
        # painter: QPainter already begun on the element's pixel area (0,0,w,h)
        # values: dict pre-fetched from telemetry, keyed by TELEMETRY_FIELDS
        ...

The runner pre-imports common Qt drawing symbols into the script's exec
namespace so the user doesn't need to write imports for everyday cases:

    Qt, QColor, QPen, QBrush, QFont, QFontMetrics, QPainter,
    QPainterPath, QPixmap, QImage,
    QLinearGradient, QRadialGradient, QConicalGradient,
    QRect, QRectF, QPoint, QPointF, QSize, QSizeF,
    math

Scripts run unsandboxed, with the same permissions as the host app.
"""
import math
import traceback
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)


# Symbols pre-injected into every user script's globals.
_SCRIPT_GLOBALS: Dict[str, Any] = {
    "Qt": Qt,
    "QColor": QColor,
    "QPen": QPen,
    "QBrush": QBrush,
    "QFont": QFont,
    "QFontMetrics": QFontMetrics,
    "QPainter": QPainter,
    "QPainterPath": QPainterPath,
    "QPixmap": QPixmap,
    "QImage": QImage,
    "QRect": QRect,
    "QRectF": QRectF,
    "QPoint": QPoint,
    "QPointF": QPointF,
    "QSize": QSize,
    "QSizeF": QSizeF,
    "QLinearGradient": QLinearGradient,
    "QRadialGradient": QRadialGradient,
    "QConicalGradient": QConicalGradient,
    "math": math,
}


DEFAULT_SCRIPT = '''\
# Script OSD element. Edit me.
#
# Already in scope: Qt, QColor, QPen, QBrush, QFont, QPainter, QPainterPath,
# QPixmap, QImage, QRect, QRectF, QPoint, QPointF, QSize, QSizeF, math.
# `painter` is a QPainter on a (width x height) pixel area starting at (0,0).
# `values` is a dict containing the fields you list below.

TELEMETRY_FIELDS = ["altitude"]


def render(painter, width, height, values):
    alt = values.get("altitude") or 0
    painter.setPen(QColor("white"))
    f = QFont()
    f.setPixelSize(max(12, height // 3))
    f.setBold(True)
    painter.setFont(f)
    painter.drawText(QRect(0, 0, width, height), Qt.AlignCenter, f"{alt:.1f} m")
'''


class ScriptRunner:
    """Compiles a user script once, then calls its ``render`` function on
    demand. Errors are captured and exposed via ``error`` so the UI can show
    them in place of the element output."""

    def __init__(self, source: str) -> None:
        self._source = source or ""
        self._render: Optional[Callable] = None
        self._fields: List[str] = []
        self.error: Optional[str] = None
        self._compile()

    # ----- compile / introspect --------------------------------------
    def _compile(self) -> None:
        self._render = None
        self._fields = []
        self.error = None
        src = self._source.strip()
        if not src:
            self.error = "Script is empty."
            return
        namespace: Dict[str, Any] = dict(_SCRIPT_GLOBALS)
        namespace["__builtins__"] = __builtins__
        try:
            code = compile(src, "<osd_script>", "exec")
            exec(code, namespace)
        except Exception:
            self.error = "Compile error:\n" + traceback.format_exc(limit=2)
            return
        render = namespace.get("render")
        if not callable(render):
            self.error = "Script must define `def render(painter, width, height, values)`."
            return
        fields = namespace.get("TELEMETRY_FIELDS", [])
        if not isinstance(fields, (list, tuple)):
            self.error = "TELEMETRY_FIELDS must be a list of strings."
            return
        self._render = render
        self._fields = [str(f) for f in fields]

    @property
    def source(self) -> str:
        return self._source

    def fields(self) -> List[str]:
        return list(self._fields)

    def is_ready(self) -> bool:
        return self._render is not None and self.error is None

    # ----- render ----------------------------------------------------
    def render(self, painter: QPainter, width: int, height: int,
               values: Dict[str, Any]) -> Optional[str]:
        """Call the user's render(). Returns None on success, or an error
        string the caller can paint in place of the element output."""
        if self.error is not None:
            return self.error
        if self._render is None:
            return "Script not loaded."
        try:
            self._render(painter, int(width), int(height), dict(values))
        except Exception:
            return "Runtime error:\n" + traceback.format_exc(limit=3)
        return None


# ---- bundled sample scripts -------------------------------------------------
# Each constant below is what gets loaded into the script editor when the
# matching preset is picked in the Add OSD Element dialog.

ARTIFICIAL_HORIZON_SCRIPT = '''\
# Artificial horizon (PFD / fighter-jet AHRS style).
#
# Drives off roll & pitch in degrees. ArduPilot convention is used:
#   roll  > 0  ->  right wing down  (right bank)
#   pitch > 0  ->  nose up
#
# Renders sky + ground gradients with a horizon line, a pitch ladder, a
# fixed bank scale at the top with a roll pointer, a yellow aircraft
# reticle in the centre, and a HUD-green roll/pitch readout at the bottom.

import math

TELEMETRY_FIELDS = ["roll", "pitch"]


# (degrees, half-line-length / radius, labeled)
PITCH_LINES = [
    (90, 0.05, True),  (60, 0.10, True),  (45, 0.18, True),  (30, 0.28, True),
    (25, 0.16, False), (20, 0.36, True),  (15, 0.16, False), (10, 0.45, True),
    ( 5, 0.20, False),
    ( -5, 0.20, False), (-10, 0.45, True), (-15, 0.16, False),
    (-20, 0.36, True), (-25, 0.16, False), (-30, 0.28, True),
    (-45, 0.18, True), (-60, 0.10, True),  (-90, 0.05, True),
]

# (degrees-from-vertical, major)
BANK_TICKS = [(0, True), (10, False), (20, False), (30, True),
              (45, False), (60, True)]


def _world(p, r, pitch):
    """Sky + ground gradient + horizon line, in the rolled world frame."""
    horizon_y = pitch * r * 0.022
    big = r * 4

    sky = QLinearGradient(0, -big, 0, horizon_y)
    sky.setColorAt(0.0, QColor(15, 40, 90))
    sky.setColorAt(1.0, QColor(95, 170, 225))
    p.setBrush(QBrush(sky))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(-big, -big, 2 * big, big + horizon_y))

    gnd = QLinearGradient(0, horizon_y, 0, big)
    gnd.setColorAt(0.0, QColor(178, 138, 75))
    gnd.setColorAt(1.0, QColor(58, 38, 18))
    p.setBrush(QBrush(gnd))
    p.drawRect(QRectF(-big, horizon_y, 2 * big, big - horizon_y))

    p.setPen(QPen(QColor(245, 245, 245), max(2.0, r * 0.012)))
    p.drawLine(QPointF(-big, horizon_y), QPointF(big, horizon_y))


def _pitch_ladder(p, r, pitch):
    pix = r * 0.022
    f = QFont()
    f.setPixelSize(max(8, int(r * 0.10)))
    f.setBold(True)
    fm = QFontMetrics(f)
    p.setFont(f)
    text_pen = QPen(QColor(250, 250, 250))

    for deg, half, labeled in PITCH_LINES:
        y = (pitch - deg) * pix
        if abs(y) > r * 1.05:
            continue
        hl = half * r
        major = abs(deg) % 10 == 0
        width = max(2.0, r * 0.009) if major else max(1.0, r * 0.005)
        pen = QPen(QColor(250, 250, 250), width)
        pen.setStyle(Qt.DashLine if deg < 0 else Qt.SolidLine)
        p.setPen(pen)
        p.drawLine(QPointF(-hl, y), QPointF(hl, y))
        if labeled and major and deg != 0:
            cap = r * 0.04 * (1 if deg < 0 else -1)
            p.drawLine(QPointF(-hl, y), QPointF(-hl, y + cap))
            p.drawLine(QPointF( hl, y), QPointF( hl, y + cap))
            p.setPen(text_pen)
            txt = str(abs(int(deg)))
            tw = fm.horizontalAdvance(txt)
            ty = int(y + fm.ascent() / 2.2)
            p.drawText(int(-hl - tw - 6), ty, txt)
            p.drawText(int( hl + 6),      ty, txt)


def _bank_scale(p, r):
    """Fixed bank scale arc + tick marks at the top of the instrument."""
    arc_r = r * 0.96
    rect = QRectF(-arc_r, -arc_r, 2 * arc_r, 2 * arc_r)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(235, 235, 235), max(1.5, r * 0.008)))
    p.drawArc(rect, (90 - 60) * 16, 120 * 16)

    for deg, major in BANK_TICKS:
        signs = (-1, 1) if deg != 0 else (0,)
        for sign in signs:
            a = math.radians(90 + sign * deg)
            cx = math.cos(a) * arc_r
            cy = -math.sin(a) * arc_r
            length = r * (0.10 if major else 0.05)
            ix = math.cos(a) * (arc_r - length)
            iy = -math.sin(a) * (arc_r - length)
            w = max(2.0, r * 0.011) if major else max(1.0, r * 0.006)
            p.setPen(QPen(QColor(235, 235, 235), w))
            p.drawLine(QPointF(cx, cy), QPointF(ix, iy))


def _bank_pointer(p, r, roll):
    """Triangle indicator that rotates CW with right roll."""
    p.save()
    p.rotate(roll)
    arc_r = r * 0.96
    tip = QPointF(0, -(arc_r - r * 0.13))
    base_l = QPointF(-r * 0.06, -(arc_r - r * 0.02))
    base_r = QPointF( r * 0.06, -(arc_r - r * 0.02))
    path = QPainterPath()
    path.moveTo(tip)
    path.lineTo(base_l)
    path.lineTo(base_r)
    path.closeSubpath()
    p.setBrush(QBrush(QColor("#62FFB8")))
    p.setPen(Qt.NoPen)
    p.drawPath(path)
    p.restore()


def _reticle(p, r):
    """Yellow aircraft symbol fixed in the centre."""
    pen = QPen(QColor("#FFD83A"), max(2.5, r * 0.014))
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    inner = r * 0.06
    outer = r * 0.24
    drop = r * 0.04
    p.drawLine(QPointF(-outer, 0), QPointF(-inner, 0))
    p.drawLine(QPointF( inner, 0), QPointF( outer, 0))
    p.drawLine(QPointF(-outer, 0), QPointF(-outer, drop))
    p.drawLine(QPointF( outer, 0), QPointF( outer, drop))
    p.setBrush(QBrush(QColor("#FFD83A")))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(0, 0), r * 0.02, r * 0.02)


def _readouts(p, r, roll, pitch):
    f = QFont("Consolas")
    f.setPixelSize(max(10, int(r * 0.11)))
    f.setBold(True)
    f.setStyleHint(QFont.Monospace)
    p.setFont(f)
    fm = QFontMetrics(f)
    p.setPen(QPen(QColor("#62FFB8")))
    txt = f"R {roll:+05.1f}  P {pitch:+05.1f}"
    tw = fm.horizontalAdvance(txt)
    p.drawText(int(-tw / 2), int(r * 0.92), txt)


def render(painter, width, height, values):
    roll = float(values.get("roll") or 0.0)
    pitch = float(values.get("pitch") or 0.0)
    pitch = max(-90.0, min(90.0, pitch))

    cx, cy = width / 2.0, height / 2.0
    r = min(width, height) / 2.0 - max(2.0, min(width, height) * 0.02)

    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.save()
    painter.translate(cx, cy)

    # Soft black backdrop inside the ring so the instrument has presence
    # over busy video.
    painter.setBrush(QBrush(QColor(0, 0, 0, 60)))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(QPointF(0, 0), r, r)

    # The rolling world (sky + ground + pitch ladder) is clipped to the ring.
    clip = QPainterPath()
    clip.addEllipse(QPointF(0, 0), r, r)
    painter.save()
    painter.setClipPath(clip)
    painter.save()
    # Positive (right) roll => world rotates CCW in the pilot's view.
    painter.rotate(-roll)
    _world(painter, r, pitch)
    _pitch_ladder(painter, r, pitch)
    painter.restore()
    painter.restore()

    # Bank scale is fixed; the pointer rotates with the aircraft.
    _bank_scale(painter, r)
    _bank_pointer(painter, r, roll)

    _reticle(painter, r)

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(232, 232, 232), max(2.0, r * 0.014)))
    painter.drawEllipse(QPointF(0, 0), r, r)

    _readouts(painter, r, roll, pitch)
    painter.restore()
'''

