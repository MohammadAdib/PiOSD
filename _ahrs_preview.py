import sys
from PySide6.QtGui import QImage, QPainter, QColor, QGuiApplication
from piosd.script_runner import ARTIFICIAL_HORIZON_SCRIPT, ScriptRunner

app = QGuiApplication(sys.argv)

r = ScriptRunner(ARTIFICIAL_HORIZON_SCRIPT)
W = H = 400
cells = [(0, 0), (30, 0), (-45, 10), (60, -20), (-30, 25), (90, -10)]
out = QImage(W * 3, H * 2, QImage.Format_ARGB32_Premultiplied)
out.fill(QColor(20, 20, 20))
p = QPainter(out)
for i, (roll, pitch) in enumerate(cells):
    col, row = i % 3, i // 3
    cell = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    cell.fill(QColor(0, 0, 0, 0))
    cp = QPainter(cell)
    r.render(cp, W, H, {"roll": roll, "pitch": pitch})
    cp.end()
    p.drawImage(col * W, row * H, cell)
p.end()
out.save("ahrs_preview.png")
print("ok")
