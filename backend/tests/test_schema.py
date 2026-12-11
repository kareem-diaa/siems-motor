"""Schema v1 validation (CLAUDE.md §5)."""

import json
import re
from math import isclose
from pathlib import Path

import pytest

from backend.app.schema import SCHEMA_FIELDS, Reading

ROOT = Path(__file__).resolve().parents[2]
RX = 1_800_000_000.0


def example_line(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    return re.search(r'^\{"device_id":"lab-motor-1".*\}$', text, re.M).group(0)


def test_example_is_identical_everywhere_and_physically_consistent():
    line = example_line("CLAUDE.md")
    assert example_line("TEAM_WHATSAPP.md") == line
    assert example_line("docs/SCHEMA.md") == line
    r = Reading.from_line(line, RX)
    assert isclose(r.pf, r.p_w / (r.va * r.ia + r.vb * r.ib + r.vc * r.ic), abs_tol=0.001)
    assert r.to_message() == json.loads(line)


def test_current_only_message_leaves_everything_else_missing():
    r = Reading.from_payload({"device_id": "iskra-test-1", "ts": RX, "ia": 12.3, "ib": None}, RX)
    assert r.ia == 12.3
    assert r.ib is None and r.p_w is None
    assert set(r.to_message()) == {"device_id", "ts", "ia"}


def test_uptime_timestamp_uses_receive_time():
    r = Reading.from_payload({"device_id": "a", "ts": 12.5}, RX)
    assert (r.ts, r.ts_source) == (RX, "rx")
    r = Reading.from_payload({"device_id": "a", "ts": 1_765_450_000.0}, RX)
    assert (r.ts, r.ts_source) == (1_765_450_000.0, "device")


def test_unknown_and_backend_only_keys_go_to_extras():
    r = Reading.from_payload({"device_id": "a", "ts": RX, "foo": 1, "rx_ts": 5, "extras": 2}, RX)
    assert r.extras == {"foo": 1, "rx_ts": 5, "extras": 2}
    assert r.rx_ts == RX


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[1,2]",
        '{"ts":1765450000}',
        '{"device_id":"a"}',
        '{"device_id":"","ts":1765450000}',
        '{"device_id":"a","ts":1765450000,"ia":"2.4"}',
        '{"device_id":"a","ts":1765450000,"ia":true}',
        '{"device_id":"a","ts":1765450000,"ia":NaN}',
        '{"device_id":"a","ts":1765450000,"ia":-1}',
        '{"device_id":"a","ts":1765450000,"pf":1.2}',
        b'{"device_id":"\xff","ts":1765450000}',
        '{"device_id":"a","ts":1765450000,"x":"' + "y" * 512 + '"}',
    ],
)
def test_bad_lines_raise_value_error(line):
    with pytest.raises(ValueError):
        Reading.from_line(line, RX)


def test_field_order_is_locked():
    assert ",".join(SCHEMA_FIELDS) == (
        "device_id,ts,va,vb,vc,ia,ib,ic,p_w,pf,freq,energy_kwh,"
        "rpm,vib_rms,temp_c,temp_amb_c,seq,fw"
    )
