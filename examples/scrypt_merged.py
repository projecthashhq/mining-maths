"""Income of a Scrypt miner on a pool that merge-mines Litecoin and Dogecoin.

With merged mining the same hashes count on both chains, so the two incomes are added, not shared out.

    python examples/scrypt_merged.py

The network figures below were read on 24 December 2026. Replace them, and the machine, with your own.
"""
from mining_maths import COINS, break_even_rate, coins_per_day, parse_hashrate, power_cost_per_day

HASHRATE, WATTS = parse_hashrate("10GH"), 3500  # example inputs: use your own machine
RATE, POOL_FEE, UPTIME = 0.06, 0.02, 0.95  # USD per kWh, then fractions

# name: difficulty, coins per block without fees, USD per coin (the Dogecoin price is an example input)
NETWORKS = {"litecoin": (76_607_296, 6.25, 42.12), "dogecoin": (30_045_768, 10_000, 0.08)}

revenue = 0.0
for name, (difficulty, reward, price) in NETWORKS.items():
    coin = COINS[name]
    coins = coins_per_day(HASHRATE, difficulty, reward, coin, POOL_FEE, UPTIME)
    revenue += coins * price
    print(f"{coin.ticker:<5}{coins:>12.4f} a day = {coins * price:6.2f} USD")

power = power_cost_per_day(WATTS, RATE, UPTIME)
print(f"Total {revenue:.2f} USD, power {power:.2f} USD, left {revenue - power:.2f} USD a day")
print(f"Break-even power price {break_even_rate(revenue, WATTS, UPTIME):.4f} USD/kWh")
