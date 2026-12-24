"""Reading and printing hashrates. Everything inside the package is in plain H/s (or Sol/s) and watts."""
from __future__ import annotations

import re

PREFIXES = {"": 1.0, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18}
_HASHRATE = re.compile(r"^\s*([0-9][0-9_,]*\.?[0-9]*|\.[0-9]+)\s*([kKMGTPE]?)\s*(H|SOL|S)?(/S|PS)?\s*$", re.IGNORECASE)


def parse_hashrate(text: str) -> float:
    """Turn '200TH', '16 GH/s', '840 kSol/s' or '1.2T' into hashes (or solutions) per second.

    A bare number is refused: 200 could mean TH/s or GH/s, and guessing is a factor of 1,000.
    """
    match = _HASHRATE.match(text)
    if not match or not (match.group(2) or match.group(3)):
        raise ValueError(f"cannot read hashrate {text!r}: write a number and a unit, such as 200TH, 16GH or 840kSol")
    prefix = match.group(2)
    prefix = "k" if prefix in ("k", "K") else prefix.upper()
    return float(match.group(1).replace(",", "").replace("_", "")) * PREFIXES[prefix]


def format_hashrate(per_second: float, unit: str = "H") -> str:
    """Print a rate with a prefix that keeps the number readable: 2e14 becomes '200.00 TH/s'."""
    for prefix in ("E", "P", "T", "G", "M", "k"):
        if abs(per_second) >= PREFIXES[prefix]:
            return f"{per_second / PREFIXES[prefix]:,.2f} {prefix}{unit}/s"
    return f"{per_second:,.2f} {unit}/s"


def joules_per_terahash(watts: float, hashes_per_second: float) -> float:
    """Efficiency in J/TH. A watt is a joule per second, so W / (TH/s) = J/TH."""
    _positive("hashes_per_second", hashes_per_second)
    return watts / (hashes_per_second / 1e12)


def watts_from_efficiency(j_per_th: float, hashes_per_second: float) -> float:
    """Power draw in watts from an efficiency in J/TH: the reverse of joules_per_terahash."""
    return j_per_th * hashes_per_second / 1e12


def _positive(name: str, value: float) -> None:
    if not value > 0:
        raise ValueError(f"{name} must be above zero, got {value}")


def _fraction(name: str, value: float) -> None:
    if not 0 <= value <= 1:
        raise ValueError(f"{name} is a fraction from 0 to 1 (2 % is 0.02), got {value}")
