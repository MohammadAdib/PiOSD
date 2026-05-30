from dataclasses import dataclass, fields
from threading import Lock
from typing import Any, Dict, List

from PySide6.QtCore import QObject, Signal


MAX_VALUE_DECIMALS = 2


def _cap(v: Any) -> Any:
    """Round any float read out of the store to at most MAX_VALUE_DECIMALS
    decimals so OSD elements never display higher precision than that."""
    if isinstance(v, float):
        return round(v, MAX_VALUE_DECIMALS)
    return v


@dataclass
class TelemetryData:
    """Curated, unit-normalised values used by the built-in element presets."""

    battery_voltage: float = 0.0
    battery_current: float = 0.0
    battery_remaining: float = 0.0  # percent
    altitude: float = 0.0
    ground_speed: float = 0.0
    air_speed: float = 0.0
    heading: float = 0.0
    gps_satellites: int = 0
    gps_fix: int = 0
    flight_mode: str = "MODE"
    armed: bool = False
    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
    throttle: float = 0.0
    rssi: int = 0


class TelemetryStore(QObject):
    """Thread-safe telemetry cache. MAVLink writes; UI reads on a timer.

    Two storage layers:

    * ``TelemetryData`` dataclass — the curated, unit-normalised values the
      built-in presets target (battery_voltage, altitude, …).
    * ``_raw`` dict — every scalar field from every MAVLink message the FC
      sends, keyed as ``"MESSAGE_TYPE.field_name"`` (e.g.
      ``"VFR_HUD.airspeed"``). Populated by ``update_raw`` from the MAVLink
      service. Lets custom elements bind to anything the FC emits.
    """

    updated = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._lock = Lock()
        self._data = TelemetryData()
        self._raw: Dict[str, Any] = {}
        self._curated = {f.name for f in fields(TelemetryData)}

    # ----- curated -----------------------------------------------------
    def update(self, **kwargs: Any) -> None:
        changed = False
        with self._lock:
            for k, v in kwargs.items():
                if k in self._curated:
                    setattr(self._data, k, v)
                    changed = True
        if changed:
            self.updated.emit()

    # ----- raw ---------------------------------------------------------
    def update_raw(self, message_type: str, field_values: Dict[str, Any]) -> None:
        """Record every scalar field from a MAVLink message under
        ``"<message_type>.<field>"``. Lists, dicts, bytes are skipped so the
        store stays a flat scalar dict.
        """
        if not isinstance(field_values, dict):
            return
        changed = False
        with self._lock:
            for fname, fval in field_values.items():
                if isinstance(fval, (list, tuple, dict, bytes, bytearray, set)):
                    continue
                key = f"{message_type}.{fname}"
                if self._raw.get(key, _MISSING) != fval:
                    self._raw[key] = fval
                    changed = True
        if changed:
            self.updated.emit()

    # ----- read --------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if "." in key:
                val = self._raw.get(key, default)
            elif key in self._curated:
                val = getattr(self._data, key)
            else:
                val = self._raw.get(key, default)
        return _cap(val)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            out = {name: getattr(self._data, name) for name in self._curated}
            out.update(self._raw)
        return {k: _cap(v) for k, v in out.items()}

    def field_names(self) -> List[str]:
        """Curated names first (sorted), then every observed raw field."""
        with self._lock:
            curated = sorted(self._curated)
            raw_keys = sorted(self._raw.keys())
        return curated + raw_keys


_MISSING = object()
