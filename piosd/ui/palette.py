from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..osd.registry import ElementRegistry, OsdElementType
from . import theme
from .video_canvas import MIME_TYPE


class PaletteItem(QListWidgetItem):
    def __init__(self, element_type: OsdElementType) -> None:
        title = element_type.name
        if element_type.custom:
            title = f"{title}  ·  custom"
        subtitle = f"{element_type.field}  ·  {element_type.width}×{element_type.height}"
        super().__init__(f"{title}\n{subtitle}")
        self.element_type = element_type
        self.setSizeHint(QSize(0, 56))


class PaletteList(QListWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QListWidget.SingleSelection)
        self.setUniformItemSizes(True)
        self.setStyleSheet(theme.palette_list_qss())
        f = QFont()
        f.setPointSize(10)
        self.setFont(f)

    def startDrag(self, _supported_actions) -> None:  # noqa: N802
        item = self.currentItem()
        if not isinstance(item, PaletteItem):
            return
        mime = QMimeData()
        mime.setData(MIME_TYPE, item.element_type.type_id.encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)

        pix = QPixmap(180, 44)
        pix.fill(QColor(theme.HEADER_BG))
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(theme.TEXT_PRIMARY))
        f = QFont()
        f.setPointSize(10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pix.rect(), Qt.AlignCenter, item.element_type.name)
        p.end()
        drag.setPixmap(pix)
        drag.setHotSpot(pix.rect().center())
        drag.exec(Qt.CopyAction)


class Palette(QWidget):
    addCustomRequested = Signal()
    removeTypeRequested = Signal(str)

    def __init__(self, registry: ElementRegistry, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry
        self.setStyleSheet(theme.palette_widget_qss())
        self.setMinimumWidth(260)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        hdr = QWidget()
        hdr.setStyleSheet(theme.palette_header_qss())
        hdr.setFixedHeight(44)
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 6, 14, 6)
        title = QLabel("OSD Elements")
        title.setStyleSheet(theme.section_title_qss())
        hl.addWidget(title)
        hl.addStretch(1)
        self.add_btn = QPushButton("+ Custom")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setStyleSheet(theme.small_primary_button_qss())
        self.add_btn.clicked.connect(self.addCustomRequested.emit)
        hl.addWidget(self.add_btn)
        v.addWidget(hdr)

        hint = QLabel(
            "Drag onto the preview to place.\nRight-click placed elements to remove."
        )
        hint.setStyleSheet(theme.hint_qss())
        hint.setWordWrap(True)
        v.addWidget(hint)

        self.list = PaletteList()
        v.addWidget(self.list, 1)

        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)

        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        for t in self.registry.all():
            self.list.addItem(PaletteItem(t))

    def _on_context_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if not isinstance(item, PaletteItem):
            return
        if not item.element_type.custom:
            return
        menu = QMenu(self)
        delete = menu.addAction("Delete custom element")
        chosen = menu.exec(self.list.mapToGlobal(pos))
        if chosen is delete:
            self.removeTypeRequested.emit(item.element_type.type_id)
