"""Physics-lite simulator of a 3-phase induction motor. Its output is always Simulated.

`MotorModel` is the plain, synchronous physics: one call to `step()` is one simulated second.
`SimulatorSource` plays it in real time, ×10 or ×60. Tests use `MotorModel` directly, so they
never wait for the wall clock.
"""

import asyncio
import math
import random
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass

from backend.app.claims import Claim, SourceKind
from backend.app.schema import Reading
from backend.app.sources import faults as f
from backend.app.sources.base import Source
from backend.app.sources.faults import Fault, FaultType

STEP_S = 1.0
FW = "sim-1.0"


@dataclass(frozen=True)
class MotorProfile:
    """Nameplate of the simulated motor."""

    name: str
    rated_kw: float
    rated_v_ll: float
    connection: str
    rated_i: float
    rated_rpm: float
    sync_rpm: float
    rated_pf: float
    freq: float
    verified: bool


# TODO(VERIFY): placeholder nameplate approved by Kareem until the real one arrives
# (kW, V, A, rpm, star/delta). rated_pf is an assumption too.
LAB_MOTOR = MotorProfile(
    name="SUTech lab motor",
    rated_kw=1.1,
    rated_v_ll=400,
    connection="star",
    rated_i=2.5,
    rated_rpm=1450,
    sync_rpm=1500,
    rated_pf=0.80,
    freq=50.0,
    verified=False,
)

# One duty cycle: (phase, seconds, load fraction). The light tail stays above the idle limits
# (40 % of loaded power, 20 s), so a healthy cycle never looks like idle running.
DUTY_CYCLE = (("start", 5, 0.90), ("loaded", 80, 0.90), ("light", 15, 0.50), ("stopped", 20, 0.0))
CYCLE_S = sum(seconds for _, seconds, _ in DUTY_CYCLE)
MODES = ("duty_cycle", "continuous")

# Start-up, one entry per second: (current ÷ rated current, power factor, speed ÷ loaded speed)
INRUSH = ((5.0, 0.45, 0.25), (4.0, 0.50, 0.60), (2.5, 0.60, 0.88), (1.4, 0.72, 0.97), (1.05, 0.77, 1.0))

NO_LOAD_POWER_FRAC = 0.08  # of rated input power
NO_LOAD_REACTIVE_FRAC = 0.82  # of rated reactive power: magnetising current barely changes
PHASE_SPREAD = (1.004, 0.997, 0.999)  # small natural difference between phases
AMBIENT_C = 25.0
RATED_TEMP_RISE_C = 35.0
THERMAL_TAU_S = 600.0


class MotorModel:
    """Deterministic motor physics on a virtual clock (same seed → same data)."""

    def __init__(
        self,
        profile: MotorProfile = LAB_MOTOR,
        *,
        seed: int = 42,
        start_ts: float = 1_765_450_000.0,
        duty_cycle: bool = True,
    ) -> None:
        self.profile = profile
        self.duty_cycle = duty_cycle
        self.start_ts = start_ts
        self.t = 0.0  # simulated seconds since start
        self._rng = random.Random(seed)
        self._seq = 0
        self._energy_kwh = 0.0
        self._temp_c = AMBIENT_C + self._warm_rise()
        self._faults: dict[FaultType, tuple[Fault, float]] = {}  # fault, simulated start time

    @property
    def faults(self) -> list[Fault]:
        """Faults currently injected."""
        return [fault for fault, _ in self._faults.values()]

    def inject(self, fault: Fault) -> None:
        """Start a fault now; a second one of the same type replaces the first."""
        self._faults[fault.type] = (fault, self.t)

    def clear_faults(self) -> None:
        """Remove every fault. The temperature then recovers at its natural pace."""
        self._faults.clear()

    @property
    def mode(self) -> str:
        """`duty_cycle` (start, loaded, light, stop, repeat) or `continuous` (steady loaded run)."""
        return "duty_cycle" if self.duty_cycle else "continuous"

    def set_mode(self, mode: str) -> None:
        """Switch mode. The clock and the temperature carry on."""
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.duty_cycle = mode == "duty_cycle"

    def _level(self, fault_type: FaultType) -> float:
        """Current strength of a fault, 0 when it is not injected."""
        if fault_type not in self._faults:
            return 0.0
        fault, started = self._faults[fault_type]
        return fault.level(self.t - started)

    def step(self) -> dict:
        """Advance one simulated second and return one schema v1 payload."""
        p = self.profile
        phase, phase_t, load = self._duty_point()
        running = phase != "stopped"

        bearing = self._level(FaultType.BEARING_FRICTION)
        imbalance = self._level(FaultType.PHASE_IMBALANCE)
        idle = self._level(FaultType.IDLE_RUNNING)

        volts = self._voltages()
        volts[1] *= 1 - f.IMBALANCE_VOLT_DROP * imbalance
        pf = 0.0
        amps = [0.0, 0.0, 0.0]
        rpm = 0.0
        vib = 0.002

        if running:
            load += (f.IDLE_LOAD - load) * idle
            load = max(0.0, load + 0.02 * math.sin(self.t / 7) + self._noise(0.005))
            current, pf = self._operating_point(load)
            rpm = p.sync_rpm - (p.sync_rpm - p.rated_rpm) * load
            vib = 0.03 + 0.022 * load
            if phase == "start":
                factor, pf, speed = INRUSH[int(phase_t)]
                current, rpm, vib = factor * p.rated_i, rpm * speed, vib * 1.6
            current *= 1 + f.BEARING_CURRENT_GAIN * bearing
            rpm *= 1 - f.BEARING_RPM_DROP * bearing
            vib *= 1 + f.BEARING_VIB_GAIN * bearing
            amps = [
                current * spread * (1 + shift * imbalance) * (1 + self._noise(0.004))
                for spread, shift in zip(PHASE_SPREAD, f.IMBALANCE_CURRENT)
            ]
            rpm += self._noise(1.0)

        va = sum(v * i for v, i in zip(volts, amps))
        p_w = pf * va
        self._energy_kwh += p_w * STEP_S / 3.6e6
        self._heat(sum(amps) / 3)

        payload = {
            "device_id": "sim-1",
            "ts": self.start_ts + self.t,
            "va": round(volts[0], 1),
            "vb": round(volts[1], 1),
            "vc": round(volts[2], 1),
            "ia": round(amps[0], 3),
            "ib": round(amps[1], 3),
            "ic": round(amps[2], 3),
            "p_w": round(p_w, 1),
            "freq": round(p.freq + self._noise(0.01), 2),
            "energy_kwh": round(self._energy_kwh, 6),
            "rpm": round(rpm),
            "vib_rms": round(vib * (1 + self._noise(0.04)), 4),
            "temp_c": round(self._temp_c + self._noise(0.05), 2),
            "temp_amb_c": round(AMBIENT_C + self._noise(0.05), 2),
            "seq": self._seq,
            "fw": FW,
        }
        if running:
            payload["pf"] = round(pf, 3)  # undefined without current, so omitted when stopped
        self._drop_sensors(payload)
        self.t += STEP_S
        self._seq += 1
        return payload

    def _duty_point(self) -> tuple[str, float, float]:
        """Current phase of the cycle: (name, seconds into it, load fraction)."""
        if not self.duty_cycle:
            return "loaded", self.t, 0.90
        t = self.t % CYCLE_S
        for name, seconds, load in DUTY_CYCLE:
            if t < seconds:
                return name, t, load
            t -= seconds
        raise AssertionError("unreachable: t is always inside the cycle")

    def _operating_point(self, load: float) -> tuple[float, float]:
        """Steady-state (phase current, power factor) at a load fraction."""
        p = self.profile
        v_phase = p.rated_v_ll / math.sqrt(3)
        s_rated = 3 * v_phase * p.rated_i
        p_rated = s_rated * p.rated_pf
        q_rated = s_rated * math.sqrt(1 - p.rated_pf**2)
        active = p_rated * (NO_LOAD_POWER_FRAC + (1 - NO_LOAD_POWER_FRAC) * load)
        reactive = q_rated * (NO_LOAD_REACTIVE_FRAC + (1 - NO_LOAD_REACTIVE_FRAC) * load**2)
        apparent = math.hypot(active, reactive)
        return apparent / (3 * v_phase), active / apparent

    def _voltages(self) -> list[float]:
        nominal = self.profile.rated_v_ll / math.sqrt(3) + 0.8 * math.sin(self.t / 97)
        return [nominal + offset + self._noise(0.3) for offset in (0.4, -0.5, 0.1)]

    def _steady_rise(self, current: float) -> float:
        """Final temperature rise at a current (copper loss ∝ I², inrush limited)."""
        return RATED_TEMP_RISE_C * min(current / self.profile.rated_i, 1.5) ** 2

    def _warm_rise(self) -> float:
        """Average rise over a cycle, so a run starts with an already warm motor."""
        if not self.duty_cycle:
            return self._steady_rise(self._operating_point(0.90)[0])
        total = sum(
            seconds * self._steady_rise(self._operating_point(load)[0])
            for _, seconds, load in DUTY_CYCLE
            if load > 0
        )
        return total / CYCLE_S

    def _heat(self, current: float) -> None:
        """First-order thermal model. Fault heat only builds up while the motor runs."""
        vent = self._level(FaultType.BLOCKED_VENTILATION)
        bearing = self._level(FaultType.BEARING_FRICTION)
        # BEARING_TEMP_C is the whole rise, so take the bearing's extra current back out here
        target = AMBIENT_C + self._steady_rise(current / (1 + f.BEARING_CURRENT_GAIN * bearing))
        if current > 0:
            target += f.VENT_TEMP_C * vent + f.BEARING_TEMP_C * bearing
        tau = THERMAL_TAU_S * (1 + f.VENT_TAU_GAIN * vent)
        self._temp_c += (target - self._temp_c) * STEP_S / tau

    def _drop_sensors(self, payload: dict) -> None:
        """Sensor dropout: remove fields, as a device with a dead sensor would."""
        level = self._level(FaultType.SENSOR_DROPOUT)
        if level == 0:
            return
        fault, _ = self._faults[FaultType.SENSOR_DROPOUT]
        for field in fault.fields:
            if self._rng.random() < level:
                payload.pop(field, None)

    def _noise(self, sigma: float) -> float:
        return self._rng.gauss(0.0, sigma)


class SimulatorSource(Source):
    """Plays a MotorModel at ×1, ×10 or ×60."""

    kind = SourceKind.SIMULATOR

    def __init__(self, *, seed: int = 42, speed: int = 1, mode: str = "duty_cycle") -> None:
        self.speed = speed
        self._seed = seed
        self._running = False
        self.model = MotorModel(seed=seed, duty_cycle=mode == "duty_cycle")

    @property
    def claim(self) -> Claim:
        return Claim.SIMULATED

    @property
    def profile(self) -> dict:
        """Nameplate for the UI."""
        return asdict(self.model.profile)

    async def start(self) -> None:
        self.model = MotorModel(
            seed=self._seed, start_ts=float(int(time.time())), duty_cycle=self.model.duty_cycle
        )
        self._running = True

    async def stop(self) -> None:
        self._running = False

    async def __aiter__(self) -> AsyncIterator[Reading]:
        next_at = time.monotonic()
        while self._running:
            yield Reading.from_payload(self.model.step(), rx_ts=time.time())
            next_at += STEP_S / self.speed
            delay = next_at - time.monotonic()
            if delay < -1.0:  # the laptop slept or stalled: carry on from now, don't burst
                next_at, delay = time.monotonic(), 0.0
            await asyncio.sleep(max(0.0, delay))
