# mining-maths

Small, dependency-free Python scripts for the everyday maths of ASIC mining. Maintained by [Project Hash](https://projecthash.net).

| Script | What it does |
| --- | --- |
| `mining_maths.py` | Estimates a Bitcoin miner's daily income, power cost, margin, hashprice and break-even electricity price from live public data (mempool.space). |
| `miner_api.py` | Reads hashrate, uptime, share counts and the active pool from a miner's CGMiner-style API on TCP port 4028. |

Both use only the Python standard library (3.8+).

## mining_maths.py

```
python mining_maths.py
```

Edit the last line to your own machine: `estimate(th_s, watts, usd_per_kwh, pool_fee=0.02, uptime=0.95)`.

The core formula: a machine doing `H` hashes per second expects `H × 86,400 ÷ (difficulty × 2^32)` blocks a day. Multiply by the reward per block (subsidy plus fees, taken from the last 144 blocks) for BTC per day.

The break-even power price simplifies to:

```
break-even ($/kWh) = hashprice ($/PH/day) ÷ (24 × efficiency in J/TH)
```

Figures are estimates from public network data at the moment you run it, not a forecast.

## miner_api.py

```
python miner_api.py 192.168.1.50 192.168.1.51
```

Sends read-only `summary` and `pools` commands. It handles the usual quirks: the trailing null byte, older BMMiner builds that return `} {` without a comma, string-typed numbers, and `GHS av` versus `MHS av`. Write commands are not used.

Keep port 4028 on your local network. It is unencrypted and often unauthenticated.

## Further reading

- [Bitcoin mining calculator](https://projecthash.net/tools/mining-calculator/bitcoin/) and [hashprice history](https://projecthash.net/network/bitcoin/hashprice/)
- [What a difficulty change means for your miner](https://projecthash.net/blog/what-a-difficulty-change-means-for-your-miner/)
- [Why pool and miner hashrate differ](https://projecthash.net/blog/why-pool-and-miner-hashrate-differ/)

## Licence

MIT. See `LICENSE`.
