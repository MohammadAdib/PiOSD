from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QToolButton,
    QWidget,
)

from . import theme


class StatusDot(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._connected = False
        self.setFixedSize(14, 14)

    def set_connected(self, on: bool) -> None:
        if on != self._connected:
            self._connected = on
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(theme.STATUS_OK if self._connected else theme.STATUS_BAD)
        p.setBrush(QBrush(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(Qt.NoBrush)
        p.setPen(QColor(0, 0, 0, 80))
        p.drawEllipse(1, 1, self.width() - 2, self.height() - 2)


class LayoutSelector(QWidget):
    """Dropdown + ⋮ menu for switching/creating/renaming/deleting layouts."""

    layoutSwitched = Signal(str)
    layoutCreated = Signal(str)
    importRequested = Signal()
    exportRequested = Signal()
    layoutRenamed = Signal(str, str)
    layoutDeleted = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._suppress = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        label = QLabel("Layout")
        label.setStyleSheet(theme.secondary_label_qss())
        row.addWidget(label)

        self.combo = QComboBox()
        self.combo.setMinimumWidth(140)
        self.combo.setStyleSheet(theme.combo_qss())
        self.combo.currentTextChanged.connect(self._on_combo_changed)
        row.addWidget(self.combo)

        self.menu_btn = QToolButton()
        self.menu_btn.setText("⋮")
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setStyleSheet(theme.tool_button_qss())
        menu = QMenu(self.menu_btn)
        menu.addAction("New layout…", self._on_new)
        menu.addAction("Rename current…", self._on_rename)
        menu.addAction("Delete current", self._on_delete)
        menu.addSeparator()
        menu.addAction("Import .layout…", self.importRequested.emit)
        menu.addAction("Export current as .layout…", self.exportRequested.emit)
        self.menu_btn.setMenu(menu)
        row.addWidget(self.menu_btn)

    def set_layouts(self, names: List[str], active: str) -> None:
        self._suppress = True
        self.combo.clear()
        self.combo.addItems(names)
        idx = self.combo.findText(active)
        if idx >= 0:
            self.combo.setCurrentIndex(idx)
        self._suppress = False

    def current(self) -> str:
        return self.combo.currentText()

    def _on_combo_changed(self, name: str) -> None:
        if self._suppress or not name:
            return
        self.layoutSwitched.emit(name)

    def _on_new(self) -> None:
        name, ok = QInputDialog.getText(self, "New layout", "Layout name:")
        name = name.strip()
        if ok and name:
            self.layoutCreated.emit(name)

    def _on_rename(self) -> None:
        old = self.current()
        if not old:
            return
        new, ok = QInputDialog.getText(self, "Rename layout", "New name:", text=old)
        new = new.strip()
        if ok and new and new != old:
            self.layoutRenamed.emit(old, new)

    def _on_delete(self) -> None:
        name = self.current()
        if not name:
            return
        reply = QMessageBox.question(
            self,
            "Delete layout",
            f"Delete layout “{name}”?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.layoutDeleted.emit(name)


class AspectRatioSelector(QWidget):
    """Tiny combobox for switching the video area between 16:9 and 4:3."""

    aspectChanged = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._suppress = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        label = QLabel("AR")
        label.setStyleSheet(theme.secondary_label_qss())
        row.addWidget(label)

        self.combo = QComboBox()
        self.combo.addItems(["16:9", "4:3"])
        self.combo.setStyleSheet(theme.combo_qss())
        self.combo.currentTextChanged.connect(self._on_changed)
        row.addWidget(self.combo)

    def set_current(self, ratio: str) -> None:
        self._suppress = True
        try:
            idx = self.combo.findText(ratio)
            if idx >= 0:
                self.combo.setCurrentIndex(idx)
        finally:
            self._suppress = False

    def current(self) -> str:
        return self.combo.currentText()

    def _on_changed(self, ratio: str) -> None:
        if self._suppress or not ratio:
            return
        self.aspectChanged.emit(ratio)


class StatusBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statusBar")
        self.setStyleSheet(theme.status_bar_qss())
        self.setFixedHeight(46)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 6, 14, 6)
        layout.setSpacing(8)

        self.brand = QLabel("PiOSD")
        self.brand.setStyleSheet(theme.brand_label_qss())
        layout.addWidget(self.brand)
        layout.addSpacing(16)

        self.camera_dot = StatusDot()
        self.camera_label = QLabel("Camera: not found")
        layout.addWidget(self.camera_dot)
        layout.addWidget(self.camera_label)
        layout.addSpacing(18)

        self.fc_dot = StatusDot()
        self.fc_label = QLabel("Mavlink: not found")
        layout.addWidget(self.fc_dot)
        layout.addWidget(self.fc_label)
        layout.addStretch(1)

        self.aspect_selector = AspectRatioSelector()
        layout.addWidget(self.aspect_selector)
        layout.addSpacing(12)

        self.layout_selector = LayoutSelector()
        layout.addWidget(self.layout_selector)
        layout.addSpacing(8)

        self.launch_on_startup_check = QCheckBox("Launch on startup")
        self.launch_on_startup_check.setCursor(Qt.PointingHandCursor)
        self.launch_on_startup_check.setStyleSheet(theme.checkbox_qss())
        self.launch_on_startup_check.setToolTip(
            "Start the app directly in the OSD overlay on next launch"
        )
        layout.addWidget(self.launch_on_startup_check)
        layout.addSpacing(8)

        self.launch_btn = QPushButton("Launch OSD")
        self.launch_btn.setCursor(Qt.PointingHandCursor)
        self.launch_btn.setStyleSheet(theme.primary_button_qss())
        layout.addWidget(self.launch_btn)

    def set_camera(self, on: bool) -> None:
        self.camera_dot.set_connected(on)
        self.camera_label.setText("Camera: connected" if on else "Camera: not found")

    def set_fc(self, on: bool) -> None:
        self.fc_dot.set_connected(on)
        self.fc_label.setText("Mavlink: connected" if on else "Mavlink: not found")
