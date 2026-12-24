"""Chance: solo mining odds and the noise in a pool's hashrate estimate. Both follow from the Poisson process."""
from __future__ import annotations

import math

from .units import _positive

DIFFICULTY_1_HASHES = 2.0**32


def chance_of_block(blocks_per_day: float, days: float) -> float:
    """Chance of at least one block: 1 - e^(-blocks per day * days).

    The number of blocks found in a time is Poisson distributed, and P(0) = e^(-expected blocks).
    """
    return -math.expm1(-blocks_per_day * days)


def days_until_chance(blocks_per_day: float, chance: float) -> float:
    """Days after which the chance of at least one block reaches `chance`: -ln(1 - chance) / blocks per day.

    The 50 % point is 0.693 of the average wait. Time already spent mining does not shorten the wait ahead.
    """
    _positive("blocks_per_day", blocks_per_day)
    if not 0 < chance < 1:
        raise ValueError(f"chance is a fraction between 0 and 1, got {chance}")
    return -math.log1p(-chance) / blocks_per_day


def expected_shares(hashrate: float, seconds: float, share_difficulty: float) -> float:
    """Shares a SHA-256 machine sends on average: hashrate * seconds / (share difficulty * 2^32)."""
    _positive("share_difficulty", share_difficulty)
    return hashrate * seconds / (share_difficulty * DIFFICULTY_1_HASHES)


def hashrate_from_shares(shares: float, seconds: float, share_difficulty: float) -> float:
    """How a pool estimates your hashrate: accepted shares * share difficulty * 2^32 / seconds."""
    _positive("seconds", seconds)
    return shares * share_difficulty * DIFFICULTY_1_HASHES / seconds


def pool_estimate_spread(shares: float) -> float:
    """Relative standard deviation of a pool's hashrate estimate: 1 / sqrt(shares).

    A Poisson count with mean n has standard deviation sqrt(n), and sqrt(n) / n = 1 / sqrt(n).
    About 95 % of readings fall within 1.96 of these; below roughly 30 shares that is only a rough guide.
    """
    _positive("shares", shares)
    return 1 / math.sqrt(shares)

