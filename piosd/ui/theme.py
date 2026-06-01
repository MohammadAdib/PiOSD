"""Centralised colour palette and theme helpers for the PiOSD GUI.

All app colours live here. Other UI modules import constants or stylesheet
helpers from this module — no hex literals should appear elsewhere.
"""
from PySide6.QtGui import QColor, QPalette


# ---- Brand accent --------------------------------------------------
ACCENT          = "#12CBC4"   # primary brand
ACCENT_HOVER    = "#0EA8A2"
ACCENT_PRESSED  = "#0B7672"
ACCENT_SUBTLE   = "rgba(18, 203, 196, 46)"   # ~18% alpha
ACCENT_DASH     = "rgba(18, 203, 196, 130)"  # ~50% alpha for dashed outlines

TEXT_ON_ACCENT  = "#000000"   # pure black on the bright teal accent

# ---- Dark surfaces (pure grayscale, no blue tint) ------------------
WINDOW_BG        = "#0F0F0F"
CANVAS_BG        = "#000000"   # video area is pure black on Screen A
PANEL_BG         = "#171717"
HEADER_BG        = "#1E1E1E"
CONTROL_BG       = "#2A2A2A"
CONTROL_BG_HOVER = "#383838"
ITEM_BG_HOVER    = "#262626"

# ---- Borders / dividers --------------------------------------------
BORDER         = "#3A3A3A"
BORDER_SUBTLE  = "#2A2A2A"

# ---- Text ----------------------------------------------------------
TEXT_PRIMARY   = "#EAEAEA"
TEXT_SECONDARY = "#A8A8A8"
TEXT_MUTED     = "#777777"

# ---- Status dots ---------------------------------------------------
STATUS_OK  = "#3FCB7A"
STATUS_BAD = "#FF5A5F"

# ---- "No camera" placeholder text ----------------------------------
MOCK_LABEL_RGBA   = (170, 170, 170, 140)

# ---- Video canvas overlays -----------------------------------------
CANVAS_DIM_ALPHA   = 128                       # 50% black dim in editor
GRID_MINOR_RGBA    = (255, 255, 255, 22)
GRID_MAJOR_RGBA    = (255, 255, 255, 55)
VIDEO_BORDER_RGBA  = (255, 255, 255, 100)

# ---- OSD element (editor mode) -------------------------------------
ELEMENT_EDIT_BG    = "rgba(0,0,0,110)"
ELEMENT_EDIT_DASH  = ACCENT_DASH
ELEMENT_SHADOW_RGBA = (0, 0, 0, 200)

# ---- OSD element (Screen B overlay mode) ---------------------------
# Drop shadow on each label gives the contrast over arbitrary video without
# any visible frame occluding the feed.
ELEMENT_OVERLAY_SHADOW_BLUR  = 10
ELEMENT_OVERLAY_SHADOW_ALPHA = 255


# ===== App-level theme application ==================================
def apply_theme(app) -> None:
    """Apply a dark QPalette so Qt built-in dialogs (QMessageBox,
    QInputDialog, QColorDialog) match the rest of the app."""
    pal = QPalette()
    pal.setColor(QPalette.Window,           QColor(WINDOW_BG))
    pal.setColor(QPalette.WindowText,       QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.Base,             QColor(CONTROL_BG))
    pal.setColor(QPalette.AlternateBase,    QColor(PANEL_BG))
    pal.setColor(QPalette.ToolTipBase,      QColor(PANEL_BG))
    pal.setColor(QPalette.ToolTipText,      QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.Text,             QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.Button,           QColor(CONTROL_BG))
    pal.setColor(QPalette.ButtonText,       QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.BrightText,       QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.Link,             QColor(ACCENT))
    pal.setColor(QPalette.Highlight,        QColor(ACCENT_HOVER))
    pal.setColor(QPalette.HighlightedText,  QColor(TEXT_PRIMARY))
    pal.setColor(QPalette.PlaceholderText,  QColor(TEXT_MUTED))
    pal.setColor(QPalette.Disabled, QPalette.Text,       QColor(TEXT_MUTED))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(TEXT_MUTED))
    app.setPalette(pal)
    app.setStyleSheet(global_qss())


# ===== Stylesheet helpers ===========================================
def global_qss() -> str:
    """Applied to QApplication. Picks up things like dialogs that don't have
    their own widget-level stylesheet.

    Note: QSpinBox / QDoubleSpinBox buttons are deliberately NOT styled.
    Styling ::up-button / ::down-button replaces the default sub-control
    rendering, which hides the up/down triangles entirely. Letting Fusion
    paint them, on top of our dark QPalette, produces visible arrows that
    contrast with the field.
    """
    return (
        f"QToolTip {{ background:{PANEL_BG}; color:{TEXT_PRIMARY};"
        f" border:1px solid {BORDER}; padding:4px 6px; }}"
        f"QLineEdit {{ background:{CONTROL_BG};"
        f" color:{TEXT_PRIMARY}; border:1px solid {BORDER}; border-radius:3px;"
        f" padding:3px 6px; }}"
    )


def main_window_qss() -> str:
    return (
        f"QMainWindow {{ background:{WINDOW_BG}; }}"
        f"QSplitter::handle {{ background:{PANEL_BG}; width:3px; }}"
    )


def status_bar_qss() -> str:
    # Same flat surface as the OSD-elements panel for a unified chrome look.
    return (
        f"QWidget#statusBar {{ background:{PANEL_BG}; }}"
        f" QLabel {{ color:{TEXT_PRIMARY}; font-size:12px; }}"
    )


def brand_label_qss() -> str:
    return f"color:{TEXT_PRIMARY}; font-weight:700; font-size:14px;"


def secondary_label_qss() -> str:
    return f"color:{TEXT_SECONDARY}; font-size:11px;"


def muted_label_qss() -> str:
    return f"color:{TEXT_MUTED};"


def section_title_qss() -> str:
    return f"color:{TEXT_PRIMARY}; font-weight:700; font-size:13px;"


def hint_qss() -> str:
    return f"padding:8px 14px; color:{TEXT_SECONDARY}; font-size:11px;"


def primary_button_qss() -> str:
    return (
        f"QPushButton {{ background:{ACCENT}; color:{TEXT_ON_ACCENT};"
        f" padding:6px 16px; border:none; border-radius:4px; font-weight:700; }}"
        f"QPushButton:hover {{ background:{ACCENT_HOVER}; }}"
        f"QPushButton:pressed {{ background:{ACCENT_PRESSED}; }}"
    )


def small_primary_button_qss() -> str:
    return (
        f"QPushButton {{ background:{ACCENT}; color:{TEXT_ON_ACCENT};"
        f" padding:4px 10px; border:none; border-radius:4px; font-weight:700; }}"
        f"QPushButton:hover {{ background:{ACCENT_HOVER}; }}"
    )


def combo_qss() -> str:
    return (
        f"QComboBox {{ background:{CONTROL_BG}; color:{TEXT_PRIMARY};"
        f" padding:3px 8px; border:1px solid {BORDER}; border-radius:3px; }}"
        f"QComboBox QAbstractItemView {{ background:{PANEL_BG};"
        f" color:{TEXT_PRIMARY}; selection-background-color:{ACCENT_HOVER};"
        f" selection-color:{TEXT_PRIMARY}; }}"
    )


def checkbox_qss() -> str:
    return (
        f"QCheckBox {{ color:{TEXT_SECONDARY}; font-size:11px; spacing:6px; }}"
        f"QCheckBox::indicator {{ width:14px; height:14px;"
        f" border:1px solid {BORDER}; border-radius:3px; background:{CONTROL_BG}; }}"
        f"QCheckBox::indicator:hover {{ border-color:{ACCENT_HOVER}; }}"
        f"QCheckBox::indicator:checked {{ background:{ACCENT};"
        f" border:1px solid {ACCENT}; }}"
    )


def tool_button_qss() -> str:
    return (
        f"QToolButton {{ background:{CONTROL_BG}; color:{TEXT_PRIMARY};"
        f" padding:2px 8px; border:1px solid {BORDER}; border-radius:3px;"
        f" font-weight:700; }}"
        f"QToolButton:hover {{ background:{CONTROL_BG_HOVER}; }}"
        f"QToolButton::menu-indicator {{ image:none; }}"
    )


def palette_widget_qss() -> str:
    return f"background:{PANEL_BG}; color:{TEXT_PRIMARY};"


def palette_header_qss() -> str:
    return f"background:{PANEL_BG};"


def palette_list_qss() -> str:
    return (
        f"QListWidget {{ background:{PANEL_BG}; border:none;"
        f" color:{TEXT_PRIMARY}; padding-top:4px; }}"
        f"QListWidget::item {{ padding:8px 14px;"
        f" border-bottom:1px solid {BORDER_SUBTLE}; }}"
        f"QListWidget::item:selected {{ background:{ACCENT_HOVER};"
        f" color:{TEXT_PRIMARY}; }}"
        f"QListWidget::item:hover {{ background:{ITEM_BG_HOVER}; }}"
    )


def color_swatch_qss(color: str) -> str:
    return f"border:1px solid {BORDER}; background:{color};"


def element_editor_frame_qss() -> str:
    return (
        f"OsdElementWidget {{ background:{ELEMENT_EDIT_BG};"
        f" border:1px dashed {ELEMENT_EDIT_DASH}; border-radius:3px; }}"
    )


def element_overlay_frame_qss() -> str:
    # Frame stays transparent + borderless so it never occludes the video.
    return "OsdElementWidget { background: transparent; border: none; }"
