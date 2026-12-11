"""Claim rules (CLAUDE.md §2): simulated data can never become Measured."""

import pytest

from backend.app.claims import Claim, SourceKind, data_claim

REAL = [SourceKind.SERIAL, SourceKind.MQTT]


def test_simulator_is_always_simulated():
    assert data_claim(SourceKind.SIMULATOR, real_test=True) is Claim.SIMULATED
    assert (
        data_claim(SourceKind.SIMULATOR, real_test=True, original_claim=Claim.MEASURED)
        is Claim.SIMULATED
    )


@pytest.mark.parametrize("source", REAL)
def test_measured_needs_real_source_real_firmware_and_operator_mark(source):
    assert data_claim(source, fw="1.0", real_test=True) is Claim.MEASURED
    assert data_claim(source, fw="1.0-mock", real_test=True) is Claim.SIMULATED
    assert data_claim(source, fw="MOCK", real_test=True) is Claim.SIMULATED


@pytest.mark.parametrize("source", REAL)
def test_unmarked_real_sensor_data_gets_no_claim(source):
    assert data_claim(source, fw="1.0") is None


def test_replay_keeps_the_original_claim():
    assert data_claim(SourceKind.REPLAY, original_claim=Claim.MEASURED) is Claim.MEASURED
    assert data_claim(SourceKind.REPLAY, original_claim=Claim.SIMULATED) is Claim.SIMULATED
    assert data_claim(SourceKind.REPLAY, real_test=True) is Claim.SIMULATED
