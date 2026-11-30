"""Racks, girder types, PV names and the plottable signals."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

RACKS = ("BK01B", "BK02B", "BK03B")
CELLS = tuple(range(1, 25))

# Non-zero states of BKxxB-VA-PLC-01:GIRDER_TYPE (0, "-", means not set)
GIRDER_TYPES: dict[int, str] = {1: "SM", 2: "MS", 3: "LM", 4: "ML", 5: "X"}

N_PIDS = 9
N_GAUGES = 4
TEMP_KINDS: dict[str, str] = {"TMON01": "Heater", "TMON02": "Vessel", "TMON03": "Air"}

FloatArray = npt.NDArray[np.float64]


def cell_pv(rack: str) -> str:
    return f"{rack}-VA-PLC-01:GIRDER_CELL"


def type_pv(rack: str) -> str:
    return f"{rack}-VA-PLC-01:GIRDER_TYPE"


def pressure_pvs(rack: str) -> list[str]:
    return [f"{rack}-VA-IMG-{n:02d}:P" for n in range(1, N_GAUGES + 1)]


def temp_pv(rack: str, pid: int, tmon: str) -> str:
    return f"{rack}-VA-PID-{pid:02d}:{tmon}"


@dataclass(frozen=True)
class Series:
    """Archived samples of one PV: epoch seconds and values, time-ordered."""

    t: FloatArray
    v: FloatArray

    @classmethod
    def empty(cls) -> Series:
        return cls(np.empty(0), np.empty(0))

    def __len__(self) -> int:
        return len(self.t)

    def value_at(self, when: float) -> float:
        """Value held at time ``when`` (last sample at or before it), NaN if none."""
        i = int(np.searchsorted(self.t, when, side="right")) - 1
        return float(self.v[i]) if i >= 0 else float("nan")


def step_xy(series: Series, start: float, end: float) -> tuple[FloatArray, FloatArray]:
    """Points that draw ``series`` as a step trace over ``[start, end]``.

    The archiver only stores changes, so each value holds until the next sample,
    and the last one holds to ``end``: a PV stuck at one value may have a single
    sample (or one from before ``start``) and must still draw across the period.
    """
    first = max(int(np.searchsorted(series.t, start, side="right")) - 1, 0)
    t = np.clip(series.t[first:], start, None)
    v = series.v[first:]
    keep = t <= end
    t, v = t[keep], v[keep]
    if not len(t):
        return np.empty(0), np.empty(0)
    x = np.empty(2 * len(t))
    x[0::2] = t
    x[1::2] = np.r_[t[1:], end]
    return x, np.repeat(v, 2)
