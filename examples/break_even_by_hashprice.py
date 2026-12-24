"""At which power price does each machine stop covering its electricity, for a range of hashprices?

    python examples/break_even_by_hashprice.py [machines.csv]

Works offline: hashprice already contains difficulty, block reward and coin price in one number.
"""
import csv
import sys
from pathlib import Path

from mining_maths import break_even_rate_from_hashprice, joules_per_terahash, parse_hashrate

HASHPRICES = (20, 25, 30, 40, 50, 60)  # USD per PH/s per day
POOL_FEE = 0.02

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("machines.csv")
with open(path, newline="", encoding="utf-8-sig") as file:
    machines = [(row["name"], joules_per_terahash(float(row["watts"]), parse_hashrate(row["hashrate"])))
                for row in csv.DictReader(file) if row["algorithm"] == "sha256"]

print("Break-even power price in USD/kWh at a hashprice of")
print(f"{'':<27}{'J/TH':>6}" + "".join(f"{price:>8}" for price in HASHPRICES))
for name, j_per_th in sorted(machines, key=lambda machine: machine[1]):
    cells = "".join(f"{break_even_rate_from_hashprice(price, j_per_th, POOL_FEE):>8.3f}" for price in HASHPRICES)
    print(f"{name:<27}{j_per_th:>6.1f}{cells}")
