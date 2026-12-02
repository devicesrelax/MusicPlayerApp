"""Application entry point for FoobarLite."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from src.ui.icons import create_app_icon
from src.ui.main_window import MainWindow


def _set_windows_app_id() -> None:
    """Register explicit AppUserModelID so Windows Taskbar displays FoobarLite's 3D icon."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "FoobarLite.MusicPlayer.App.1"
            )
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()

    app = QApplication(sys.argv)
    app.setApplicationName("FoobarLite")
    app.setOrganizationName("FoobarLite")
    app.setWindowIcon(create_app_icon())

    window = MainWindow()
    window.show()

    # Optional: accept file/folder paths passed as CLI arguments
    cli_paths = [p for p in sys.argv[1:] if Path(p).exists()]
    if cli_paths:
        window._enqueue_paths(0, cli_paths, play_first=True)  # noqa: SLF001

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
