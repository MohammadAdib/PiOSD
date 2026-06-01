from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    DEFAULT_LAYOUT_NAME,
    LAYOUT_FILE_EXT,
    LAYOUT_FILE_FILTER,
    LayoutStore,
    load_layout_file,
    load_store,
    save_layout_file,
    save_store,
)
from . import theme
from .custom_element_dialog import CustomElementDialog
from .fullscreen import FullscreenOverlay
from .status_bar import StatusBar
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

        # Canvas fills the full area below the status bar — click an empty
        # grid cell to open the Add OSD Element dialog.
        self.canvas = VideoCanvas(self.ctx.telemetry, self.ctx.registry)
        layout.addWidget(self.canvas, 1)

        self.store: LayoutStore = LayoutStore()

        # Wire services to UI.
        self.ctx.camera.status_changed.connect(self.status_bar.set_camera)
        self.ctx.camera.frame_ready.connect(self.canvas.set_frame)
        self.ctx.mavlink.status_changed.connect(self.status_bar.set_fc)

        # Canvas signals.
        self.canvas.elementsChanged.connect(self._save)
        self.canvas.editRequested.connect(self._on_edit_requested)
        self.canvas.cellClicked.connect(self._on_cell_clicked)

        # Status-bar actions.
        self.status_bar.launch_btn.clicked.connect(self.open_fullscreen)
        self.status_bar.layout_selector.layoutSwitched.connect(self._switch_layout)
        self.status_bar.layout_selector.layoutCreated.connect(self._create_layout)
        self.status_bar.layout_selector.layoutRenamed.connect(self._rename_layout)
        self.status_bar.layout_selector.layoutDeleted.connect(self._delete_layout)
        self.status_bar.layout_selector.importRequested.connect(self._import_layout)
        self.status_bar.layout_selector.exportRequested.connect(self._export_layout)
        self.status_bar.aspect_selector.aspectChanged.connect(self._on_aspect_changed)
        self.status_bar.launch_on_startup_check.toggled.connect(
            self._on_launch_on_startup_toggled
        )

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
        # Custom types are inlined on each PlacedElement now — no registry
        # add_existing pass needed. The registry only holds built-in presets.
        self.store = load_store()
        self.canvas.set_aspect_ratio(self.store.aspect_ratio)
        self.status_bar.aspect_selector.set_current(self.store.aspect_ratio)
        check = self.status_bar.launch_on_startup_check
        check.blockSignals(True)
        check.setChecked(self.store.launch_osd_on_startup)
        check.blockSignals(False)
        self._refresh_layout_selector()
        self._render_active_layout()

    def _on_aspect_changed(self, ratio: str) -> None:
        self.store.aspect_ratio = ratio
        self.canvas.set_aspect_ratio(ratio)
        save_store(self.store, self.ctx.registry)

    def _on_launch_on_startup_toggled(self, enabled: bool) -> None:
        self.store.launch_osd_on_startup = bool(enabled)
        save_store(self.store, self.ctx.registry)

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

    # ----- click-to-add ---------------------------------------------
    def _on_cell_clicked(self, gx: int, gy: int) -> None:
        """User left-clicked the grid at (gx, gy) — open the dialog in Add
        mode and place the resulting element centred on that cell."""
        dlg = CustomElementDialog(
            self.ctx.registry, self.ctx.telemetry, placed=None,
            aspect_ratio=self.store.aspect_ratio, parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        placed = dlg.result_placed()
        # Centre the element's footprint on the clicked cell.
        placed.x = gx - placed.width // 2
        placed.y = gy - placed.height // 2
        self.canvas.add_placed(placed)
        self._save()

    def _on_edit_requested(self, instance_id: str) -> None:
        """Right-click → Edit… on a placed element — open the dialog in Edit
        mode and swap the placement in place (position is preserved)."""
        old = self.canvas.find_placed(instance_id)
        if old is None:
            return
        dlg = CustomElementDialog(
            self.ctx.registry, self.ctx.telemetry, placed=old,
            aspect_ratio=self.store.aspect_ratio, parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        new_placed = dlg.result_placed()
        self.canvas.replace_placed(instance_id, new_placed)
        self._save()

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

    # ----- .layout import / export ----------------------------------
    def _unique_layout_name(self, base: str) -> str:
        if base not in self.store.layouts:
            return base
        i = 2
        while f"{base} ({i})" in self.store.layouts:
            i += 1
        return f"{base} ({i})"

    def _import_layout(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import layout", "", LAYOUT_FILE_FILTER
        )
        if not path_str:
            return
        try:
            name, placed = load_layout_file(Path(path_str))
        except Exception as exc:
            QMessageBox.warning(
                self, "Import failed",
                f"Couldn't read this layout file.\n\n{exc}",
            )
            return
        final_name = self._unique_layout_name(name)
        # Persist the current canvas to the outgoing layout first.
        self.store.layouts[self.store.active] = self.canvas.placed_elements()
        self.store.layouts[final_name] = placed
        self.store.active = final_name
        save_store(self.store, self.ctx.registry)
        self._refresh_layout_selector()
        self._render_active_layout()

    def _export_layout(self) -> None:
        # Snapshot the canvas so unsaved edits go to the file too.
        current = self.canvas.placed_elements()
        active = self.store.active
        suggested = f"{active.replace(' ', '_')}{LAYOUT_FILE_EXT}"
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Export layout", suggested, LAYOUT_FILE_FILTER
        )
        if not path_str:
            return
        path = Path(path_str)
        if path.suffix.lower() != LAYOUT_FILE_EXT:
            path = path.with_suffix(LAYOUT_FILE_EXT)
        try:
            save_layout_file(path, active, current)
        except Exception as exc:
            QMessageBox.warning(
                self, "Export failed", f"Couldn't write the layout file.\n\n{exc}"
            )

    # ----- fullscreen ------------------------------------------------
    def open_fullscreen(self) -> None:
        """Open Screen B. Safe to call before this window has been shown — in
        that case ``_on_fullscreen_closed`` will reveal Screen A when the
        overlay exits, which is exactly the "launch on startup" behaviour."""
        if self._fullscreen is not None:
            return
        try:
            self.ctx.camera.frame_ready.disconnect(self.canvas.set_frame)
        except Exception:
            pass

        fs = FullscreenOverlay(
            self.ctx,
            self.canvas.placed_elements(),
            aspect_ratio=self.store.aspect_ratio,
        )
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
