"""The place a machine runs in: circuits, heat, airflow and a hosting bill."""
from __future__ import annotations

import math
from typing import NamedTuple

from .income import DAYS_PER_MONTH
from .units import _fraction, _positive

US_CONTINUOUS_LOAD = 0.8  # NEC 210.20(A): breaker rating at least 125 % of a load that runs 3 hours or more; 1/1.25
BTU_PER_HOUR_PER_WATT = 3600 / 1055.05585262  # 3.41214; 1 BTU (International Table) = 1055.05585262 J
AIR_DENSITY = 1.204  # kg/m3 for dry air at 20 C and 101.325 kPa
AIR_HEAT_CAPACITY = 1006.0  # J per kg per K
CFM_PER_M3_S = 60 / 0.3048**3  # 2,118.88 cubic feet per minute


class CircuitCheck(NamedTuple):
    amps_per_machine: float
    usable_amps: float
    machines_that_fit: int
    load_share: float  # total draw of the machines asked about, as a share of the breaker rating
    fits: bool


def circuit_check(watts: float, volts: float, breaker_amps: float, machines: int = 1,
                  continuous_share: float = US_CONTINUOUS_LOAD, power_factor: float = 1.0) -> CircuitCheck:
    """Current per machine and how many fit on one single-phase circuit. An electrician decides, not this function.

    amps = watts / (volts * power factor); usable amps = breaker rating * continuous share
    """
    for name, value in (("watts", watts), ("volts", volts), ("breaker_amps", breaker_amps), ("machines", machines),
                        ("continuous_share", continuous_share), ("power_factor", power_factor)):
        _positive(name, value)
    _fraction("continuous_share", continuous_share)
    _fraction("power_factor", power_factor)
    amps = watts / (volts * power_factor)
    usable = breaker_amps * continuous_share
    tolerance = 1e-9  # 80 % of 20 A must fit a load of exactly 16 A despite floating point
    return CircuitCheck(amps, usable, math.floor(usable / amps + tolerance), amps * machines / breaker_amps,
                        amps * machines <= usable + tolerance)


def heat_btu_per_hour(watts: float) -> float:
    """A miner turns practically all its power into heat: BTU/h = watts * 3.41214."""
    return watts * BTU_PER_HOUR_PER_WATT


def air_density_at(altitude_m: float) -> float:
    """Density of 20 C air at an altitude, from the standard-atmosphere pressure (valid to 11,000 m)."""
    if not -500 <= altitude_m <= 11_000:
        raise ValueError(f"altitude must be between -500 and 11,000 m, got {altitude_m}")
    return AIR_DENSITY * math.pow(1 - 2.25577e-5 * altitude_m, 5.25588)


def airflow_cfm(watts: float, rise_c: float, density: float = AIR_DENSITY) -> float:
    """Air needed to carry the heat away with a given temperature rise from intake to exhaust.

    m3/s = watts / (density * 1006 J/kgK * rise). At sea level that is about 1.75 * watts / rise in C,
    or 3.15 * watts / rise in F, in cubic feet per minute.
    """
    _positive("rise_c", rise_c)
    return watts / (density * AIR_HEAT_CAPACITY * rise_c) * CFM_PER_M3_S


def temperature_rise_c(watts: float, cfm: float, density: float = AIR_DENSITY) -> float:
    """How much warmer the air leaves than it enters at a given airflow: airflow_cfm solved for the rise."""
    _positive("cfm", cfm)
    return watts / (density * AIR_HEAT_CAPACITY * cfm / CFM_PER_M3_S)


class HostingCost(NamedTuple):
    kwh: float
    energy: float
    fees: float
    total: float
    all_in_rate: float  # total divided by kWh: the figure to compare offers with, and to use as your power price


def hosting_cost(watts: float, rate_per_kwh: float, monthly_fee: float = 0.0, machines: int = 1,
                 uptime: float = 1.0, days: float = DAYS_PER_MONTH) -> HostingCost:
    """A month at a hosting site: kW * 24 * days * uptime * rate + fee per machine."""
    _positive("watts", watts)
    _positive("uptime", uptime)
    _positive("days", days)
    _positive("machines", machines)
    _fraction("uptime", uptime)
    kwh = watts / 1000 * 24 * days * uptime * machines
    fees = monthly_fee * machines
    energy = kwh * rate_per_kwh
    return HostingCost(kwh, energy, fees, energy + fees, (energy + fees) / kwh)
