from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..osd.registry import ElementStyle
from . import theme


class StyleDialog(QDialog):
    """Edit per-element style: color, font scale, alignment."""

    def __init__(self, style: Optional[ElementStyle], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Element Style")
        self.setModal(True)
        self.setMinimumWidth(320)

        current = style or ElementStyle()
        self._color: Optional[str] = current.color  # None = default white

        layout = QVBoxLayout(self)
        form = QFormLayout()

        # color
        color_row = QHBoxLayout()
        self.color_swatch = QLabel()
        self.color_swatch.setFixedSize(28, 18)
        self.color_swatch.setStyleSheet(
            theme.color_swatch_qss(self._color or "white")
        )
        self.color_btn = QPushButton("Choose…")
        self.color_btn.clicked.connect(self._pick_color)
        self.color_reset = QPushButton("Reset")
        self.color_reset.clicked.connect(self._reset_color)
        color_row.addWidget(self.color_swatch)
        color_row.addWidget(self.color_btn)
        color_row.addWidget(self.color_reset)
        color_row.addStretch(1)
        form.addRow("Color:", self._wrap(color_row))

        # scale
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.5, 2.0)
        self.scale.setSingleStep(0.1)
        self.scale.setDecimals(2)
        self.scale.setValue(current.scale)
        form.addRow("Font scale (0.5–2.0):", self.scale)

        # alignment
        self.alignment = QComboBox()
        self.alignment.addItems(["left", "center", "right"])
        idx = self.alignment.findText(current.alignment)
        self.alignment.setCurrentIndex(idx if idx >= 0 else 1)
        form.addRow("Alignment:", self.alignment)

        layout.addLayout(form)

        bb = QDialogButtonBox(
            QDialogButtonBox.RestoreDefaults
            | QDialogButtonBox.Ok
            | QDialogButtonBox.Cancel
        )
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_defaults)
        layout.addWidget(bb)

    @staticmethod
    def _wrap(inner_layout) -> object:
        from PySide6.QtWidgets import QWidget
        w = QWidget()
        w.setLayout(inner_layout)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        return w

    def _pick_color(self) -> None:
        start = QColor(self._color or "white")
        chosen = QColorDialog.getColor(start, self, "Pick text color")
        if chosen.isValid():
            self._color = chosen.name()  # "#rrggbb"
            self.color_swatch.setStyleSheet(theme.color_swatch_qss(self._color))

    def _reset_color(self) -> None:
        self._color = None
        self.color_swatch.setStyleSheet(theme.color_swatch_qss("white"))

    def _restore_defaults(self) -> None:
        self._reset_color()
        self.scale.setValue(1.0)
        self.alignment.setCurrentText("center")

    def result_style(self) -> ElementStyle:
        return ElementStyle(
            color=self._color,
            scale=float(self.scale.value()),
            alignment=self.alignment.currentText(),
        )
