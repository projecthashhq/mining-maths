"""Mining formulas for people who run ASIC miners. See README.md for units, derivations and limits.

    >>> from mining_maths import coins_per_day
    >>> round(coins_per_day(200e12, 134_676_186_573_114, 3.1516), 8)
    9.415e-05
"""
from .chain import (RetargetEstimate, estimate_retarget, next_halving_height, retarget_change, subsidy_at_height)
from .income import (COINS, Coin, break_even_rate, break_even_rate_from_hashprice, coins_per_day,
                     expected_blocks_per_day, hashprice, income_factor, payback_days, payback_table,
                     power_cost_per_day)
from .luck import (chance_of_block, days_until_chance, expected_shares, hashrate_from_shares, pool_estimate_spread)
from .site import (CircuitCheck, HostingCost, air_density_at, airflow_cfm, circuit_check, heat_btu_per_hour,
                   hosting_cost, temperature_rise_c)
from .units import format_hashrate, joules_per_terahash, parse_hashrate, watts_from_efficiency

__version__ = "1.0.0"

__all__ = [
    "COINS", "CircuitCheck", "Coin", "HostingCost", "RetargetEstimate", "air_density_at", "airflow_cfm",
    "break_even_rate", "break_even_rate_from_hashprice", "chance_of_block", "circuit_check", "coins_per_day",
    "days_until_chance", "estimate_retarget", "expected_blocks_per_day", "expected_shares", "format_hashrate",
    "hashprice", "hashrate_from_shares", "heat_btu_per_hour", "hosting_cost", "income_factor",
    "joules_per_terahash", "next_halving_height", "parse_hashrate", "payback_days", "payback_table",
    "pool_estimate_spread", "power_cost_per_day", "retarget_change", "subsidy_at_height", "temperature_rise_c",
    "watts_from_efficiency",
]
