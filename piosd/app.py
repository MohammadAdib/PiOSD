import signal
import sys

from PySide6.QtWidgets import QApplication

from .camera_service import CameraService
from .mavlink_service import MavlinkService
from .osd.registry import ElementRegistry
from .telemetry import TelemetryStore
from .ui.main_window import ConfiguratorWindow
from .ui.theme import apply_theme


class AppContext:
    def __init__(self) -> None:
        self.telemetry = TelemetryStore()
        self.registry = ElementRegistry()
        self.camera = CameraService()
        self.mavlink = MavlinkService(self.telemetry)

    def start(self) -> None:
        self.camera.start()
        self.mavlink.start()

    def stop(self) -> None:
        self.mavlink.stop()
        self.camera.stop()


def main() -> int:
    # Let Ctrl+C terminate the app cleanly when run from a terminal.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = QApplication(sys.argv)
    app.setApplicationName("PiOSD")
    app.setStyle("Fusion")
    apply_theme(app)

    ctx = AppContext()
    ctx.start()

    window = ConfiguratorWindow(ctx)
    if window.store.launch_osd_on_startup:
        # Start directly in Screen B. The fullscreen overlay's close handler
        # calls window.show(), so Screen A appears when the user exits the OSD.
        window.open_fullscreen()
    else:
        window.show()

    try:
        rc = app.exec()
    finally:
        ctx.stop()
    return rc


if __name__ == "__main__":
    sys.exit(main())
