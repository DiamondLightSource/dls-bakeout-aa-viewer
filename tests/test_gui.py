import os
import time
from collections.abc import Callable
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from dls_bakeout_aa_viewer.gui import MainWindow  # noqa: E402
from dls_bakeout_aa_viewer.sources import DemoSource  # noqa: E402


def wait_until(app: Any, cond: Callable[[], bool], timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        app.processEvents()
        time.sleep(0.01)


def test_demo_end_to_end() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow(DemoSource(), demo=True)
    wait_until(app, lambda: win.refresh.isEnabled())
    win.cell.setCurrentIndex(2)  # cell 03
    win.gtype.setCurrentIndex(1)  # MS
    assert win.table.rowCount() == 5  # cell 3 vessels are baked 5 times
    assert len({p.rack for p in win.periods}) == 3

    win.open_period(0)
    plot = win.plots[win.periods[0]]
    assert plot.pressures.isChecked()  # on by default
    plot.temp_boxes[f"{plot.period.rack}-VA-PID-02:TMON02"].setChecked(True)
    wait_until(app, lambda: not plot.pending)
    assert len(plot.curves) == 5

    mid = (plot.period.start + plot.period.end) / 2
    html = plot.readout_html(mid)
    assert "IMG-04:P" in html and "PID-02 Vessel" in html and "°C" in html

    header, rows = plot.export_table()
    assert header[:2] == ["timestamp", "epoch_s"] and len(header) == 7
    assert rows and all(len(r) == 7 for r in rows)

    plot.pressures.setChecked(False)
    assert len(plot.curves) == 1
    plot.close()
    win.close()
