"""Bitcoin-style block subsidy, halvings and the difficulty retarget."""
from __future__ import annotations

import math
from typing import NamedTuple

from .units import _positive

RETARGET_BLOCKS = 2016
TARGET_SPACING = 600  # seconds
TARGET_TIMESPAN = RETARGET_BLOCKS * TARGET_SPACING  # 1,209,600 s, two weeks


class HalvingRule(NamedTuple):
    """interval in blocks, first subsidy in units of 1e-8 coin, target seconds per block."""

    interval: int
    first_subsidy: int
    spacing: float


# Source: GetBlockSubsidy in validation.cpp and the chain parameters of Bitcoin Core and Litecoin Core.
HALVING_RULES = {
    "bitcoin": HalvingRule(210_000, 50 * 10**8, 600),
    "litecoin": HalvingRule(840_000, 50 * 10**8, 150),
}


def subsidy_at_height(height: int, coin: str = "bitcoin") -> float:
    """New coins in the block at this height, without fees. Whole satoshis, rounded down like the node does."""
    if height < 0:
        raise ValueError(f"height cannot be negative, got {height}")
    rule = HALVING_RULES[coin]
    halvings = height // rule.interval
    return 0.0 if halvings >= 64 else (rule.first_subsidy >> halvings) / 1e8


def next_halving_height(height: int, coin: str = "bitcoin") -> int:
    """First block that pays the next, halved subsidy."""
    interval = HALVING_RULES[coin].interval
    return (height // interval + 1) * interval


def retarget_change(timespan_seconds: float) -> float:
    """Bitcoin's difficulty change for a finished period, as a fraction (+0.05 is 5 % harder).

    new difficulty / old = 1,209,600 s / measured timespan, with the timespan limited to a quarter and to four
    times two weeks, so one step is never above x4 or below /4. Source: CalculateNextWorkRequired in Bitcoin
    Core's pow.cpp. The node measures from the first to the last block of the period: 2,015 gaps, not 2,016.
    """
    _positive("timespan_seconds", timespan_seconds)
    limited = min(max(timespan_seconds, TARGET_TIMESPAN / 4), TARGET_TIMESPAN * 4)
    return TARGET_TIMESPAN / limited - 1


class RetargetEstimate(NamedTuple):
    """change, low and high are fractions; low to high is the 90 % range from block luck alone."""

    change: float
    low: float
    high: float
    average_spacing: float
    blocks_left: int


def estimate_retarget(gaps: int, elapsed_seconds: float) -> RetargetEstimate:
    """Estimate the next difficulty change part-way through a period.

    gaps is how many blocks followed the first block of the period, elapsed_seconds the time they took. The rest is
    assumed to arrive at the same average pace.

    The range comes from block luck. Time between blocks is exponential, so with n gaps seen and r still to come,
    the time for the rest has a relative variance of 1/r (its own luck) + 1/n (pace measured on n gaps). Its share
    of the whole period is r / (n + r), which gives a relative standard deviation for the whole period of
    sqrt(r / (n * (n + r))). 1.645 of those either side is a 90 % range. Hashrate joining or leaving comes on top.
    """
    last = RETARGET_BLOCKS - 1
    if not 1 <= gaps <= last:
        raise ValueError(f"gaps must be between 1 and {last}, got {gaps}")
    _positive("elapsed_seconds", elapsed_seconds)
    spacing = elapsed_seconds / gaps
    left = last - gaps
    timespan = spacing * last
    spread = 1.645 * math.sqrt(left / (gaps * last))
    return RetargetEstimate(
        change=retarget_change(timespan),
        low=retarget_change(timespan * (1 + spread)),
        high=retarget_change(timespan * max(1 - spread, 0.01)),
        average_spacing=spacing,
        blocks_left=left + 1,
    )
