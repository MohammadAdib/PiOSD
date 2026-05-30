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
from typing import Any, List, Optional


@dataclass
class OsdElementType:
    """A built-in preset. Used by the Add dialog's "Based on" combo to
    pre-fill the form. Has no style — style is per-placement now."""

    type_id: str
    name: str
    field: str
    unit: str = ""
    fmt: str = "{value}"
    width: int = 6   # grid cells (40 cols total)
    height: int = 4  # grid cells (30 rows total)


@dataclass
class PlacedElement:
    """Self-contained placement. Combines what used to be ``OsdElementType``
    + ``ElementStyle`` + position into a single record so the editor can
    treat each placed element as the source of truth."""

    instance_id: str
    name: str
    field: str
    fmt: str = "{value}"
    unit: str = ""
    width: int = 6
    height: int = 4
    color: Optional[str] = None       # None = default white
    scale: float = 1.0                # 0.5..2.0 multiplier on default font px
    alignment: str = "center"         # "left" | "center" | "right"
    x: int = 0
    y: int = 0

    @staticmethod
    def new(**kwargs) -> "PlacedElement":
        kwargs.setdefault("instance_id", uuid.uuid4().hex[:10])
        return PlacedElement(**kwargs)

    def render(self, value: Any) -> str:
        try:
            return self.fmt.format(value=value)
        except Exception:
            try:
                return str(value)
            except Exception:
                return "--"


BUILT_IN_TYPES: List[OsdElementType] = [
    OsdElementType("battery_voltage",   "Battery",   "battery_voltage",   "V",   "{value:.1f}V", 6, 4),
    OsdElementType("battery_current",   "Current",   "battery_current",   "A",   "{value:.1f}A", 6, 4),
    OsdElementType("battery_remaining", "Battery %", "battery_remaining", "%",   "{value:.0f}%", 6, 4),
    OsdElementType("altitude",          "Altitude",  "altitude",          "m",   "{value:.1f}m", 6, 4),
    OsdElementType("ground_speed",      "GSpd",      "ground_speed",      "m/s", "{value:.1f}",  6, 4),
    OsdElementType("air_speed",         "ASpd",      "air_speed",         "m/s", "{value:.1f}",  6, 4),
    OsdElementType("heading",           "Heading",   "heading",           "deg", "{value:.0f}",  6, 4),
    OsdElementType("gps_satellites",    "Sats",      "gps_satellites",    "",    "{value}",      5, 4),
    OsdElementType("flight_mode",       "Mode",      "flight_mode",       "",    "{value}",      8, 4),
    OsdElementType("armed",             "Armed",     "armed",             "",    "{value}",      6, 4),
    OsdElementType("rssi",              "RSSI",      "rssi",              "",    "{value}",      5, 4),
    OsdElementType("throttle",          "Throttle",  "throttle",          "%",   "{value:.0f}%", 6, 4),
    OsdElementType("roll",              "Roll",      "roll",              "deg", "{value:.0f}",  6, 4),
    OsdElementType("pitch",             "Pitch",     "pitch",             "deg", "{value:.0f}",  6, 4),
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
