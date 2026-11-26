"""Find the periods a given vessel (cell + girder type) spent on a bakeout rack."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .model import Series

MIN_PERIOD_S = 60.0


@dataclass(frozen=True)
class BakePeriod:
    rack: str
    start: float  # epoch seconds
    end: float
    ongoing: bool = False

    @property
    def duration(self) -> float:
        return self.end - self.start


def _held(series: Series, times: np.ndarray) -> np.ndarray:
    """Value of ``series`` held at each of ``times`` (NaN before its first sample)."""
    idx = np.searchsorted(series.t, times, side="right") - 1
    out = np.full(len(times), np.nan)
    ok = idx >= 0
    out[ok] = series.v[idx[ok]]
    return out


def find_periods(
    rack: str,
    cell: Series,
    girder_type: Series,
    want_cell: int,
    want_type: int,
    now: float,
    min_duration: float = MIN_PERIOD_S,
) -> list[BakePeriod]:
    """Stretches where both PVs match, ending at a change of value or at ``now``.

    Values are held between samples, so a gap in the archive (disconnect, IOC
    restart) with the same value either side does not split a period. Matches
    shorter than ``min_duration`` are dropped (transients while the operator
    enters cell and type).
    """
    if not len(cell) or not len(girder_type):
        return []
    times = np.union1d(cell.t, girder_type.t)
    times = times[times <= now]
    if not len(times):
        return []
    match = (np.round(_held(cell, times)) == want_cell) & (
        np.round(_held(girder_type, times)) == want_type
    )
    periods: list[BakePeriod] = []
    start: float | None = None
    for t, m in zip(times.tolist(), match.tolist(), strict=True):
        if m and start is None:
            start = t
        elif not m and start is not None:
            periods.append(BakePeriod(rack, start, t))
            start = None
    if start is not None:
        periods.append(BakePeriod(rack, start, now, ongoing=True))
    return [p for p in periods if p.duration >= min_duration]
