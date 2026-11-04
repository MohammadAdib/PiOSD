import uuid
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..osd.registry import (
    BUILTIN_ICON_NAMES,
    BUILTIN_ICON_PREFIX,
    ElementRegistry,
    PlacedElement,
    builtin_icon_path,
    resolve_icon_path,
)
from ..script_runner import DEFAULT_SCRIPT, ScriptRunner
from ..telemetry import TelemetryStore
from . import theme
from .osd_widget import TITLE_PCT_OF_CELL, VALUE_PCT_OF_CELL, _tinted_pixmap


SCRIPT_PRESET_ID = "__script__"


# Canvas cells get their aspect from the chosen video aspect ratio:
#   16:9 video over 40x30 grid -> cell is 16/40 : 9/30 (wider than tall).
#   4:3 video over 40x30 grid -> cell is 4/40 : 3/30 (square).
# Preserve the same per-cell aspect in the preview so the element looks the
# same shape it'll have on the real canvas.
ELEMENT_BORDER_CELLS = 1   # padding cells around the element on each side


def _cell_aspect_terms(aspect_ratio: str) -> tuple:
    """Return (cell_w, cell_h) per-cell aspect terms for the given video AR."""
    if aspect_ratio == "4:3":
        return 4.0 / 40.0, 3.0 / 30.0
    return 16.0 / 40.0, 9.0 / 30.0


class ElementPreviewPane(QFrame):
    """Right pane of the Add/Edit dialog. Shows a tight grid around the
    element — (width+2) × (height+2) cells, so there's a one-cell border
    of empty grid on every side. The element itself paints with the same
    rounded-rect dashed-accent backdrop as the editor on Screen A.
    """

    def __init__(self, telemetry: TelemetryStore,
                 aspect_ratio: str = "16:9", parent=None) -> None:
        super().__init__(parent)
        self.telemetry = telemetry
        self._aspect_ratio = aspect_ratio
        self.setStyleSheet(f"background:{theme.CANVAS_BG};")
        self.setMinimumSize(420, 240)

        # Floating children positioned manually in _relayout_element.
        self.icon_label = QLabel(self)
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.icon_label.setStyleSheet("background:transparent;")

        self.title_label = QLabel(self)
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet("color:white; background:transparent;")

        self.value_label = QLabel("--", self)
        self.value_label.setAlignment(Qt.AlignCenter)
        self.value_label.setTextFormat(Qt.RichText)
        self.value_label.setStyleSheet("background:transparent;")

        self._placed: Optional[PlacedElement] = None
        self._raw_icon: Optional[QPixmap] = None
        self._title_px = 8
        self._value_px = 11

        # Script-mode state (populated when the dialog is in Script preset).
        self._script_runner: Optional[ScriptRunner] = None
        self._script_values: dict = {}

    # ----- geometry --------------------------------------------------
    def _grid_dims(self):
        """Returns (cols, rows) for the focused grid: element footprint plus
        a one-cell border on every side."""
        if self._placed is None:
            return 8, 6
        return (
            self._placed.width + 2 * ELEMENT_BORDER_CELLS,
            self._placed.height + 2 * ELEMENT_BORDER_CELLS,
        )

    def _grid_rect(self) -> QRect:
        """Largest rect inside the widget that matches the focused grid's
        aspect ratio (cells stay the same shape as canvas cells)."""
        w = max(1, self.width())
        h = max(1, self.height())
        cols, rows = self._grid_dims()
        cw, ch = _cell_aspect_terms(self._aspect_ratio)
        target_ar = (cols * cw) / max(1e-6, rows * ch)
        if w / h > target_ar:
            new_w = int(h * target_ar)
            return QRect((w - new_w) // 2, 0, new_w, h)
        new_h = int(w / target_ar)
        return QRect(0, (h - new_h) // 2, w, new_h)

    def _cell_size(self):
        r = self._grid_rect()
        cols, rows = self._grid_dims()
        return r.width() / cols, r.height() / rows

    def _element_rect(self) -> QRect:
        """Pixel rect for the element itself, offset by the 1-cell padding."""
        r = self._grid_rect()
        cw, ch = self._cell_size()
        ex = int(r.x() + ELEMENT_BORDER_CELLS * cw)
        ey = int(r.y() + ELEMENT_BORDER_CELLS * ch)
        ew = int((self._placed.width if self._placed else 6) * cw)
        eh = int((self._placed.height if self._placed else 4) * ch)
        return QRect(ex, ey, ew, eh)

    # ----- public ----------------------------------------------------
    def set_placed(self, placed: PlacedElement) -> None:
        # If only the icon string changed, refresh the cached raw pixmap.
        prior_icon = self._placed.icon if self._placed is not None else None
        prior_script = self._placed.script if self._placed is not None else None
        self._placed = placed

        if placed.script:
            # Script mode: hide all the floating labels, recompile if the
            # source changed, and pre-fetch the requested telemetry values.
            self.title_label.hide()
            self.icon_label.hide()
            self.value_label.hide()
            if placed.script != prior_script or self._script_runner is None:
                self._script_runner = ScriptRunner(placed.script)
            self._script_values = {
                f: self.telemetry.get(f, None)
                for f in (self._script_runner.fields() if self._script_runner else [])
            }
            self.update()
            return

        # Regular (non-script) mode.
        self._script_runner = None
        self._script_values = {}
        if placed.icon != prior_icon or self._raw_icon is None:
            self._raw_icon = None
            ip = resolve_icon_path(placed.icon)
            if ip is not None:
                pm = QPixmap(str(ip))
                if not pm.isNull():
                    self._raw_icon = pm
        self.title_label.setText(placed.name)
        self._refresh_value_text()
        self._relayout_element()
        self.update()

    def refresh_value(self) -> None:
        """Re-read the telemetry value without rebuilding fonts/positions."""
        if self._placed is None:
            return
        if self._script_runner is not None:
            self._script_values = {
                f: self.telemetry.get(f, None)
                for f in self._script_runner.fields()
            }
            self.update()
            return
        self._refresh_value_text()

    def _refresh_value_text(self) -> None:
        if self._placed is None:
            return
        val = self.telemetry.get(self._placed.field, None)
        value_str = "--" if val is None else self._placed.render(val)
        self.value_label.setText(self._build_value_html(value_str))

    def _build_value_html(self, value_str: str) -> str:
        if self._placed is None:
            return value_str
        value_color = self._placed.color or "white"
        unit = (self._placed.unit or "").strip()
        unit_html = ""
        if unit:
            # Thin space (U+2009) between value and unit for a tighter gap.
            unit_html = (
                f' <span style="font-size:{self._title_px}px;'
                f'color:{value_color};font-weight:400;">{unit}</span>'
            )
        return (
            f'<span style="font-size:{self._value_px}px;'
            f'color:{value_color};font-weight:800;">{value_str}</span>'
            + unit_html
        )

    def _relayout_element(self) -> None:
        if self._placed is None:
            return
        from PySide6.QtGui import QFontMetrics

        er = self._element_rect()
        # Same 4px / 2px content margins the editor element uses.
        inner = er.adjusted(4, 2, -4, -2)

        show_title = bool(self._placed.name.strip())
        self.title_label.setVisible(show_title)

        align_map = {
            "left": Qt.AlignLeft | Qt.AlignVCenter,
            "center": Qt.AlignCenter,
            "right": Qt.AlignRight | Qt.AlignVCenter,
        }
        align = align_map.get(self._placed.alignment, Qt.AlignCenter)
        self.title_label.setAlignment(align)
        self.value_label.setAlignment(align)

        value_color = self._placed.color or "white"
        self.title_label.setStyleSheet(
            f"color:{value_color}; background:transparent;"
        )
        self.value_label.setStyleSheet("background:transparent;")

        # Font size is a percent of one preview cell's pixel height — same
        # contract as OsdElementWidget, just using this pane's cells.
        _cw, ch = self._cell_size()
        scale = max(0.5, min(2.0, self._placed.scale))
        self._title_px = max(7, int(ch * TITLE_PCT_OF_CELL * scale))
        self._value_px = max(8, int(ch * VALUE_PCT_OF_CELL * scale))
        tf = QFont()
        tf.setPixelSize(self._title_px)
        self.title_label.setFont(tf)
        vf = QFont()
        vf.setPixelSize(self._value_px)
        vf.setBold(True)
        self.value_label.setFont(vf)

        # Re-render the value HTML with the new font sizes.
        self._refresh_value_text()

        # Compute icon size (sized to the value font).
        iw = ih = 0
        if self._raw_icon is not None and not self._raw_icon.isNull():
            target = max(12, int(self._value_px * 1.25))
            scaled = self._raw_icon.scaled(
                target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            tinted = _tinted_pixmap(scaled, value_color)
            self.icon_label.setPixmap(tinted)
            iw = tinted.width()
            ih = tinted.height()
            self.icon_label.show()
        else:
            self.icon_label.hide()

        # Tight content heights from font metrics so the title and body sit
        # right next to each other, then centre the [title][body] group
        # vertically inside the inner rect.
        title_metrics_h = QFontMetrics(tf).height() if show_title else 0
        value_metrics_h = QFontMetrics(vf).height()
        body_h = max(value_metrics_h, ih)
        v_gap = -2 if show_title else 0  # tight gap between title and body
        group_h = title_metrics_h + v_gap + body_h
        group_y = inner.y() + (inner.height() - group_h) // 2

        title_y = group_y
        body_top = title_y + title_metrics_h + v_gap

        if show_title:
            self.title_label.setGeometry(inner.x(), title_y, inner.width(), title_metrics_h)

        # Natural width of the rich-text value (value + optional unit).
        self.value_label.adjustSize()
        vw = self.value_label.sizeHint().width()
        gap = 4 if iw > 0 else 0
        group_w = iw + gap + vw

        if self._placed.alignment == "left":
            group_x = inner.x()
        elif self._placed.alignment == "right":
            group_x = inner.right() - group_w
        else:
            group_x = inner.x() + (inner.width() - group_w) // 2

        if iw > 0:
            icon_y = body_top + (body_h - ih) // 2
            self.icon_label.setGeometry(group_x, icon_y, iw, ih)
        self.value_label.setGeometry(group_x + iw + gap, body_top, vw, body_h)

    # ----- painting --------------------------------------------------
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.CANVAS_BG))
        r = self._grid_rect()
        cols, rows = self._grid_dims()
        cw, ch = self._cell_size()

        # Grid (major every 5 cells from canvas anchor — the major lines fall
        # on the element edges since the padding is 1 cell).
        for c in range(1, cols):
            x = int(r.x() + c * cw)
            rgba = (
                theme.GRID_MAJOR_RGBA
                if c == ELEMENT_BORDER_CELLS or c == cols - ELEMENT_BORDER_CELLS
                else theme.GRID_MINOR_RGBA
            )
            p.setPen(QPen(QColor(*rgba), 1))
            p.drawLine(x, r.top(), x, r.bottom())
        for ro in range(1, rows):
            y = int(r.y() + ro * ch)
            rgba = (
                theme.GRID_MAJOR_RGBA
                if ro == ELEMENT_BORDER_CELLS or ro == rows - ELEMENT_BORDER_CELLS
                else theme.GRID_MINOR_RGBA
            )
            p.setPen(QPen(QColor(*rgba), 1))
            p.drawLine(r.left(), y, r.right(), y)

        # Outer grid border
        p.setPen(QPen(QColor(*theme.VIDEO_BORDER_RGBA), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r.adjusted(0, 0, -1, -1))

        # Element backdrop: same look as the editor widget on Screen A —
        # semi-transparent dark fill + dashed accent border, rounded corners.
        if self._placed is not None:
            er = self._element_rect()
            radius = 3
            p.setBrush(QColor(0, 0, 0, 110))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(er, radius, radius)
            dash = QColor(theme.ACCENT)
            dash.setAlpha(130)
            dash_pen = QPen(dash, 1)
            dash_pen.setStyle(Qt.DashLine)
            p.setBrush(Qt.NoBrush)
            p.setPen(dash_pen)
            p.drawRoundedRect(er.adjusted(0, 0, -1, -1), radius, radius)

            # Script mode: run the user's render() inside the element rect.
            if self._script_runner is not None:
                p.save()
                p.setClipRect(er)
                p.translate(er.x(), er.y())
                err = self._script_runner.render(
                    p, er.width(), er.height(), self._script_values
                )
                p.restore()
                if err is not None:
                    p.setPen(QColor("#FF5A5F"))
                    f = QFont()
                    f.setPixelSize(11)
                    p.setFont(f)
                    p.drawText(
                        er.adjusted(4, 2, -4, -2),
                        Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap,
                        err,
                    )

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._relayout_element()


class CustomElementDialog(QDialog):
    """Add or Edit an OSD element. Same dialog, ``placed=None`` → Add mode,
    ``placed=existing`` → Edit mode. Title says "Add" or "Edit" accordingly.

    Two panes: form on the left (with every type-like *and* style attribute),
    grid-backed live preview on the right.
    """

    def __init__(
        self,
        registry: ElementRegistry,
        telemetry: TelemetryStore,
        placed: Optional[PlacedElement] = None,
        aspect_ratio: str = "16:9",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.registry = registry
        self.telemetry = telemetry
        self._aspect_ratio = aspect_ratio
        self._is_edit = placed is not None
        self._existing_iid = placed.instance_id if placed else None
        self.setWindowTitle("Edit OSD Element" if self._is_edit else "Add OSD Element")
        self.setModal(True)
        self.resize(860, 520)

        outer = QVBoxLayout(self)
        body = QHBoxLayout()

        # ----- left: form -------------------------------------------------
        form_widget = QWidget(self)
        form = QFormLayout(form_widget)

        # Preset combo only appears in Add mode; in Edit mode the user already
        # has a concrete element they're modifying.
        self.preset: Optional[QComboBox] = None
        if not self._is_edit:
            self.preset = QComboBox()
            self.preset.addItem("(blank)", None)
            for et in registry.all():
                self.preset.addItem(et.name, et.type_id)
            self.preset.insertSeparator(self.preset.count())
            self.preset.addItem("Script…", SCRIPT_PRESET_ID)
            form.addRow("Preset:", self.preset)

        self.name = QLineEdit("My Element")

        # Field combo: editable + substring-search completer over every
        # known telemetry field (curated + whatever the FC has emitted).
        self.field = QComboBox()
        self.field.setEditable(True)
        self.field.setInsertPolicy(QComboBox.NoInsert)
        self.field.setMaxVisibleItems(15)
        field_list = telemetry.field_names()
        self.field.addItems(field_list)
        completer = QCompleter(field_list, self.field)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.field.setCompleter(completer)

        self.fmt = QLineEdit("{value:.2f}")
        self.unit = QLineEdit("")

        self.width = QSpinBox()
        self.width.setRange(2, 40)
        self.width.setValue(4)
        self.height = QSpinBox()
        self.height.setRange(2, 30)
        self.height.setValue(3)

        # Style fields
        self._color: Optional[str] = None
        color_row = QHBoxLayout()
        color_row.setContentsMargins(0, 0, 0, 0)
        self.color_swatch = QLabel()
        self.color_swatch.setFixedSize(28, 18)
        self.color_swatch.setStyleSheet(theme.color_swatch_qss("white"))
        self.color_choose = QPushButton("Choose…")
        self.color_choose.clicked.connect(self._pick_color)
        self.color_reset = QPushButton("Reset")
        self.color_reset.clicked.connect(self._reset_color)
        color_row.addWidget(self.color_swatch)
        color_row.addWidget(self.color_choose)
        color_row.addWidget(self.color_reset)
        color_row.addStretch(1)
        color_widget = QWidget()
        color_widget.setLayout(color_row)

        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.5, 2.0)
        self.scale.setSingleStep(0.1)
        self.scale.setDecimals(2)
        self.scale.setValue(1.0)

        self.alignment = QComboBox()
        self.alignment.addItems(["left", "center", "right"])
        self.alignment.setCurrentText("center")

        # Icon picker: combo lists "(none)" + every built-in (with thumbnail).
        # Browse button appends a custom-file entry and selects it.
        self.icon_combo = QComboBox()
        self.icon_combo.addItem("(none)", None)
        for name in BUILTIN_ICON_NAMES:
            ip = builtin_icon_path(name)
            if ip is None:
                continue
            self.icon_combo.addItem(
                QIcon(str(ip)),
                name.replace("_", " ").title(),
                f"{BUILTIN_ICON_PREFIX}{name}",
            )
        self.icon_browse = QPushButton("Browse…")
        self.icon_browse.clicked.connect(self._browse_icon)
        icon_row = QHBoxLayout()
        icon_row.setContentsMargins(0, 0, 0, 0)
        icon_row.addWidget(self.icon_combo, 1)
        icon_row.addWidget(self.icon_browse)
        icon_widget = QWidget()
        icon_widget.setLayout(icon_row)

        form.addRow("Title:", self.name)
        form.addRow("Field:", self.field)
        form.addRow("Format ({value}):", self.fmt)
        form.addRow("Unit:", self.unit)
        form.addRow("Width (cells):", self.width)
        form.addRow("Height (cells):", self.height)
        form.addRow("Icon:", icon_widget)
        form.addRow("Color:", color_widget)
        form.addRow("Font scale:", self.scale)
        form.addRow("Alignment:", self.alignment)

        # Script editor (only visible when "Script" preset is selected, or
        # when editing an existing script element). Width/Height stay visible
        # alongside; everything else hides.
        self._script_widget = QWidget()
        script_layout = QVBoxLayout(self._script_widget)
        script_layout.setContentsMargins(0, 0, 0, 0)
        script_layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        load_btn = QPushButton("Load from file…")
        load_btn.clicked.connect(self._load_script_file)
        top_row.addWidget(load_btn)
        top_row.addStretch(1)
        warn = QLabel("scripts run with full app permissions")
        warn.setStyleSheet(theme.muted_label_qss() + " font-size:10px;")
        top_row.addWidget(warn)
        script_layout.addLayout(top_row)

        self.script_edit = QPlainTextEdit()
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setPixelSize(12)
        self.script_edit.setFont(mono)
        self.script_edit.setTabChangesFocus(False)
        self.script_edit.setStyleSheet(
            f"QPlainTextEdit {{ background:{theme.CONTROL_BG};"
            f" color:{theme.TEXT_PRIMARY}; border:1px solid {theme.BORDER};"
            f" border-radius:3px; padding:4px; }}"
        )
        self.script_edit.setPlainText(DEFAULT_SCRIPT)
        script_layout.addWidget(self.script_edit, 1)

        self.script_status = QLabel("")
        self.script_status.setWordWrap(True)
        self.script_status.setStyleSheet(theme.muted_label_qss() + " font-size:10px;")
        script_layout.addWidget(self.script_status)

        form.addRow("Script:", self._script_widget)

        # Row visibility map: True when in script mode, False otherwise.
        self._regular_rows = [
            self.name, self.field, self.fmt, self.unit,
            icon_widget, color_widget, self.scale, self.alignment,
        ]
        self._form = form
        self._script_mode = False
        self._set_script_mode(False)

        # Debounce textChanged → preview so a fast typist doesn't recompile
        # the script on every keystroke. Single shared timer.
        self._script_debounce = QTimer(self)
        self._script_debounce.setSingleShot(True)
        self._script_debounce.setInterval(150)
        self._script_debounce.timeout.connect(self._refresh_preview)
        self.script_edit.textChanged.connect(self._script_debounce.start)

        body.addWidget(form_widget, 1)

        # ----- right: live preview ---------------------------------------
        right_widget = QWidget(self)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        preview_label = QLabel("Preview")
        preview_label.setStyleSheet(theme.muted_label_qss())
        right_layout.addWidget(preview_label)

        self.preview = ElementPreviewPane(telemetry, self._aspect_ratio, right_widget)
        right_layout.addWidget(self.preview, 1)

        body.addWidget(right_widget, 1)
        outer.addLayout(body, 1)

        # ----- buttons ---------------------------------------------------
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        # ----- wire form → preview ---------------------------------------
        if self.preset is not None:
            self.preset.currentIndexChanged.connect(self._apply_preset)
        for sig in (
            self.name.textChanged,
            self.field.currentTextChanged,
            self.fmt.textChanged,
            self.unit.textChanged,
            self.width.valueChanged,
            self.height.valueChanged,
            self.scale.valueChanged,
            self.alignment.currentTextChanged,
            self.icon_combo.currentIndexChanged,
        ):
            sig.connect(self._refresh_preview)

        # Initial population.
        if self._is_edit:
            self._load_from_placed(placed)
        elif self.preset is not None and self.preset.count() > 1:
            # Start with the first built-in preset so the dialog opens with a
            # meaningful form + preview.
            self.preset.setCurrentIndex(1)
        else:
            self._refresh_preview()

    # ----- color picker ----------------------------------------------
    def _pick_color(self) -> None:
        start = QColor(self._color or "white")
        chosen = QColorDialog.getColor(start, self, "Pick text color")
        if chosen.isValid():
            self._color = chosen.name()
            self.color_swatch.setStyleSheet(theme.color_swatch_qss(self._color))
            self._refresh_preview()

    def _reset_color(self) -> None:
        self._color = None
        self.color_swatch.setStyleSheet(theme.color_swatch_qss("white"))
        self._refresh_preview()

    # ----- icon picker -----------------------------------------------
    def _icon_filter(self) -> str:
        return "Image files (*.png *.jpg *.jpeg *.bmp *.svg *.webp);;All files (*.*)"

    def _browse_icon(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Choose icon", "", self._icon_filter()
        )
        if not path_str:
            return
        # Replace any previously-appended custom-file entry so the combo
        # doesn't accumulate duplicates after multiple browses.
        for i in reversed(range(self.icon_combo.count())):
            data = self.icon_combo.itemData(i)
            if isinstance(data, str) and not data.startswith(BUILTIN_ICON_PREFIX):
                self.icon_combo.removeItem(i)
        path = Path(path_str)
        pm = QPixmap(str(path))
        icon = QIcon(pm) if not pm.isNull() else QIcon()
        self.icon_combo.addItem(icon, path.name, str(path))
        self.icon_combo.setCurrentIndex(self.icon_combo.count() - 1)

    def _set_icon_in_combo(self, icon_id: Optional[str]) -> None:
        """Select the combo entry matching ``icon_id``, appending a custom-file
        entry if it points at a file outside the built-in catalog."""
        if not icon_id:
            self.icon_combo.setCurrentIndex(0)
            return
        # Try to find an existing matching entry.
        for i in range(self.icon_combo.count()):
            if self.icon_combo.itemData(i) == icon_id:
                self.icon_combo.setCurrentIndex(i)
                return
        # Custom-file path that isn't in the combo yet.
        if not icon_id.startswith(BUILTIN_ICON_PREFIX):
            path = Path(icon_id)
            pm = QPixmap(str(path))
            icon = QIcon(pm) if not pm.isNull() else QIcon()
            self.icon_combo.addItem(icon, path.name, icon_id)
            self.icon_combo.setCurrentIndex(self.icon_combo.count() - 1)
        else:
            # Built-in name we don't have any more — fall back to (none).
            self.icon_combo.setCurrentIndex(0)

    # ----- mode toggle (regular vs script) ---------------------------
    def _set_row_visible(self, field_widget: QWidget, visible: bool) -> None:
        label = self._form.labelForField(field_widget)
        if label is not None:
            label.setVisible(visible)
        field_widget.setVisible(visible)

    def _set_script_mode(self, on: bool) -> None:
        """Show the script editor + Width/Height; hide every other row (or
        vice versa). Width/Height stay visible in both modes."""
        self._script_mode = on
        for w in self._regular_rows:
            self._set_row_visible(w, not on)
        self._set_row_visible(self._script_widget, on)

    def _load_script_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Load script", "", "Python (*.py);;All files (*.*)"
        )
        if not path_str:
            return
        try:
            text = Path(path_str).read_text(encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "Load failed",
                                f"Couldn't read script:\n\n{exc}")
            return
        self.script_edit.setPlainText(text)

    # ----- preset application ----------------------------------------
    def _apply_preset(self, idx: int) -> None:
        if self.preset is None:
            return
        type_id = self.preset.itemData(idx)
        if type_id == SCRIPT_PRESET_ID:
            self._set_script_mode(True)
            if not self.script_edit.toPlainText().strip():
                self.script_edit.setPlainText(DEFAULT_SCRIPT)
            self._refresh_preview()
            return
        if type_id is None:
            self._set_script_mode(False)
            self._refresh_preview()
            return
        et = self.registry.get(type_id)
        if et is None:
            return
        # Scripted preset (e.g., Artificial Horizon): flip into script mode,
        # load the bundled source, and respect its default footprint.
        if et.script:
            self._set_script_mode(True)
            self.script_edit.blockSignals(True)
            try:
                self.script_edit.setPlainText(et.script)
            finally:
                self.script_edit.blockSignals(False)
            self.width.blockSignals(True)
            self.height.blockSignals(True)
            try:
                self.width.setValue(et.width)
                self.height.setValue(et.height)
            finally:
                self.width.blockSignals(False)
                self.height.blockSignals(False)
            self._refresh_preview()
            return
        self._set_script_mode(False)
        widgets = (self.name, self.field, self.fmt, self.unit,
                   self.width, self.height, self.icon_combo)
        for w in widgets:
            w.blockSignals(True)
        try:
            self.name.setText(et.name)
            i = self.field.findText(et.field)
            if i >= 0:
                self.field.setCurrentIndex(i)
            else:
                self.field.setEditText(et.field)
            self.fmt.setText(et.fmt)
            self.unit.setText(et.unit)
            self.width.setValue(et.width)
            self.height.setValue(et.height)
            self._set_icon_in_combo(et.icon)
        finally:
            for w in widgets:
                w.blockSignals(False)
        self._refresh_preview()

    # ----- edit mode: pre-populate from existing placed --------------
    def _load_from_placed(self, placed: PlacedElement) -> None:
        if placed.script:
            self._set_script_mode(True)
            self.script_edit.blockSignals(True)
            try:
                self.script_edit.setPlainText(placed.script)
            finally:
                self.script_edit.blockSignals(False)
            # Width/Height still apply in script mode.
            self.width.blockSignals(True)
            self.height.blockSignals(True)
            try:
                self.width.setValue(placed.width)
                self.height.setValue(placed.height)
            finally:
                self.width.blockSignals(False)
                self.height.blockSignals(False)
            self._refresh_preview()
            return
        widgets = (
            self.name, self.field, self.fmt, self.unit,
            self.width, self.height, self.scale, self.alignment,
            self.icon_combo,
        )
        for w in widgets:
            w.blockSignals(True)
        try:
            self.name.setText(placed.name)
            i = self.field.findText(placed.field)
            if i >= 0:
                self.field.setCurrentIndex(i)
            else:
                self.field.setEditText(placed.field)
            self.fmt.setText(placed.fmt)
            self.unit.setText(placed.unit)
            self.width.setValue(placed.width)
            self.height.setValue(placed.height)
            self.scale.setValue(placed.scale)
            idx = self.alignment.findText(placed.alignment)
            if idx >= 0:
                self.alignment.setCurrentIndex(idx)
            self._set_icon_in_combo(placed.icon)
        finally:
            for w in widgets:
                w.blockSignals(False)
        self._color = placed.color
        self.color_swatch.setStyleSheet(theme.color_swatch_qss(self._color or "white"))
        self._refresh_preview()

    # ----- preview ----------------------------------------------------
    def _refresh_preview(self) -> None:
        placed = self._build_placed("__preview__")
        self.preview.set_placed(placed)
        # Reflect compile/runtime status on the script editor's status line so
        # the user sees errors immediately as they type.
        if placed.script:
            runner = self.preview._script_runner
            if runner is None:
                self.script_status.setText("")
                self.script_status.setStyleSheet(
                    theme.muted_label_qss() + " font-size:10px;"
                )
            elif runner.error:
                self.script_status.setText(runner.error.splitlines()[0])
                self.script_status.setStyleSheet(
                    f"color:{theme.STATUS_BAD}; font-size:10px;"
                )
            else:
                fields_str = ", ".join(runner.fields()) or "(no fields)"
                self.script_status.setText(f"Script OK — fields: {fields_str}")
                self.script_status.setStyleSheet(
                    f"color:{theme.STATUS_OK}; font-size:10px;"
                )

    def _build_placed(self, instance_id: str) -> PlacedElement:
        if self._script_mode:
            return PlacedElement(
                instance_id=instance_id,
                name="",
                field="",
                fmt="",
                unit="",
                width=int(self.width.value()),
                height=int(self.height.value()),
                color=None,
                scale=1.0,
                alignment="center",
                icon=None,
                x=0,
                y=0,
                script=self.script_edit.toPlainText(),
            )
        return PlacedElement(
            instance_id=instance_id,
            # name is .strip()'d intentionally: a blank title turns into "" and
            # the renderer hides the title row.
            name=self.name.text().strip(),
            field=(self.field.currentText() or "altitude").strip(),
            fmt=self.fmt.text() or "{value:.2f}",
            unit=self.unit.text().strip(),
            width=int(self.width.value()),
            height=int(self.height.value()),
            color=self._color,
            scale=float(self.scale.value()),
            alignment=self.alignment.currentText(),
            icon=self.icon_combo.currentData(),
            x=0,
            y=0,
            script=None,
        )

    # ----- result -----------------------------------------------------
    def result_placed(self) -> PlacedElement:
        """Build the resulting PlacedElement. In Edit mode the existing
        instance_id is reused; in Add mode a fresh one is minted. Position
        is left at 0,0 — the caller fills it in (centered on click for Add,
        carried over from the old element for Edit)."""
        iid = self._existing_iid or uuid.uuid4().hex[:10]
        return self._build_placed(iid)
