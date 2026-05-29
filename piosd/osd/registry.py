import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ElementStyle:
    """Per-instance style overrides. None means 'use default for this aspect'."""

    color: Optional[str] = None       # hex like "#ffffff"; default = white
    scale: float = 1.0                # multiplier on default font sizes (0.5..2.0)
    alignment: str = "center"         # "left" | "center" | "right"


@dataclass
class OsdElementType:
    type_id: str
    name: str
    field: str
    unit: str = ""
    fmt: str = "{value}"
    width: int = 6   # grid cells (40 cols total)
    height: int = 4  # grid cells (30 rows total)
    custom: bool = False

    def render(self, value: Any) -> str:
        try:
            return self.fmt.format(value=value)
        except Exception:
            try:
                return str(value)
            except Exception:
                return "--"


@dataclass
class PlacedElement:
    instance_id: str
    type_id: str
    x: int
    y: int
    style: Optional[ElementStyle] = None

    @staticmethod
    def new(type_id: str, x: int, y: int) -> "PlacedElement":
        return PlacedElement(uuid.uuid4().hex[:10], type_id, x, y, None)


BUILT_IN_TYPES: List[OsdElementType] = [
    OsdElementType("battery_voltage",   "Battery",     "battery_voltage",   "V",   "{value:.1f}V", 6, 4),
    OsdElementType("battery_current",   "Current",     "battery_current",   "A",   "{value:.1f}A", 6, 4),
    OsdElementType("battery_remaining", "Battery %",   "battery_remaining", "%",   "{value:.0f}%", 6, 4),
    OsdElementType("altitude",          "Altitude",    "altitude",          "m",   "{value:.1f}m", 6, 4),
    OsdElementType("ground_speed",      "GSpd",        "ground_speed",      "m/s", "{value:.1f}",  6, 4),
    OsdElementType("air_speed",         "ASpd",        "air_speed",         "m/s", "{value:.1f}",  6, 4),
    OsdElementType("heading",           "Heading",     "heading",           "deg", "{value:.0f}",  6, 4),
    OsdElementType("gps_satellites",    "Sats",        "gps_satellites",    "",    "{value}",      5, 4),
    OsdElementType("flight_mode",       "Mode",        "flight_mode",       "",    "{value}",      8, 4),
    OsdElementType("armed",             "Armed",       "armed",             "",    "{value}",      6, 4),
    OsdElementType("rssi",              "RSSI",        "rssi",              "",    "{value}",      5, 4),
    OsdElementType("throttle",          "Throttle",    "throttle",          "%",   "{value:.0f}%", 6, 4),
    OsdElementType("roll",              "Roll",        "roll",              "deg", "{value:.0f}",  6, 4),
    OsdElementType("pitch",             "Pitch",       "pitch",             "deg", "{value:.0f}",  6, 4),
]


class ElementRegistry:
    def __init__(self) -> None:
        self._types: Dict[str, OsdElementType] = {}
        for t in BUILT_IN_TYPES:
            self._types[t.type_id] = t

    def add_custom(self, name: str, field: str, fmt: str = "{value}",
                   unit: str = "", width: int = 6, height: int = 4) -> OsdElementType:
        tid = f"custom_{uuid.uuid4().hex[:8]}"
        t = OsdElementType(tid, name, field, unit, fmt, width, height, custom=True)
        self._types[tid] = t
        return t

    def add_existing(self, t: OsdElementType) -> None:
        self._types[t.type_id] = t

    def remove(self, type_id: str) -> None:
        self._types.pop(type_id, None)

    def get(self, type_id: str) -> Optional[OsdElementType]:
        return self._types.get(type_id)

    def all(self) -> List[OsdElementType]:
        built_ins = [t for t in BUILT_IN_TYPES if t.type_id in self._types]
        custom = [t for t in self._types.values() if t.custom]
        return built_ins + custom
