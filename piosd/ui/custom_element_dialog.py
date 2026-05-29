from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from ..telemetry import TelemetryStore
from . import theme


class CustomElementDialog(QDialog):
    """Add a text-based custom OSD element bound to a telemetry field.

    The element renders a small title above a larger value sized to the chosen
    grid footprint (40x30 grid). Width/height are in grid cells.
    """

    def __init__(self, telemetry: TelemetryStore, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Custom OSD Element")
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        info = QLabel(
            "Create a text element bound to a telemetry field.\n"
            "Format uses Python str.format with a single {value} placeholder."
        )
        info.setStyleSheet(theme.muted_label_qss())
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()

        self.name = QLineEdit("My Element")

        self.field = QComboBox()
        self.field.setEditable(True)
        for f in telemetry.field_names():
            self.field.addItem(f)

        self.fmt = QLineEdit("{value}")
        self.unit = QLineEdit("")
        self.width = QSpinBox()
        self.width.setRange(2, 40)
        self.width.setValue(6)
        self.height = QSpinBox()
        self.height.setRange(2, 30)
        self.height.setValue(4)

        form.addRow("Title:", self.name)
        form.addRow("Telemetry field:", self.field)
        form.addRow("Format ({value}):", self.fmt)
        form.addRow("Unit (informational):", self.unit)
        form.addRow("Width (cells, 1-40):", self.width)
        form.addRow("Height (cells, 1-30):", self.height)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> dict:
        return {
            "name": (self.name.text() or "Custom").strip(),
            "field": (self.field.currentText() or "altitude").strip(),
            "fmt": self.fmt.text() or "{value}",
            "unit": self.unit.text().strip(),
            "width": int(self.width.value()),
            "height": int(self.height.value()),
        }
