"""Expected coins, revenue, break-even power price and payback.

All results are averages over a long time at the inputs you give. They are estimates, not forecasts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .units import _fraction, _positive

SECONDS_PER_DAY = 86_400
DAYS_PER_MONTH = 365.25 / 12  # 30.4375, the average month


@dataclass(frozen=True)
class Coin:
    """A network whose difficulty convention was checked in its own node software."""

    name: str
    ticker: str
    algorithm: str
    hashes_per_difficulty: float  # expected hashes (or solutions) per block at difficulty 1
    rate_unit: str  # "H" or "Sol"
    price_unit: float  # hashrate that hashprice is quoted for, in H/s or Sol/s
    source: str


# Difficulty 1 is the network's easiest target, T1. A hash is a random 256-bit number, so one try succeeds with
# probability T1 / 2^256 and a block at difficulty D takes D * 2^256 / T1 tries on average.
#   Bitcoin, Litecoin, Dogecoin: T1 = 0xffff * 2^208. 2^256 / T1 = 2^48 / 65535 = 4,295,032,833.
#       The usual shorthand is 2^32 = 4,294,967,296, which is 0.0015 % lower. This package uses the shorthand,
#       as most calculators and pools do.
#   Zcash: T1 = 0x07ffff * 2^224. 2^256 / T1 = 2^32 / 524287 = 8,192.0 solutions.
#   Kaspa: T1 = 2^255 - 1. 2^256 / T1 = 2.
COINS = {
    coin.name: coin
    for coin in (
        Coin("bitcoin", "BTC", "sha256", 2.0**32, "H", 1e15,
             "https://github.com/bitcoin/bitcoin/blob/master/src/rpc/blockchain.cpp (GetDifficulty)"),
        Coin("litecoin", "LTC", "scrypt", 2.0**32, "H", 1e9,
             "https://github.com/litecoin-project/litecoin/blob/master/src/rpc/blockchain.cpp (GetDifficulty)"),
        Coin("dogecoin", "DOGE", "scrypt", 2.0**32, "H", 1e9,
             "https://github.com/dogecoin/dogecoin/blob/master/src/rpc/blockchain.cpp (GetDifficulty)"),
        Coin("zcash", "ZEC", "equihash", 2.0**32 / 0x7FFFF, "Sol", 1e3,
             "https://github.com/zcash/zcash/blob/master/src/chainparams.cpp (powLimit)"),
        Coin("kaspa", "KAS", "kheavyhash", 2.0, "H", 1e12,
             "https://github.com/kaspanet/rusty-kaspa/blob/master/consensus/core/src/config/params.rs "
             "(MAX_DIFFICULTY_TARGET)"),
    )
}
BITCOIN = COINS["bitcoin"]


def expected_blocks_per_day(hashrate: float, difficulty: float, coin: Coin = BITCOIN) -> float:
    """Blocks a machine finds per day on average.

    blocks/day = hashrate * 86,400 / (difficulty * hashes per difficulty)
    """
    _positive("hashrate", hashrate)
    _positive("difficulty", difficulty)
    return hashrate * SECONDS_PER_DAY / (difficulty * coin.hashes_per_difficulty)


def coins_per_day(hashrate: float, difficulty: float, reward: float, coin: Coin = BITCOIN,
                  pool_fee: float = 0.0, uptime: float = 1.0) -> float:
    """Coins per day = blocks/day * reward per block * uptime * (1 - pool fee).

    reward is what the miner is paid per block: subsidy plus fees, without any part that goes to a development
    fund. pool_fee and uptime are fractions (0.02 is 2 %).
    """
    _fraction("pool_fee", pool_fee)
    _fraction("uptime", uptime)
    return expected_blocks_per_day(hashrate, difficulty, coin) * reward * uptime * (1 - pool_fee)


def hashprice(difficulty: float, reward: float, price: float, coin: Coin = BITCOIN) -> float:
    """Money earned per day by one unit of hashrate before pool fee and power.

    The unit is coin.price_unit: 1 PH/s for Bitcoin, 1 GH/s for Scrypt, 1 kSol/s for Zcash, 1 TH/s for Kaspa.
    """
    return coins_per_day(coin.price_unit, difficulty, reward, coin) * price


def power_cost_per_day(watts: float, rate_per_kwh: float, uptime: float = 1.0) -> float:
    """watts / 1000 * 24 h * uptime * price per kWh. Assumes the machine draws nothing while it is off."""
    _fraction("uptime", uptime)
    return watts / 1000 * 24 * uptime * rate_per_kwh


def break_even_rate(revenue_per_day: float, watts: float, uptime: float = 1.0) -> float:
    """Electricity price per kWh at which power costs exactly what the machine earns.

    revenue_per_day must already include the same uptime and the pool fee, so uptime cancels out.
    """
    _positive("watts", watts)
    _positive("uptime", uptime)
    return revenue_per_day / (watts / 1000 * 24 * uptime)


def break_even_rate_from_hashprice(hashprice_per_ph: float, j_per_th: float, pool_fee: float = 0.0) -> float:
    """The same answer from two numbers: hashprice * (1 - fee) / (24 * J/TH), with hashprice per PH/s per day.

    1 PH/s at E J/TH draws E * 1000 W = E kW, which is 24 * E kWh per day.
    """
    _positive("j_per_th", j_per_th)
    return hashprice_per_ph * (1 - pool_fee) / (24 * j_per_th)


def income_factor(difficulty_change: float) -> float:
    """What a difficulty change does to coins per day: 1 / (1 + change). +10 % difficulty gives 0.909."""
    _positive("1 + difficulty_change", 1 + difficulty_change)
    return 1 / (1 + difficulty_change)


def payback_days(cost: float, revenue_per_day: float, running_cost_per_day: float,
                 difficulty_change_per_month: float, halving_in_days: Optional[float] = None,
                 halving_factor: float = 1.0, max_days: int = 1826) -> Optional[int]:
    """First day on which added-up daily margins cover `cost`, or None if that does not happen in max_days.

    revenue on day t = revenue today / (1 + monthly difficulty change) ** (t / 30.4375)
                       * halving_factor from the halving on
    The machine is switched off on days when it earns less than it costs to run. The coin price stays at today's
    level. halving_factor is reward after / reward before; with fees it is slightly above 0.5.

    One number from this function is not an answer: use payback_table, which varies difficulty and price together.
    """
    _positive("cost", cost)
    _positive("1 + difficulty_change_per_month", 1 + difficulty_change_per_month)
    total = 0.0
    for day in range(max_days):
        revenue = revenue_per_day * (1 + difficulty_change_per_month) ** (-day / DAYS_PER_MONTH)
        if halving_in_days is not None and day >= halving_in_days:
            revenue *= halving_factor
        total += max(0.0, revenue - running_cost_per_day)
        if total >= cost:
            return day + 1
    return None


def payback_table(cost: float, revenue_per_day: float, running_cost_per_day: float,
                  difficulty_changes: tuple[float, ...] = (-0.02, 0.0, 0.02, 0.04, 0.06),
                  price_changes: tuple[float, ...] = (-0.3, 0.0, 0.3),
                  halving_in_days: Optional[float] = None, halving_factor: float = 1.0,
                  max_days: int = 1826) -> list[list[Optional[int]]]:
    """payback_days for every pair: one row per monthly difficulty change, one column per coin price change."""
    return [
        [payback_days(cost, revenue_per_day * (1 + price), running_cost_per_day, difficulty, halving_in_days,
                      halving_factor, max_days) for price in price_changes]
        for difficulty in difficulty_changes
    ]
