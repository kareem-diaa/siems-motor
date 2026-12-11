"""Claim labels and the rules that assign them (CLAUDE.md §2)."""

from enum import StrEnum


class SourceKind(StrEnum):
    """Where readings come from."""

    SIMULATOR = "simulator"
    REPLAY = "replay"
    SERIAL = "serial"
    MQTT = "mqtt"


class Claim(StrEnum):
    """The label every displayed or exported number carries."""

    MEASURED = "Measured"
    SIMULATED = "Simulated"
    PROJECTED = "Projected"
    TARGETED = "Targeted"


def is_mock_firmware(fw: str | None) -> bool:
    """True for firmware builds that invent their sensor values."""
    return fw is not None and "mock" in fw.lower()


def data_claim(
    source: SourceKind,
    *,
    fw: str | None = None,
    real_test: bool = False,
    original_claim: Claim | None = None,
) -> Claim | None:
    """Label for data arriving from a source.

    Measured needs all three: a serial/MQTT source, non-mock firmware and an operator who
    marked the session as a real test. A replay keeps the label of the original recording.

    Returns None for real-sensor data that nobody marked as a real test: it is neither
    Measured nor Simulated, so the UI shows "—" until a real-test session is started.
    """
    if source is SourceKind.SIMULATOR or is_mock_firmware(fw):
        return Claim.SIMULATED
    if source is SourceKind.REPLAY:
        return original_claim or Claim.SIMULATED
    return Claim.MEASURED if real_test else None
