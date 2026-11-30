import numpy as np

from dls_bakeout_aa_viewer.model import Series
from dls_bakeout_aa_viewer.periods import BakePeriod, find_periods


def s(*pairs: tuple[float, float]) -> Series:
    return Series(np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs]))


def test_simple_period_ends_on_change():
    cell = s((0, 0), (100, 3), (1000, 0))
    gtype = s((0, 0), (105, 2), (1000, 0))
    assert find_periods("BK01B", cell, gtype, 3, 2, now=5000) == [
        BakePeriod("BK01B", 105, 1000)
    ]


def test_ongoing_period_ends_now():
    cell = s((0, 3))
    gtype = s((0, 2))
    assert find_periods("BK02B", cell, gtype, 3, 2, now=500) == [
        BakePeriod("BK02B", 0, 500, ongoing=True)
    ]


def test_gap_with_same_value_is_merged():
    # a disconnect: later sample repeats the same value -> one period
    cell = s((0, 3), (300, 3), (900, 3), (1000, 5))
    gtype = s((0, 2), (900, 2))
    assert find_periods("BK01B", cell, gtype, 3, 2, now=5000) == [
        BakePeriod("BK01B", 0, 1000)
    ]


def test_explicit_change_splits_period():
    cell = s((0, 3), (300, 4), (400, 3), (1000, 0))
    gtype = s(
        (0, 2),
    )
    assert find_periods("BK01B", cell, gtype, 3, 2, now=5000) == [
        BakePeriod("BK01B", 0, 300),
        BakePeriod("BK01B", 400, 1000),
    ]


def test_short_match_is_debounced():
    cell = s((0, 3), (30, 4))
    gtype = s(
        (0, 2),
    )
    assert find_periods("BK01B", cell, gtype, 3, 2, now=5000) == []
    assert find_periods("BK01B", cell, gtype, 4, 2, now=5000) == [
        BakePeriod("BK01B", 30, 5000, ongoing=True)
    ]


def test_float_cell_rounded_and_empty_history():
    cell = s((0, 3.0000001))
    gtype = s((0, 2))
    assert len(find_periods("BK01B", cell, gtype, 3, 2, now=100)) == 1
    assert find_periods("BK01B", Series.empty(), gtype, 3, 2, now=100) == []


def test_value_at_holds_previous_sample():
    series = s((10, 1.0), (20, 2.0))
    assert np.isnan(series.value_at(5))
    assert series.value_at(10) == 1.0
    assert series.value_at(19.9) == 1.0
    assert series.value_at(25) == 2.0


def test_step_xy_holds_values_to_end():
    from dls_bakeout_aa_viewer.model import step_xy

    # single sample from before the period: flat line across the whole period
    x, y = step_xy(s((50, 999.9)), 100, 400)
    assert x.tolist() == [100, 400] and y.tolist() == [999.9, 999.9]
    # steps hold until the next sample; samples after end are dropped
    x, y = step_xy(s((100, 1), (200, 2), (500, 3)), 100, 400)
    assert x.tolist() == [100, 200, 200, 400]
    assert y.tolist() == [1, 1, 2, 2]
    assert len(step_xy(Series.empty(), 0, 1)[0]) == 0
