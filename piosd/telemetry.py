from dataclasses import dataclass, fields
from threading import Lock
from typing import Any

from PySide6.QtCore import QObject, Signal


@dataclass
class TelemetryData:
    battery_voltage: float = 0.0
    battery_current: float = 0.0
    battery_remaining: float = 0.0  # percent
    altitude: float = 0.0
    ground_speed: float = 0.0
    air_speed: float = 0.0
    heading: float = 0.0
    gps_satellites: int = 0
    gps_fix: int = 0
    flight_mode: str = "---"
    armed: bool = False
    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
    throttle: float = 0.0
    rssi: int = 0


class TelemetryStore(QObject):
    """Thread-safe telemetry cache. MAVLink writes, UI reads on a timer."""

    updated = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._lock = Lock()
        self._data = TelemetryData()
        self._field_names = {f.name for f in fields(TelemetryData)}

    def update(self, **kwargs: Any) -> None:
        changed = False
        with self._lock:
            for k, v in kwargs.items():
                if k in self._field_names:
                    setattr(self._data, k, v)
                    changed = True
        if changed:
            self.updated.emit()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return getattr(self._data, key, default)

    def snapshot(self) -> dict:
        with self._lock:
            return {f: getattr(self._data, f) for f in self._field_names}

    def field_names(self) -> list[str]:
        return sorted(self._field_names)
