"""Where the data comes from: the archiver appliance, or a fake one for --demo."""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
import zlib
from datetime import UTC, datetime
from typing import Any, Protocol

import numpy as np

from .model import GIRDER_TYPES, RACKS, Series, cell_pv, type_pv

ARCHIVER = "archappl6064.diamond.ac.uk"
TIMEOUT_S = 120


class DataSource(Protocol):
    def girder_history(self, rack: str) -> tuple[Series, Series]:
        """(GIRDER_CELL, GIRDER_TYPE) samples from first archived until now."""
        ...

    def fetch(self, pv: str, start: float, end: float) -> Series:
        """Raw samples of ``pv`` between epoch seconds ``start`` and ``end``."""
        ...


def iso_utc(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_get_data(payload: Any) -> Series:
    """Parse the archiver's getData.json response (a list with one PV entry)."""
    if not payload:
        return Series.empty()
    data = payload[0].get("data", [])
    t = np.array([d["secs"] + d.get("nanos", 0) * 1e-9 for d in data], dtype=float)
    v = np.array(
        [d["val"] if isinstance(d["val"], int | float) else math.nan for d in data],
        dtype=float,
    )
    return Series(t, v)


class ArchiverSource:
    def __init__(self, host: str = ARCHIVER) -> None:
        self.retrieval = f"http://{host}/retrieval/data/getData.json"
        self.mgmt = f"http://{host}/mgmt/bpl"

    def _get_json(self, url: str, **params: str) -> Any:
        full = f"{url}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(full, timeout=TIMEOUT_S) as resp:
            body = resp.read()
        return json.loads(body) if body.strip() else None

    def first_archived(self, pv: str) -> float | None:
        """When the archiver started archiving ``pv`` (None if it isn't)."""
        info = self._get_json(f"{self.mgmt}/getPVTypeInfo", pv=pv)
        created = info.get("creationTime") if isinstance(info, dict) else None
        if not created:
            return None
        return datetime.fromisoformat(str(created).replace("Z", "+00:00")).timestamp()

    def fetch(self, pv: str, start: float, end: float) -> Series:
        payload = self._get_json(
            self.retrieval, pv=pv, **{"from": iso_utc(start)}, to=iso_utc(end)
        )
        return parse_get_data(payload)

    def girder_history(self, rack: str) -> tuple[Series, Series]:
        pvs = cell_pv(rack), type_pv(rack)
        starts = [s for s in map(self.first_archived, pvs) if s is not None]
        if not starts:
            return Series.empty(), Series.empty()
        start, now = min(starts), time.time()
        return self.fetch(pvs[0], start, now), self.fetch(pvs[1], start, now)


# --------------------------------------------------------------------------- demo

DAY = 86400.0


def demo_bake_count(cell: int) -> int:
    """Bakes per vessel in the demo: 4, or 5 for cells 3, 7, 11, ..."""
    return 5 if cell % 4 == 3 else 4


def _demo_schedule() -> dict[str, list[tuple[int, int]]]:
    """(cell, girder type) baked on each rack, oldest first.

    Every vessel is baked ``demo_bake_count`` times in rounds; each round moves
    it to the next rack along, so its bakes are spread over all three racks.
    """
    rng = np.random.default_rng(0)
    vessels = [(c, t) for c in range(1, 25) for t in GIRDER_TYPES]
    order = [vessels[i] for i in rng.permutation(len(vessels))]
    schedule: dict[str, list[tuple[int, int]]] = {r: [] for r in RACKS}
    for k in range(max(map(demo_bake_count, range(1, 25)))):
        for i, v in enumerate(order):
            if k < demo_bake_count(v[0]):
                schedule[RACKS[(i + k) % 3]].append(v)
    return schedule
    return schedule


_DEMO_SCHEDULE = _demo_schedule()


class DemoSource:
    """Fake bakeouts: no network access, deterministic, roughly the right shape."""

    def __init__(self, now: float | None = None) -> None:
        self.now = time.time() if now is None else now

    def girder_history(self, rack: str) -> tuple[Series, Series]:
        rng = np.random.default_rng(zlib.crc32(rack.encode()))
        schedule = _DEMO_SCHEDULE.get(rack, [])
        t = 0.0  # shifted below so the last event is 2 days ago
        cell_ev: list[tuple[float, float]] = [(t, 0.0)]
        type_ev: list[tuple[float, float]] = [(t, 0.0)]
        for i, (cell, gtype) in enumerate(schedule):
            t += rng.uniform(0.2, 0.8) * DAY
            if rack == "BK02B" and i % 10 == 1:
                # operator typo: wrong cell for 30 s before correcting (debounced)
                cell_ev.append((t - 30, float(cell % 24 + 1)))
                type_ev.append((t - 25, float(gtype)))
            cell_ev.append((t, float(cell)))
            type_ev.append((t + 5, float(gtype)))  # type entered after cell
            if i == len(schedule) - 1 and rack == RACKS[0]:
                break  # last vessel on BK01B is still on bake
            t += rng.uniform(1.5, 3.0) * DAY
            cell_ev.append((t, 0.0))
            type_ev.append((t, 0.0))

        shift = self.now - 2 * DAY - max(cell_ev[-1][0], type_ev[-1][0])

        def series(ev: list[tuple[float, float]]) -> Series:
            arr = np.array(ev)
            return Series(arr[:, 0] + shift, arr[:, 1].copy())

        return series(cell_ev), series(type_ev)

    def fetch(self, pv: str, start: float, end: float) -> Series:
        rng = np.random.default_rng(zlib.crc32(pv.encode()))
        n = int(min(20000, max(200, (end - start) / 30)))
        t = np.linspace(start, end, n)
        x = (t - start) / max(end - start, 1.0)  # 0..1 through the bake
        # trapezoid: ramp up over first 15%, hold, ramp down over last 15%
        shape = np.clip(np.minimum(x / 0.15, (1 - x) / 0.15), 0, 1)
        if ":P" in pv:
            gauge = int(pv.split("IMG-")[1][:2])
            base = 1e-9 * gauge
            peak = 5e-6 / gauge
            outgas = peak * shape * np.exp(-3 * np.clip(x - 0.15, 0, None))
            v = (base + outgas + 1e-7 * (1 - x) ** 4) * np.exp(rng.normal(0, 0.02, n))
        else:
            setpoint = {"TMON01": 250.0, "TMON02": 200.0, "TMON03": 120.0}[pv[-6:]]
            setpoint += rng.uniform(-15, 15)
            v = 20 + (setpoint - 20) * shape + rng.normal(0, 0.3, n)
        return Series(t, v)


__all__ = ["ArchiverSource", "DataSource", "DemoSource", "GIRDER_TYPES"]
