"""Claim rules (CLAUDE.md §2): simulated data can never become Measured."""

import pytest

from backend.app.claims import Claim, SourceKind, data_claim

REAL = [SourceKind.SERIAL, SourceKind.MQTT]


def test_simulator_is_always_simulated():
    assert data_claim(SourceKind.SIMULATOR) is Claim.SIMULATED
    assert data_claim(SourceKind.SIMULATOR, original_claim=Claim.MEASURED) is Claim.SIMULATED


@pytest.mark.parametrize("source", REAL)
def test_real_source_with_real_firmware_is_always_measured(source):
    assert data_claim(source, fw="1.0") is Claim.MEASURED
    assert data_claim(source) is Claim.MEASURED


@pytest.mark.parametrize("source", REAL)
def test_mock_firmware_is_simulated(source):
    assert data_claim(source, fw="1.0-mock") is Claim.SIMULATED
    assert data_claim(source, fw="MOCK") is Claim.SIMULATED


def test_replay_keeps_the_original_claim():
    assert data_claim(SourceKind.REPLAY, original_claim=Claim.MEASURED) is Claim.MEASURED
    assert data_claim(SourceKind.REPLAY, original_claim=Claim.SIMULATED) is Claim.SIMULATED
    assert data_claim(SourceKind.REPLAY) is Claim.SIMULATED
