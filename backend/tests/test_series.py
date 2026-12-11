"""Derived signals, frames, downsampling."""

import math

import numpy as np

from backend.app.analytics.series import derive_one, downsample, jsonable
from backend.app.schema import Reading
from backend.app.sources.simulator import MotorModel
from backend.tests.helpers import frame_of


def reading(**fields) -> Reading:
    return Reading.from_payload({"device_id": "a", "ts": 1e9 + 1, **fields}, rx_ts=1e9 + 1)


def test_imbalance_is_nema_max_deviation_over_mean():
    d = derive_one(reading(ia=2.0, ib=2.2, ic=2.4))
    assert math.isclose(d["i_mean"], 2.2)
    assert math.isclose(d["imbalance_pct"], 0.2 / 2.2 * 100)


def test_what_cannot_be_computed_is_none_never_zero():
    assert derive_one(reading(ia=2.0))["imbalance_pct"] is None  # one phase only
    assert derive_one(reading(ia=0.0, ib=0.0, ic=0.0))["imbalance_pct"] is None  # stopped
    assert derive_one(reading(va=230.0))["i_mean"] is None
    assert derive_one(reading(temp_c=40.0))["temp_rise"] is None
    assert derive_one(reading(temp_c=40.0, temp_amb_c=25.0))["temp_rise"] == 15.0


def test_frame_keeps_missing_values_as_nan():
    frame = frame_of(MotorModel(), 130)
    assert len(frame) == 130 and frame.state[0] == "STARTING"
    assert np.isnan(frame.cols["pf"][110])  # stopped: no power factor
    assert frame.cols["p_w"][110] == 0


def test_downsample_averages_neighbours():
    frame = frame_of(MotorModel(duty_cycle=False), 3000)
    small, step = downsample(frame)
    assert (step, len(small)) == (3, 1000)
    assert abs(np.nanmean(small.cols["p_w"]) - np.nanmean(frame.cols["p_w"])) < 1
    assert small.ts[0] < small.ts[-1]
    same, step = downsample(frame_of(MotorModel(), 100))
    assert step == 1 and len(same) == 100


def test_jsonable_turns_nan_into_null():
    assert jsonable(np.array([1.23456, np.nan]), 2) == [1.23, None]
