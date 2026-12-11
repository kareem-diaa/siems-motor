"""Settings, read from SIEMS_* environment variables or a local .env file."""

from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_SPEEDS = (1, 10, 60)


class Settings(BaseSettings):
    """Runtime configuration. Every field maps to SIEMS_<FIELD_NAME>."""

    model_config = SettingsConfigDict(
        env_prefix="SIEMS_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    source: Literal["simulator", "replay", "serial", "mqtt"] = "simulator"
    db_path: Path = Path("data/siems.db")

    sim_speed: int = 1
    sim_seed: int = 42
    sim_mode: Literal["duty_cycle", "continuous"] = "duty_cycle"

    # Nameplate current used for the motor-state tag. None = the simulator's placeholder.
    # TODO(VERIFY): set it to the real lab motor's rated current.
    motor_rated_a: float | None = None

    serial_port: str = "COM3"
    serial_baud: int = 115200

    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883

    @field_validator("sim_speed")
    @classmethod
    def _check_speed(cls, value: int) -> int:
        if value not in SIM_SPEEDS:
            raise ValueError(f"SIEMS_SIM_SPEED must be one of {SIM_SPEEDS}")
        return value

    @property
    def models_dir(self) -> Path:
        """Where trained models are saved (next to the database)."""
        return self.db_file.parent / "models"

    @property
    def db_file(self) -> Path:
        """Database path; relative paths are resolved from the repo root."""
        return self.db_path if self.db_path.is_absolute() else REPO_ROOT / self.db_path
