"""Interface for ``python -m dls_bakeout_aa_viewer``."""

import sys
from argparse import ArgumentParser
from collections.abc import Sequence

from . import __version__

__all__ = ["main"]


def main(args: Sequence[str] | None = None) -> None:
    """Start the bakeout archiver viewer."""
    parser = ArgumentParser(description="View archived bakeout data by vessel")
    parser.add_argument("-v", "--version", action="version", version=__version__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="use generated data instead of the archiver",
    )
    opts = parser.parse_args(args)

    # Qt is imported here so --version/--help work without a display
    from PySide6.QtWidgets import QApplication

    from .gui import MainWindow
    from .sources import ArchiverSource, DataSource, DemoSource

    source: DataSource = DemoSource() if opts.demo else ArchiverSource()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = MainWindow(source, demo=opts.demo)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
