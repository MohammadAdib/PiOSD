from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..config import DEFAULT_LAYOUT_NAME, LayoutStore, load_store, save_store
from . import theme
from .custom_element_dialog import CustomElementDialog
from .fullscreen import FullscreenOverlay
from .palette import Palette
from .status_bar import StatusBar
from .style_dialog import StyleDialog
from .video_canvas import VideoCanvas


class ConfiguratorWindow(QMainWindow):
    """Screen A: status bar on top, video preview left, OSD palette right."""

    def __init__(self, app_ctx) -> None:
        super().__init__()
        self.ctx = app_ctx
        self.setWindowTitle("PiOSD Configurator")
        self.resize(1280, 800)
        self.setStyleSheet(theme.main_window_qss())

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.status_bar = StatusBar()
        layout.addWidget(self.status_bar)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(3)
        splitter.setChildrenCollapsible(False)
        self.canvas = VideoCanvas(self.ctx.telemetry, self.ctx.registry)
        self.palette = Palette(self.ctx.registry)
        splitter.addWidget(self.canvas)
        splitter.addWidget(self.palette)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([960, 320])
        layout.addWidget(splitter, 1)

        self.store: LayoutStore = LayoutStore()

        # Wire services to UI.
        self.ctx.camera.status_changed.connect(self.status_bar.set_camera)
        self.ctx.camera.frame_ready.connect(self.canvas.set_frame)
        self.ctx.mavlink.status_changed.connect(self.status_bar.set_fc)

        # Canvas + palette signals.
        self.canvas.elementsChanged.connect(self._save)
        self.canvas.styleEditRequested.connect(self._edit_style)
        self.palette.addCustomRequested.connect(self._add_custom)
        self.palette.removeTypeRequested.connect(self._remove_custom)

        # Status-bar actions.
        self.status_bar.launch_btn.clicked.connect(self._open_fullscreen)
        self.status_bar.layout_selector.layoutSwitched.connect(self._switch_layout)
        self.status_bar.layout_selector.layoutCreated.connect(self._create_layout)
        self.status_bar.layout_selector.layoutRenamed.connect(self._rename_layout)
        self.status_bar.layout_selector.layoutDeleted.connect(self._delete_layout)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.canvas.refresh_values)
        self._refresh_timer.start(150)

        self._fullscreen: Optional[FullscreenOverlay] = None
        self._suppress_save = False
        self._load()

    # ----- persistence -----------------------------------------------
    def _save(self) -> None:
        if self._suppress_save:
            return
        try:
            self.store.layouts[self.store.active] = self.canvas.placed_elements()
            save_store(self.store, self.ctx.registry)
        except Exception:
            pass

    def _load(self) -> None:
        self.store = load_store()
        for t in self.store.custom_types:
            self.ctx.registry.add_existing(t)
        self.palette.refresh()
        self._refresh_layout_selector()
        self._render_active_layout()

    def _render_active_layout(self) -> None:
        self._suppress_save = True
        try:
            self.canvas.set_placed(self.store.active_placed())
        finally:
            self._suppress_save = False

    def _refresh_layout_selector(self) -> None:
        self.status_bar.layout_selector.set_layouts(
            self.store.names(), self.store.active
        )

    # ----- palette actions ------------------------------------------
    def _add_custom(self) -> None:
        dlg = CustomElementDialog(self.ctx.telemetry, self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.values()
        self.ctx.registry.add_custom(**vals)
        self.palette.refresh()
        self._save()

    def _remove_custom(self, type_id: str) -> None:
        self.ctx.registry.remove(type_id)
        # Strip this type from every layout, not just the active one.
        for name, items in self.store.layouts.items():
            self.store.layouts[name] = [p for p in items if p.type_id != type_id]
        self._render_active_layout()
        self.palette.refresh()
        self._save()

    # ----- style edit -----------------------------------------------
    def _edit_style(self, instance_id: str) -> None:
        placed = self.canvas.find_placed(instance_id)
        if placed is None:
            return
        dlg = StyleDialog(placed.style, self)
        if dlg.exec() != QDialog.Accepted:
            return
        new_style = dlg.result_style()
        # Treat full-default style as "no override" so JSON stays clean.
        if (
            new_style.color is None
            and abs(new_style.scale - 1.0) < 1e-6
            and new_style.alignment == "center"
        ):
            placed.style = None
        else:
            placed.style = new_style
        self.canvas.apply_style_changed(instance_id)
        # apply_style_changed already emits elementsChanged -> _save runs.

    # ----- layout management ----------------------------------------
    def _switch_layout(self, name: str) -> None:
        if name == self.store.active or name not in self.store.layouts:
            return
        # Persist current edits to the layout we are leaving.
        self.store.layouts[self.store.active] = self.canvas.placed_elements()
        self.store.active = name
        save_store(self.store, self.ctx.registry)
        self._render_active_layout()

    def _create_layout(self, name: str) -> None:
        if not name:
            return
        if name in self.store.layouts:
            QMessageBox.warning(self, "Layout exists", f"A layout named “{name}” already exists.")
            return
        # Save current first, then add empty layout and switch to it.
        self.store.layouts[self.store.active] = self.canvas.placed_elements()
        self.store.layouts[name] = []
        self.store.active = name
        save_store(self.store, self.ctx.registry)
        self._refresh_layout_selector()
        self._render_active_layout()

    def _rename_layout(self, old: str, new: str) -> None:
        if old == new or old not in self.store.layouts:
            return
        if new in self.store.layouts:
            QMessageBox.warning(self, "Layout exists", f"A layout named “{new}” already exists.")
            return
        # Preserve insertion order — rebuild dict with renamed key.
        renamed = {}
        for n, items in self.store.layouts.items():
            renamed[new if n == old else n] = items
        self.store.layouts = renamed
        if self.store.active == old:
            self.store.active = new
        save_store(self.store, self.ctx.registry)
        self._refresh_layout_selector()

    def _delete_layout(self, name: str) -> None:
        if name not in self.store.layouts:
            return
        if len(self.store.layouts) == 1:
            QMessageBox.warning(
                self, "Cannot delete", "At least one layout must exist."
            )
            return
        del self.store.layouts[name]
        if self.store.active == name:
            self.store.active = next(iter(self.store.layouts))
        save_store(self.store, self.ctx.registry)
        self._refresh_layout_selector()
        self._render_active_layout()

    # ----- fullscreen ------------------------------------------------
    def _open_fullscreen(self) -> None:
        if self._fullscreen is not None:
            return
        try:
            self.ctx.camera.frame_ready.disconnect(self.canvas.set_frame)
        except Exception:
            pass

        fs = FullscreenOverlay(self.ctx, self.canvas.placed_elements())
        fs.closed.connect(self._on_fullscreen_closed)
        self._fullscreen = fs
        self.hide()
        fs.showFullScreen()
        fs.activateWindow()
        fs.setFocus()

    def _on_fullscreen_closed(self) -> None:
        self._fullscreen = None
        try:
            self.ctx.camera.frame_ready.connect(self.canvas.set_frame)
        except Exception:
            pass
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e) -> None:  # noqa: N802
        self._refresh_timer.stop()
        super().closeEvent(e)
