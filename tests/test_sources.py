from dls_bakeout_aa_viewer.model import (
    CELLS,
    GIRDER_TYPES,
    RACKS,
    pressure_pvs,
    temp_pv,
)
from dls_bakeout_aa_viewer.periods import find_periods
from dls_bakeout_aa_viewer.sources import (
    DAY,
    DemoSource,
    demo_bake_count,
    iso_utc,
    parse_get_data,
)


def test_parse_get_data():
    payload = [
        {
            "meta": {"name": "BK01B-VA-IMG-01:P"},
            "data": [
                {"secs": 100, "nanos": 500_000_000, "val": 1e-8, "severity": 0},
                {"secs": 200, "nanos": 0, "val": 2e-8, "severity": 0},
            ],
        }
    ]
    series = parse_get_data(payload)
    assert series.t.tolist() == [100.5, 200.0]
    assert series.v.tolist() == [1e-8, 2e-8]
    assert len(parse_get_data([])) == 0


def test_iso():
    assert iso_utc(0.25) == "1970-01-01T00:00:00.250Z"


def test_pv_names():
    assert pressure_pvs("BK02B")[-1] == "BK02B-VA-IMG-04:P"
    assert temp_pv("BK03B", 9, "TMON03") == "BK03B-VA-PID-09:TMON03"


def test_demo_every_vessel_baked_at_least_4_times_on_all_racks():
    demo = DemoSource()
    history = {rack: demo.girder_history(rack) for rack in RACKS}
    ongoing = 0
    for cell in CELLS:
        for gtype in GIRDER_TYPES:
            periods = [
                p
                for rack in RACKS
                for p in find_periods(rack, *history[rack], cell, gtype, demo.now)
            ]
            # typos on BK02B are debounced away, so counts are exact
            assert len(periods) == demo_bake_count(cell) >= 4, (cell, gtype)
            assert {p.rack for p in periods} == set(RACKS)
            assert all(p.end <= demo.now and p.duration > DAY for p in periods)
            ongoing += sum(p.ongoing for p in periods)
    assert ongoing == 1


def test_demo_fetch_shapes():
    demo = DemoSource(now=1e9)
    p = demo.fetch("BK01B-VA-IMG-01:P", 0, 86400)
    t = demo.fetch("BK01B-VA-PID-01:TMON01", 0, 86400)
    assert len(p) == len(t) > 0
    assert (p.v > 0).all()
    assert t.v.max() > 200
