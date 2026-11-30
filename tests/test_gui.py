import os
import time
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QPointF

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# pytest 9 only skips ModuleNotFoundError by default; on headless CI PySide6 is
# installed but raises ImportError (no libEGL/libGL), so skip on that too
QtWidgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from dls_bakeout_aa_viewer.gui import PRESSURE_FLOOR, MainWindow  # noqa: E402
from dls_bakeout_aa_viewer.model import GIRDER_TYPES, Series  # noqa: E402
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
    assert all(b.isChecked() for b in plot.pressure_boxes.values())  # default
    plot.temp_boxes[f"{plot.period.rack}-VA-PID-02:TMON02"].setChecked(True)
    wait_until(app, lambda: not plot.pending)
    assert len(plot.curves) == 5

    mid = (plot.period.start + plot.period.end) / 2
    html = plot.readout_html(mid)
    assert "IMG-04:P" in html and "PID-02 Vessel" in html and "°C" in html

    header, rows = plot.export_table()
    assert header[:2] == ["timestamp", "epoch_s"] and len(header) == 7
    assert rows and all(len(r) == 7 for r in rows)

    plot.pressure_boxes[f"{plot.period.rack}-VA-IMG-02:P"].setChecked(False)
    assert len(plot.curves) == 4
    assert not any("IMG-02" in pv for pv in plot.curves)
    plot.close()
    win.close()


class _NoGaugeData(DemoSource):
    """Demo girder history, but pressures empty and one temperature failing."""

    def fetch(self, pv: str, start: float, end: float) -> Series:
        if pv.endswith(":P"):
            return Series.empty()
        if pv.endswith("PID-01:TMON01"):
            raise OSError("HTTP Error 404")
        return super().fetch(pv, start, end)


def test_empty_and_failed_pvs_stay_in_status_bar() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow(_NoGaugeData(), demo=True)
    wait_until(app, lambda: win.refresh.isEnabled())
    win.open_period(0)
    plot = win.plots[win.periods[0]]
    plot.temp_boxes[f"{plot.period.rack}-VA-PID-01:TMON01"].setChecked(True)
    wait_until(app, lambda: not plot.pending)
    msg = plot.statusBar().currentMessage()
    assert msg.count("no archived data in this period") == 4
    assert "PID-01:TMON01: OSError: HTTP Error 404" in msg
    for box in plot.pressure_boxes.values():  # deselected PVs leave the status
        box.setChecked(False)
    assert "IMG" not in plot.statusBar().currentMessage()
    plot.close()
    win.close()


def test_all_button_lists_every_bake() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow(DemoSource(), demo=True)
    wait_until(app, lambda: win.refresh.isEnabled())
    one = win.table.rowCount()
    win.all_bakes.setChecked(True)
    assert not win.cell.isEnabled()
    assert win.table.rowCount() == len(win.vessels) > 400  # demo: >= 4 per vessel
    assert len(set(win.vessels)) == 120
    starts = [p.start for p in win.periods]
    assert starts == sorted(starts, reverse=True)
    win.open_period(5)
    cell, gtype = win.vessels[5]
    assert (
        f"Cell {cell:02d} {GIRDER_TYPES[gtype]}"
        in win.plots[win.periods[5]].windowTitle()
    )
    win.all_bakes.setChecked(False)
    assert win.cell.isEnabled() and win.table.rowCount() == one
    for w in win.plots.values():
        w.close()
    win.close()


class _ZeroPressure(DemoSource):
    """One flat sample from before the period: gauge off reading 0."""

    def fetch(self, pv: str, start: float, end: float) -> Series:
        if pv.endswith(":P"):
            return Series(np.array([start - 100.0]), np.array([0.0]))
        return super().fetch(pv, start, end)


def test_zero_pressure_drawn_at_floor_across_whole_period() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow(_ZeroPressure(), demo=True)
    wait_until(app, lambda: win.refresh.isEnabled())
    win.open_period(0)
    plot = win.plots[win.periods[0]]
    wait_until(app, lambda: not plot.pending)
    x, y = (
        np.asarray(a)
        for a in plot.curves[f"{plot.period.rack}-VA-IMG-01:P"].getOriginalDataset()
    )
    assert x[0] == plot.period.start and x[-1] == plot.period.end
    assert (np.asarray(y) == PRESSURE_FLOOR).all()
    assert "0.00e+00 mbar" in plot.readout_html(plot.period.start + 10)
    plot.close()
    win.close()


class _Wheel:
    """Minimal stand-in for a pyqtgraph wheel event."""

    def delta(self) -> int:
        return 120

    def pos(self) -> QPointF:
        return QPointF(5, 5)

    def accept(self) -> None:
        pass


def test_plot_wheel_is_time_only_axis_wheel_moves_its_own_y() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow(DemoSource(), demo=True)
    wait_until(app, lambda: win.refresh.isEnabled())
    win.open_period(0)
    plot = win.plots[win.periods[0]]
    wait_until(app, lambda: not plot.pending)
    p_vb, t_vb = plot.p.vb, plot.temp_vb
    x0, p_y0, t_y0 = p_vb.viewRange()[0], p_vb.viewRange()[1], t_vb.viewRange()[1]

    t_vb.wheelEvent(_Wheel())  # over the plot area: time zooms, Y untouched
    assert p_vb.viewRange()[0] != x0
    assert p_vb.viewRange()[1] == p_y0 and t_vb.viewRange()[1] == t_y0

    x1 = p_vb.viewRange()[0]
    t_vb.wheelEvent(_Wheel(), axis=1)  # over the temperature axis
    assert t_vb.viewRange()[1] != t_y0
    assert p_vb.viewRange()[1] == p_y0 and p_vb.viewRange()[0] == x1

    plot.reset_zoom()
    assert p_vb.viewRange()[0] == [plot.period.start, plot.period.end]
    plot.close()
    win.close()
