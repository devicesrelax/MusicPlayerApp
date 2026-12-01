"""Application entry point for FoobarLite."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from src.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("FoobarLite")
    app.setOrganizationName("FoobarLite")

    window = MainWindow()
    window.show()

    # Optional: accept file/folder paths passed as CLI arguments
    cli_paths = [p for p in sys.argv[1:] if Path(p).exists()]
    if cli_paths:
        window._enqueue_paths(0, cli_paths, play_first=True)  # noqa: SLF001

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
