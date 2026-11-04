"""Element data model + built-in preset catalog.

Every placed element on the canvas is a fully self-contained ``PlacedElement``
— it holds its own title, field binding, format string, footprint, *and*
style. No separate "type" reference, no separate style override object. The
single Add/Edit dialog can therefore configure every aspect of an element in
one place.

``OsdElementType`` (and the ``ElementRegistry``) are kept only as a catalog
of built-in **presets** the dialog can pre-fill from.
"""
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional

from ..script_runner import ARTIFICIAL_HORIZON_SCRIPT


# ---- Icon resolution ----------------------------------------------
ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"

BUILTIN_ICON_NAMES: List[str] = [
    "battery", "lightning", "battery_percent", "altitude",
    "speedometer", "wind", "compass", "satellite", "airplane",
    "lock", "signal", "throttle", "roll", "pitch",
]

BUILTIN_ICON_PREFIX = "builtin:"


def resolve_icon_path(icon_id: Optional[str]) -> Optional[Path]:
    """Translate an element's ``icon`` value into an actual file path.

    Accepts ``"builtin:NAME"`` (resolved against piosd/icons/NAME.png) or any
    absolute filesystem path. Returns None when the icon is unset or the file
    no longer exists.
    """
    if not icon_id:
        return None
    if icon_id.startswith(BUILTIN_ICON_PREFIX):
        name = icon_id[len(BUILTIN_ICON_PREFIX):]
        path = ICONS_DIR / f"{name}.png"
        return path if path.exists() else None
    path = Path(icon_id)
    return path if path.exists() else None


def builtin_icon_path(name: str) -> Optional[Path]:
    path = ICONS_DIR / f"{name}.png"
    return path if path.exists() else None


@dataclass
class OsdElementType:
    """A built-in preset. Used by the Add dialog's "Based on" combo to
    pre-fill the form. Has no style — style is per-placement now."""

    type_id: str
    name: str
    field: str
    unit: str = ""
    fmt: str = "{value:.2f}"
    width: int = 4   # grid cells (40 cols total)
    height: int = 3  # grid cells (30 rows total)
    icon: Optional[str] = None     # "builtin:NAME" or absolute file path
    # Bundled add-on scripts: when set, picking this preset switches the dialog
    # into script mode and prefills the editor with this source. The other
    # fields above are ignored except for width/height (the default footprint).
    script: Optional[str] = None


@dataclass
class PlacedElement:
    """Self-contained placement. Combines what used to be ``OsdElementType``
    + ``ElementStyle`` + position into a single record so the editor can
    treat each placed element as the source of truth."""

    instance_id: str
    name: str
    field: str
    fmt: str = "{value:.2f}"
    unit: str = ""
    width: int = 4
    height: int = 3
    color: Optional[str] = None       # None = default white
    scale: float = 1.0                # 0.5..2.0 multiplier on default font px
    alignment: str = "center"         # "left" | "center" | "right"
    icon: Optional[str] = None        # "builtin:NAME" or absolute file path
    x: int = 0
    y: int = 0
    # User-authored Python script. When set, the regular title/icon/value
    # render path is bypassed and ScriptRunner draws the element instead.
    # See piosd/script_runner.py for the contract (TELEMETRY_FIELDS + render).
    script: Optional[str] = None

    @staticmethod
    def new(**kwargs) -> "PlacedElement":
        kwargs.setdefault("instance_id", uuid.uuid4().hex[:10])
        return PlacedElement(**kwargs)

    def render(self, value: Any) -> str:
        """Render just the value via the format string. The unit is drawn as a
        separate, title-sized label next to the value — keep it out of this
        string so font sizing can differ between value and unit."""
        try:
            return self.fmt.format(value=value)
        except Exception:
            try:
                return str(value)
            except Exception:
                return "--"


BUILT_IN_TYPES: List[OsdElementType] = [
    OsdElementType("battery_voltage",   "Battery",   "battery_voltage",   "V",   "{value:.2f}", 4, 3, icon="builtin:battery"),
    OsdElementType("battery_current",   "Current",   "battery_current",   "A",   "{value:.2f}", 4, 3, icon="builtin:lightning"),
    OsdElementType("battery_remaining", "Battery %", "battery_remaining", "%",   "{value:.2f}", 4, 3, icon="builtin:battery_percent"),
    OsdElementType("altitude",          "Altitude",  "altitude",          "m",   "{value:.2f}", 4, 3, icon="builtin:altitude"),
    OsdElementType("ground_speed",      "GSpd",      "ground_speed",      "m/s", "{value:.2f}", 4, 3, icon="builtin:speedometer"),
    OsdElementType("air_speed",         "ASpd",      "air_speed",         "m/s", "{value:.2f}", 4, 3, icon="builtin:wind"),
    OsdElementType("heading",           "Heading",   "heading",           "deg", "{value:.2f}", 4, 3, icon="builtin:compass"),
    OsdElementType("gps_satellites",    "Sats",      "gps_satellites",    "",    "{value}",     4, 3, icon="builtin:satellite"),
    # Flight mode strings ("STABILIZE" etc.) need a touch more width.
    OsdElementType("flight_mode",       "Mode",      "flight_mode",       "",    "{value}",     6, 3, icon="builtin:airplane"),
    OsdElementType("armed",             "Armed",     "armed",             "",    "{value}",     4, 3, icon="builtin:lock"),
    OsdElementType("rssi",              "RSSI",      "rssi",              "",    "{value}",     4, 3, icon="builtin:signal"),
    OsdElementType("throttle",          "Throttle",  "throttle",          "%",   "{value:.2f}", 4, 3, icon="builtin:throttle"),
    OsdElementType("roll",              "Roll",      "roll",              "deg", "{value:.2f}", 4, 3, icon="builtin:roll"),
    OsdElementType("pitch",             "Pitch",     "pitch",             "deg", "{value:.2f}", 4, 3, icon="builtin:pitch"),
    # ---- bundled scripted add-ons ----
    OsdElementType(
        "artificial_horizon", "Artificial Horizon", "", "", "",
        15, 15, icon=None, script=ARTIFICIAL_HORIZON_SCRIPT,
    ),
]


class ElementRegistry:
    """Catalog of built-in presets. No custom types — those are inlined on
    PlacedElement now."""

    def __init__(self) -> None:
        self._presets = list(BUILT_IN_TYPES)

    def all(self) -> List[OsdElementType]:
        return list(self._presets)

    def get(self, type_id: str) -> Optional[OsdElementType]:
        for p in self._presets:
            if p.type_id == type_id:
                return p
        return None
