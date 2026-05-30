import math
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .telemetry import TelemetryStore

try:
    from pymavlink import mavutil
    import serial.tools.list_ports
    MAVLINK_AVAILABLE = True
except Exception:  # pragma: no cover - import guard
    mavutil = None
    serial = None
    MAVLINK_AVAILABLE = False


COMMON_BAUDS = (115200, 57600, 921600, 230400)


class MavlinkService(QThread):
    """Background MAVLink receiver. Scans serial ports for a heartbeat and
    feeds the shared TelemetryStore. Reconnects on failure.
    """

    status_changed = Signal(bool)

    SCAN_BACKOFF_MS = 2000
    HEARTBEAT_TIMEOUT_S = 2.0

    def __init__(self, telemetry: TelemetryStore, parent=None) -> None:
        super().__init__(parent)
        self._running = True
        self._conn = None
        self._connected = False
        self._telemetry = telemetry

    def stop(self) -> None:
        self._running = False
        self.wait(3000)
        self._close_conn()

    def _close_conn(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def _set_connected(self, on: bool) -> None:
        if on != self._connected:
            self._connected = on
            self.status_changed.emit(on)

    def _try_open(self):
        if not MAVLINK_AVAILABLE:
            return None
        ports = list(serial.tools.list_ports.comports())
        # Heuristic: prefer ports that look like USB serial devices.
        def score(p):
            desc = (p.description or "").lower()
            hwid = (p.hwid or "").lower()
            s = 0
            for tag in ("usb", "uart", "cube", "pixhawk", "ardu", "mavlink", "cp210", "ftdi", "ch340"):
                if tag in desc or tag in hwid:
                    s += 1
            return -s
        ports.sort(key=score)

        for port in ports:
            for baud in COMMON_BAUDS:
                if not self._running:
                    return None
                conn = None
                try:
                    conn = mavutil.mavlink_connection(
                        port.device,
                        baud=baud,
                        autoreconnect=False,
                        dialect="ardupilotmega",
                    )
                    msg = conn.wait_heartbeat(timeout=self.HEARTBEAT_TIMEOUT_S)
                    if msg is not None:
                        return conn
                    conn.close()
                except Exception:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    continue
        return None

    def run(self) -> None:
        if not MAVLINK_AVAILABLE:
            self._set_connected(False)
            return
        while self._running:
            if self._conn is None:
                conn = self._try_open()
                if conn is None:
                    self._set_connected(False)
                    if not self._running:
                        return
                    self.msleep(self.SCAN_BACKOFF_MS)
                    continue
                self._conn = conn
                self._set_connected(True)

            try:
                msg = self._conn.recv_match(blocking=True, timeout=1.0)
                if msg is None:
                    continue
                self._handle_msg(msg)
            except Exception:
                self._close_conn()
                self._set_connected(False)
                self.msleep(1000)

    def _handle_msg(self, msg) -> None:
        t = msg.get_type()
        if t == "BAD_DATA":
            return

        # Record every scalar field of every message in the raw store so the
        # dialog's Field combo can bind to anything the FC actually sends.
        try:
            raw = msg.to_dict()
            raw.pop("mavpackettype", None)
            self._telemetry.update_raw(t, raw)
        except Exception:
            pass

        if t == "VFR_HUD":
            self._telemetry.update(
                ground_speed=float(msg.groundspeed),
                air_speed=float(msg.airspeed),
                altitude=float(msg.alt),
                heading=float(msg.heading),
                throttle=float(msg.throttle),
            )
        elif t == "BATTERY_STATUS":
            voltages = [v for v in msg.voltages if v not in (65535, 0)]
            voltage = (sum(voltages) / 1000.0) if voltages else 0.0
            self._telemetry.update(
                battery_voltage=voltage,
                battery_current=(msg.current_battery / 100.0) if msg.current_battery != -1 else 0.0,
                battery_remaining=float(max(0, msg.battery_remaining)) if msg.battery_remaining != -1 else 0.0,
            )
        elif t == "SYS_STATUS":
            self._telemetry.update(
                battery_voltage=msg.voltage_battery / 1000.0,
                battery_current=(msg.current_battery / 100.0) if msg.current_battery != -1 else 0.0,
                battery_remaining=float(msg.battery_remaining) if msg.battery_remaining != -1 else 0.0,
            )
        elif t == "GPS_RAW_INT":
            self._telemetry.update(
                gps_satellites=int(msg.satellites_visible),
                gps_fix=int(msg.fix_type),
            )
        elif t == "HEARTBEAT":
            armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
            try:
                mode = mavutil.mode_string_v10(msg)
            except Exception:
                mode = str(getattr(msg, "custom_mode", ""))
            self._telemetry.update(armed=armed, flight_mode=mode)
        elif t == "ATTITUDE":
            self._telemetry.update(
                roll=math.degrees(msg.roll),
                pitch=math.degrees(msg.pitch),
                yaw=math.degrees(msg.yaw),
            )
        elif t in ("RC_CHANNELS", "RC_CHANNELS_RAW"):
            rssi = getattr(msg, "rssi", None)
            if rssi is not None:
                self._telemetry.update(rssi=int(rssi))
