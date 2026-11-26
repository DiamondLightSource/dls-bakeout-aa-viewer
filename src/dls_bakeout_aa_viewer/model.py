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
