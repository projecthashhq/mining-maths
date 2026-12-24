"""Live Bitcoin data from mempool.space. Nothing else in the package uses the internet."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, NamedTuple

from .chain import RETARGET_BLOCKS

API = "https://mempool.space/api"
CURRENCIES = ("USD", "EUR", "GBP", "CAD", "CHF", "AUD", "JPY")


class LiveDataError(RuntimeError):
    """The data could not be fetched or did not make sense."""


class Tip(NamedTuple):
    height: int
    time: int  # Unix time in the block header
    difficulty: float


def fetch(path: str, timeout: float = 10) -> str:
    """GET one path and return the text, with every failure turned into a LiveDataError that says what to do."""
    request = urllib.request.Request(API + path, headers={"User-Agent": "mining-maths"})
    advice = "Try again later, or pass the figures yourself with --offline."
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body: bytes = response.read(4_000_000)
            return body.decode("utf-8")
    except urllib.error.HTTPError as error:
        reason = "too many requests" if error.code == 429 else f"HTTP {error.code}"
        raise LiveDataError(f"mempool.space answered with an error ({reason}). {advice}") from error
    except (OSError, UnicodeDecodeError) as error:
        cause = getattr(error, "reason", None) or error
        raise LiveDataError(f"could not reach mempool.space ({cause}). {advice}") from error


def _json(path: str, timeout: float) -> Any:
    try:
        return json.loads(fetch(path, timeout))
    except ValueError as error:
        raise LiveDataError(f"mempool.space sent something that is not JSON for {path}") from error


def _block(block_hash: str, timeout: float) -> Tip:
    data = _json(f"/block/{block_hash}", timeout)
    try:
        tip = Tip(int(data["height"]), int(data["timestamp"]), float(data["difficulty"]))
    except (KeyError, TypeError, ValueError) as error:
        raise LiveDataError("mempool.space sent a block without height, time or difficulty") from error
    if tip.difficulty <= 0:
        raise LiveDataError("mempool.space sent a difficulty of zero or less")
    return tip


def tip(timeout: float = 10) -> Tip:
    """Height, time and difficulty of the newest block."""
    return _block(fetch("/blocks/tip/hash", timeout).strip(), timeout)


def block_at(height: int, timeout: float = 10) -> Tip:
    """The same for the block at a height."""
    return _block(fetch(f"/block-height/{height}", timeout).strip(), timeout)


def period_start(height: int, timeout: float = 10) -> Tip:
    """First block of the difficulty period that `height` belongs to."""
    return block_at(height - height % RETARGET_BLOCKS, timeout)


def average_reward(blocks: int = 144, timeout: float = 10) -> float:
    """Average BTC per block, subsidy plus fees, over the last blocks (144 is about a day)."""
    data = _json(f"/v1/mining/reward-stats/{blocks}", timeout)
    try:
        counted = int(data["endBlock"]) - int(data["startBlock"]) + 1  # both ends are included
        reward = int(data["totalReward"]) / counted / 1e8
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise LiveDataError("mempool.space sent reward figures in an unknown form") from error
    if reward <= 0:
        raise LiveDataError("mempool.space sent a block reward of zero or less")
    return reward


def price(currency: str = "USD", timeout: float = 10) -> tuple[float, int]:
    """Bitcoin price and the Unix time it was taken."""
    data = _json("/v1/prices", timeout)
    try:
        value, taken = float(data[currency]), int(data["time"])
    except (KeyError, TypeError, ValueError) as error:
        raise LiveDataError(f"mempool.space sent no {currency} price") from error
    if value <= 0:
        raise LiveDataError(f"mempool.space has no {currency} price at the moment")
    return value, taken


def utc(unix_time: float) -> str:
    """Unix time as '2026-01-31 14:05 UTC'."""
    return datetime.fromtimestamp(unix_time, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
