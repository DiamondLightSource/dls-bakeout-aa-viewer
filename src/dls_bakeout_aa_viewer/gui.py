"""Qt windows: vessel/period selection and the period plot."""

from __future__ import annotations

import csv
import time
from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, QPointF, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .model import (
    CELLS,
    GIRDER_TYPES,
    N_PIDS,
    RACKS,
    TEMP_KINDS,
    Series,
    pressure_pvs,
    step_xy,
    temp_pv,
)
from .periods import BakePeriod, find_periods
from .sources import DataSource

pg.setConfigOptions(background="w", foreground="k")

TIME_FMT = "%Y-%m-%d %H:%M:%S"


def fmt_time(t: float) -> str:
    return datetime.fromtimestamp(t).strftime(TIME_FMT)


def fmt_duration(s: float) -> str:
    d, rem = divmod(int(s), 86400)
    h, rem = divmod(rem, 3600)
    return f"{d}d {h:02d}h {rem // 60:02d}m"


# ------------------------------------------------------------------ threading


class _TaskSignals(QObject):
    done = Signal(object, object)  # key, result
    failed = Signal(object, str)  # key, message


class _Task(QRunnable):
    def __init__(self, key: object, fn: Callable[[], object], signals: _TaskSignals):
        super().__init__()
        self.key, self.fn, self.signals = key, fn, signals

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001 - reported to the user
            self.signals.failed.emit(self.key, f"{type(e).__name__}: {e}")
        else:
            self.signals.done.emit(self.key, result)


class _Runner(QObject):
    """Runs callables on the thread pool; results come back on the GUI thread."""

    def __init__(
        self, on_done: Callable[[Any, Any], None], on_fail: Callable[[Any, str], None]
    ):
        super().__init__()
        self.signals = _TaskSignals()
        self.signals.done.connect(self._done)
        self.signals.failed.connect(self._failed)
        self._on_done, self._on_fail = on_done, on_fail

    def submit(self, key: object, fn: Callable[[], object]) -> None:
        QThreadPool.globalInstance().start(_Task(key, fn, self.signals))

    @Slot(object, object)
    def _done(self, key: object, result: object) -> None:
        self._on_done(key, result)

    @Slot(object, str)
    def _failed(self, key: object, msg: str) -> None:
        self._on_fail(key, msg)


# ------------------------------------------------------------------ main window


class MainWindow(QMainWindow):
    def __init__(self, source: DataSource, demo: bool = False) -> None:
        super().__init__()
        self.source = source
        self.setWindowTitle("Bakeout AA viewer" + (" [DEMO]" if demo else ""))
        self.history: dict[str, tuple[Series, Series]] = {}
        self.errors: dict[str, str] = {}
        self.periods: list[BakePeriod] = []
        self.vessels: list[tuple[int, int]] = []  # (cell, girder type) per period
        self.plots: dict[BakePeriod, PlotWindow] = {}
        self.runner = _Runner(self._history_loaded, self._history_failed)

        self.cell = QComboBox()
        for c in CELLS:
            self.cell.addItem(f"{c:02d}", c)
        self.gtype = QComboBox()
        for v, name in GIRDER_TYPES.items():
            self.gtype.addItem(name, v)
        self.all_bakes = QPushButton("All")
        self.all_bakes.setCheckable(True)
        self.all_bakes.setToolTip("List every bake of every vessel on all racks")
        self.refresh = QPushButton("Refresh")
        self.refresh.setToolTip("Re-read girder cell/type history from the archiver")

        top = QHBoxLayout()
        top.addWidget(QLabel("Cell"))
        top.addWidget(self.cell)
        top.addSpacing(12)
        top.addWidget(QLabel("Girder"))
        top.addWidget(self.gtype)
        top.addSpacing(12)
        top.addWidget(self.all_bakes)
        top.addStretch()
        top.addWidget(self.refresh)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Rack", "Cell", "Girder", "Start", "End", "Duration"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setToolTip("Click a period to plot it")

        lay = QVBoxLayout()
        lay.addLayout(top)
        lay.addWidget(self.table)
        w = QWidget()
        w.setLayout(lay)
        self.setCentralWidget(w)
        self.resize(680, 480)

        self.cell.currentIndexChanged.connect(self.update_periods)
        self.gtype.currentIndexChanged.connect(self.update_periods)
        self.all_bakes.toggled.connect(self.update_periods)
        self.refresh.clicked.connect(self.load_history)
        self.table.cellClicked.connect(self.open_period)
        self.load_history()

    def load_history(self) -> None:
        self.history.clear()
        self.errors.clear()
        self.refresh.setEnabled(False)
        self.statusBar().showMessage("Reading girder history from the archiver…")
        self.update_periods()
        for rack in RACKS:
            self.runner.submit(rack, partial(self.source.girder_history, rack))

    def _history_loaded(self, rack: str, result: tuple[Series, Series]) -> None:
        self.history[rack] = result
        self._rack_finished()

    def _history_failed(self, rack: str, msg: str) -> None:
        self.errors[rack] = msg
        self._rack_finished()

    def _rack_finished(self) -> None:
        if len(self.history) + len(self.errors) < len(RACKS):
            return
        self.refresh.setEnabled(True)
        if self.errors:
            self.statusBar().showMessage(
                "Failed: " + "; ".join(f"{r}: {m}" for r, m in self.errors.items())
            )
        else:
            self.statusBar().showMessage("Girder history loaded", 5000)
        self.update_periods()

    def update_periods(self) -> None:
        show_all = self.all_bakes.isChecked()
        self.cell.setEnabled(not show_all)
        self.gtype.setEnabled(not show_all)
        if show_all:
            vessels = [(c, t) for c in CELLS for t in GIRDER_TYPES]
        else:
            vessels = [(self.cell.currentData(), self.gtype.currentData())]
        found: list[tuple[BakePeriod, tuple[int, int]]] = []
        now = time.time()
        for rack, (cells, types) in self.history.items():
            for cell, gtype in vessels:
                found += [
                    (p, (cell, gtype))
                    for p in find_periods(rack, cells, types, cell, gtype, now)
                ]
        found.sort(key=lambda f: f[0].start, reverse=True)
        self.periods = [p for p, _ in found]
        self.vessels = [v for _, v in found]
        self.table.setRowCount(len(found))
        for row, (p, (cell, gtype)) in enumerate(found):
            end = "on bake now" if p.ongoing else fmt_time(p.end)
            texts = [
                p.rack,
                f"{cell:02d}",
                GIRDER_TYPES[gtype],
                fmt_time(p.start),
                end,
                fmt_duration(p.duration),
            ]
            for col, text in enumerate(texts):
                self.table.setItem(row, col, QTableWidgetItem(text))

    def open_period(self, row: int, _col: int = 0) -> None:
        period = self.periods[row]
        cell, gtype = self.vessels[row]
        win = self.plots.get(period)
        if win is None or not win.isVisible():
            win = PlotWindow(self.source, period, f"{cell:02d} {GIRDER_TYPES[gtype]}")
            self.plots[period] = win
        win.show()
        win.raise_()
        win.activateWindow()


# ------------------------------------------------------------------ plot window

# pressures in blues/purples, PIDs in a distinct qualitative set
PRESSURE_COLOURS = ["#08306b", "#2171b5", "#6baed6", "#6a51a3"]
PID_COLOURS = [
    "#d62728",
    "#ff7f0e",
    "#2ca02c",
    "#8c564b",
    "#e377c2",
    "#bcbd22",
    "#17becf",
    "#7f7f7f",
    "#000000",
]
# where pressures <= 0 are drawn on the log axis (below any real reading)
PRESSURE_FLOOR = 1e-12
TEMP_STYLES = {
    "TMON01": Qt.PenStyle.SolidLine,
    "TMON02": Qt.PenStyle.DashLine,
    "TMON03": Qt.PenStyle.DotLine,
}


def curve_colour(pv: str) -> str:
    if pv.endswith(":P"):
        return PRESSURE_COLOURS[int(pv.split("IMG-")[1][:2]) - 1]
    return PID_COLOURS[int(pv.split("PID-")[1][:2]) - 1]


class AxisYViewBox(pg.ViewBox):
    """Wheel/drag in the plot area act on time only; on a Y axis, on that axis.

    pyqtgraph forwards axis events with ``axis=1``; plot-area events arrive with
    ``axis=None`` and are restricted to X here, so flat traces on the two Y
    axes can be pulled apart by dragging their axes.
    """

    def wheelEvent(self, ev: Any, axis: int | None = None) -> None:  # noqa: N802
        super().wheelEvent(ev, axis=0 if axis is None else axis)

    def mouseDragEvent(self, ev: Any, axis: int | None = None) -> None:  # noqa: N802
        super().mouseDragEvent(ev, axis=0 if axis is None else axis)


class PlotWindow(QMainWindow):
    def __init__(self, source: DataSource, period: BakePeriod, vessel: str) -> None:
        super().__init__()
        self.source, self.period = source, period
        self.setWindowTitle(
            f"Cell {vessel} on {period.rack}: {fmt_time(period.start)} → "
            f"{'now' if period.ongoing else fmt_time(period.end)}"
        )
        self.data: dict[str, Series] = {}
        self.pending: set[str] = set()
        self.problems: dict[str, str] = {}  # pv -> why it has nothing to plot
        self.curves: dict[str, pg.PlotDataItem] = {}
        self.runner = _Runner(self._fetched, self._fetch_failed)

        # --- signal selection
        pressures = QGroupBox("Pressures")
        prow = QHBoxLayout(pressures)
        self.pressure_boxes: dict[str, QCheckBox] = {}
        for pv in pressure_pvs(period.rack):
            box = QCheckBox(pv.split("-VA-", 1)[1].removesuffix(":P"))
            box.setToolTip(pv)
            box.toggled.connect(self._selection_changed)
            self.pressure_boxes[pv] = box
            prow.addWidget(box)
        temps = QGroupBox("Temperatures")
        grid = QGridLayout(temps)
        self.temp_boxes: dict[str, QCheckBox] = {}
        for col, kind in enumerate(TEMP_KINDS.values(), start=1):
            grid.addWidget(QLabel(kind), 0, col)
        for pid in range(1, N_PIDS + 1):
            grid.addWidget(QLabel(f"PID-{pid:02d}"), pid, 0)
            for col, tmon in enumerate(TEMP_KINDS, start=1):
                box = QCheckBox()
                pv = temp_pv(period.rack, pid, tmon)
                box.setToolTip(pv)
                box.toggled.connect(self._selection_changed)
                self.temp_boxes[pv] = box
                grid.addWidget(box, pid, col, alignment=Qt.AlignmentFlag.AlignCenter)
        clear = QPushButton("Clear all")
        clear.clicked.connect(self.clear_selection)

        self.readout = QLabel("Move the mouse over the plot")
        self.readout.setTextFormat(Qt.TextFormat.RichText)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.readout.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.readout.setMinimumWidth(260)

        export_csv = QPushButton("Export CSV…")
        export_csv.clicked.connect(self.export_csv)
        export_png = QPushButton("Export PNG…")
        export_png.clicked.connect(self.export_png)
        reset = QPushButton("Reset view")
        reset.setToolTip("Full period, both Y axes back to autoscale")
        reset.clicked.connect(self.reset_zoom)

        side = QVBoxLayout()
        side.addWidget(pressures)
        side.addWidget(temps)
        side.addWidget(clear)
        side.addWidget(self.readout, 1)
        buttons = QHBoxLayout()
        for b in (reset, export_csv, export_png):
            buttons.addWidget(b)
        side.addLayout(buttons)

        # --- plot: pressure (log, left) on the main view, temperature on a second
        self.plot = pg.PlotWidget(
            viewBox=AxisYViewBox(), axisItems={"bottom": pg.DateAxisItem()}
        )
        self.p: Any = self.plot.getPlotItem()
        self.p.setLogMode(y=True)
        self.p.setLabel("left", "Pressure", units="mbar")
        self.p.getAxis("left").enableAutoSIPrefix(False)
        self.p.getAxis("left").setStyle(maxTextLevel=0)  # label decades only
        self.p.showGrid(x=True, y=True, alpha=0.2)
        self.p.showAxis("right")
        self.p.setLabel("right", "Temperature (°C)")
        for ax in ("left", "right"):
            self.p.getAxis(ax).setToolTip(
                "Drag to move, scroll to zoom this axis (Reset view to undo)"
            )
        self.temp_vb = AxisYViewBox()
        self.p.scene().addItem(self.temp_vb)
        self.p.getAxis("right").linkToView(self.temp_vb)
        self.p.getAxis("right").setLogMode(False)  # setLogMode(y) hits both
        self.p.getAxis("right").enableAutoSIPrefix(False)
        self.temp_vb.setXLink(self.p.vb)
        self.p.vb.sigResized.connect(self._sync_views)
        # wheel/drag in the plot act on time; on an axis they move/zoom that Y.
        # Each Y autoscales to what is visible until it is moved by hand.
        for vb in (self.p.vb, self.temp_vb):
            vb.setMouseEnabled(x=True, y=True)
            vb.enableAutoRange(axis=pg.ViewBox.YAxis)
            vb.setAutoVisible(y=True)
        self.p.vb.setLimits(xMin=period.start, xMax=period.end)
        self.temp_vb.setLimits(xMin=period.start, xMax=period.end)

        self.vline = pg.InfiniteLine(
            angle=90, movable=False, pen=pg.mkPen("#888", width=1)
        )
        self.p.addItem(self.vline, ignoreBounds=True)
        self.p.scene().sigMouseMoved.connect(self._mouse_moved)

        lay = QHBoxLayout()
        sidew = QWidget()
        sidew.setLayout(side)
        lay.addWidget(sidew)
        lay.addWidget(self.plot, 1)
        w = QWidget()
        w.setLayout(lay)
        self.setCentralWidget(w)
        self.resize(1300, 750)
        self.reset_zoom()
        for box in self.pressure_boxes.values():
            box.setChecked(True)  # pressures shown by default

    # --- view plumbing
    def _sync_views(self) -> None:
        self.temp_vb.setGeometry(self.p.vb.sceneBoundingRect())
        self.temp_vb.linkedViewChanged(self.p.vb, self.temp_vb.XAxis)

    def reset_zoom(self) -> None:
        self.p.vb.setXRange(self.period.start, self.period.end, padding=0)
        for vb in (self.p.vb, self.temp_vb):
            vb.enableAutoRange(axis=pg.ViewBox.YAxis)

    # --- selection / fetching
    def selected_pvs(self) -> list[str]:
        boxes = {**self.pressure_boxes, **self.temp_boxes}
        return [pv for pv, box in boxes.items() if box.isChecked()]

    def clear_selection(self) -> None:
        for box in [*self.pressure_boxes.values(), *self.temp_boxes.values()]:
            box.blockSignals(True)
            box.setChecked(False)
            box.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self) -> None:
        wanted = self.selected_pvs()
        for pv in list(self.curves):
            if pv not in wanted:
                self._remove_curve(pv)
        for pv in wanted:
            if pv in self.curves or pv in self.pending:
                continue
            if pv in self.data:
                self._add_curve(pv)
            else:
                self.pending.add(pv)
                self.problems.pop(pv, None)
                self.runner.submit(pv, partial(self._fetch, pv))
        self._status()

    def _fetch(self, pv: str) -> Series:  # runs on a worker thread
        return self.source.fetch(pv, self.period.start, self.period.end)

    def _status(self) -> None:
        """Persistent status: fetches in progress, then any selected PV problems."""
        parts: list[str] = []
        if self.pending:
            parts.append(f"Fetching {len(self.pending)} PV(s)…")
        selected = self.selected_pvs()
        parts += [f"{pv}: {msg}" for pv, msg in self.problems.items() if pv in selected]
        self.statusBar().showMessage("   |   ".join(parts))
        self.statusBar().setToolTip("\n".join(parts))

    def _fetched(self, pv: str, series: Series) -> None:
        self.pending.discard(pv)
        self.data[pv] = series
        if not len(series):
            self.problems[pv] = "no archived data in this period"
        if pv in self.selected_pvs() and pv not in self.curves:
            self._add_curve(pv)
        self._status()

    def _fetch_failed(self, pv: str, msg: str) -> None:
        # not cached in self.data, so re-ticking the box retries the fetch
        self.pending.discard(pv)
        self.problems[pv] = msg
        self._status()

    def _add_curve(self, pv: str) -> None:
        x, y = step_xy(self.data[pv], self.period.start, self.period.end)
        name = pv.split("-VA-", 1)[1]
        colour = curve_colour(pv)
        if pv.endswith(":P"):
            # log axis can't show <= 0 (e.g. gauge off reads 0): draw at the floor
            y = np.where(y > 0, y, PRESSURE_FLOOR)
            pen = pg.mkPen(colour, width=2)
            curve = pg.PlotDataItem(x, y, pen=pen, name=name, connect="finite")
            self.p.addItem(curve)
        else:
            tmon = pv[-6:]
            pen = pg.mkPen(colour, width=1.5, style=TEMP_STYLES[tmon])
            name = f"{name} {TEMP_KINDS[tmon]}"
            curve = pg.PlotDataItem(x, y, pen=pen, name=name, connect="finite")
            self.temp_vb.addItem(curve)
        curve.setDownsampling(auto=True, method="peak")
        curve.setClipToView(True)
        self.curves[pv] = curve

    def _remove_curve(self, pv: str) -> None:
        curve = self.curves.pop(pv)
        if pv.endswith(":P"):
            self.p.removeItem(curve)
        else:
            self.temp_vb.removeItem(curve)

    # --- cursor
    def _mouse_moved(self, pos: QPointF) -> None:
        if not self.p.vb.sceneBoundingRect().contains(pos):
            return
        t = self.p.vb.mapSceneToView(pos).x()
        self.vline.setPos(t)
        self.readout.setText(self.readout_html(t))

    def plotted(self) -> list[str]:
        """Plotted PVs in checkbox order: pressures, then PID by PID."""
        return [pv for pv in self.selected_pvs() if pv in self.curves]

    def readout_html(self, t: float) -> str:
        rows = [f"<tr><td colspan=3><b>{fmt_time(t)}</b></td></tr>"]
        for pv in self.plotted():
            v = self.data[pv].value_at(t)
            if np.isnan(v):
                text = "—"
            elif pv.endswith(":P"):
                text = f"{v:.2e} mbar"
            else:
                text = f"{v:.1f} °C"
            name = pv.split("-VA-", 1)[1]
            if not pv.endswith(":P"):
                name = f"{name[:6]} {TEMP_KINDS[pv[-6:]]}"
            rows.append(
                f"<tr><td style='color:{curve_colour(pv)}'>■</td>"
                f"<td>{name}</td><td align=right>{text}</td></tr>"
            )
        return "<table cellspacing=2>" + "".join(rows) + "</table>"

    # --- export
    def export_table(self) -> tuple[list[str], list[list[str]]]:
        """Timestamp + one column per plotted PV, values held between samples."""
        pvs = self.plotted()
        times = (
            np.unique(np.concatenate([self.data[pv].t for pv in pvs])) if pvs else []
        )
        header = ["timestamp", "epoch_s", *pvs]
        rows: list[list[str]] = []
        for t in times:
            vals = [self.data[pv].value_at(float(t)) for pv in pvs]
            rows.append(
                [
                    fmt_time(float(t)),
                    f"{t:.3f}",
                    *("" if np.isnan(v) else repr(v) for v in vals),
                ]
            )
        return header, rows

    def _default_name(self, ext: str) -> str:
        start = datetime.fromtimestamp(self.period.start).strftime("%Y%m%d-%H%M")
        return f"{self.period.rack}_{start}.{ext}"

    def export_csv(self) -> None:
        if not self.curves:
            QMessageBox.information(self, "Export CSV", "Nothing is plotted.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CSV", self._default_name("csv"), "CSV (*.csv)"
        )
        if path:
            header, rows = self.export_table()
            with open(path, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(rows)
            self.statusBar().showMessage(f"Wrote {len(rows)} rows to {path}", 10000)

    def export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG", self._default_name("png"), "PNG (*.png)"
        )
        if path:
            self.plot.grab().save(path, "PNG")
            self.statusBar().showMessage(f"Saved {path}", 10000)
