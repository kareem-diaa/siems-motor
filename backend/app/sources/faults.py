"""Fault definitions for the simulator: what can be injected and how it ramps in."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.schema import MEASUREMENT_FIELDS

# Largest effect of each fault, reached at severity 1 (BUILD_PLAN P0.6)
BEARING_VIB_GAIN = 4.0  # vibration × (1 + 4) = ×5
BEARING_CURRENT_GAIN = 0.06
BEARING_RPM_DROP = 0.01
BEARING_TEMP_C = 12.0
VENT_TEMP_C = 20.0
VENT_TAU_GAIN = 0.5  # hotter and slower to settle
IMBALANCE_VOLT_DROP = 0.05
IMBALANCE_CURRENT = (0.08, -0.15, 0.07)  # NEMA current imbalance ≈ 15 %
IDLE_LOAD = 0.10


class FaultType(StrEnum):
    """Faults the simulator can produce."""

    BEARING_FRICTION = "bearing_friction"
    BLOCKED_VENTILATION = "blocked_ventilation"
    PHASE_IMBALANCE = "phase_imbalance"
    IDLE_RUNNING = "idle_running"
    SENSOR_DROPOUT = "sensor_dropout"


class Fault(BaseModel):
    """A fault request. For sensor_dropout, severity is the share of readings that go missing."""

    model_config = ConfigDict(extra="forbid")

    type: FaultType
    severity: float = Field(ge=0, le=1)
    ramp_s: float = Field(default=20, ge=0, le=3600, description="simulated seconds")
    fields: list[str] = Field(default=["vib_rms", "temp_c"], description="sensor_dropout only")

    @field_validator("fields")
    @classmethod
    def _known_fields(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(MEASUREMENT_FIELDS))
        if unknown or not value:
            raise ValueError(f"choose from {MEASUREMENT_FIELDS}, got {unknown or 'nothing'}")
        return value

    def level(self, elapsed_s: float) -> float:
        """Severity reached after `elapsed_s` simulated seconds of ramping."""
        if self.ramp_s == 0:
            return self.severity
        return self.severity * min(1.0, elapsed_s / self.ramp_s)
