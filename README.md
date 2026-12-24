# mining-maths

[![tests](https://github.com/projecthashhq/mining-maths/actions/workflows/tests.yml/badge.svg)](https://github.com/projecthashhq/mining-maths/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Answers the questions that come up when you run ASIC miners, and shows the inputs behind every answer:

- What does this machine earn a day, and up to which power price does it cover its electricity?
- What will the next difficulty change do to that?
- How many machines fit on this circuit, and how much air do they need?
- Is my pool's hashrate reading wrong, or is it chance?
- What are my miners doing right now? (read-only, on your own network)

It is a command line and a Python package. It needs Python 3.9 or later and nothing else.

## Install

```
pip install git+https://github.com/projecthashhq/mining-maths
```

Or clone the repository and run it from that folder without installing. `mining-maths` and `python -m mining_maths` are
the same command. The package is not on PyPI.

## Quick start

```
python -m mining_maths income --hashrate 200TH --watts 3000 --rate 0.045
```

```
Expected income of one machine

Inputs
  Coin                    bitcoin
  Difficulty              134,676,186,573,114  (mempool.space, block 981,482 of 2026-12-24 22:50 UTC)
  Reward per block        3.1518 BTC  (mempool.space, average of the last 144 blocks, read 2026-12-24 23:03 UTC)
  Coin price              49,024.00 USD  (mempool.space, 2026-12-24 23:00 UTC)
  Hashrate                200.00 TH/s
  Power at the wall       3,000 W
  Power price             0.0450 USD/kWh
  Pool fee                2.0 %
  Uptime                  95.0 %

Result
  Hashprice               23.08 USD per PH/s per day, before pool fee
  Coins per day           0.00008766 BTC
  Revenue per day         4.297 USD
  Power per day           3.078 USD
  Left per day            1.219 USD
  Left per month          37.12 USD  (30.44 days)
  Break-even power price  0.0628 USD/kWh

Note: an estimate from the inputs above, not a forecast. Difficulty, price and fees change.
```

Network figures you leave out are read from [mempool.space](https://mempool.space). To use your own, or to work without
the internet, pass them:

```
python -m mining_maths income --hashrate 200TH --watts 3000 --rate 0.045 --offline --difficulty 134676186573114 --reward 3.1518 --price 49024
```

## Commands

| Command | Answers | Example |
| --- | --- | --- |
| `income` | Coins, revenue, power cost and what is left | `income --hashrate 200TH --watts 3000 --rate 0.045` |
| `breakeven` | Highest power price that covers electricity, now and after difficulty changes | `breakeven --hashrate 200TH --watts 3000` |
| `compare` | Machines from a CSV file, side by side | `compare examples/machines.csv --rate 0.05` |
| `payback` | Days to cover a cost, as a table over difficulty and coin price | `payback --hashrate 200TH --watts 3000 --rate 0.045 --cost 2000` |
| `solo` | Chance of finding a block alone, and the usual wait | `solo --hashrate 1.2TH --days 365` |
| `difficulty` | Estimate of the next Bitcoin difficulty change, with its range | `difficulty` |
| `halving` | Block subsidy now and after the next halvings | `halving` |
| `hosting` | Monthly hosting bill and the all-in price per kWh | `hosting --watts 3500 --rate 0.07 --monthly-fee 10` |
| `circuit` | Current draw and machines per circuit | `circuit --watts 3500 --volts 240 --breaker 30` |
| `heat` | Heat output and airflow, also at altitude | `heat --watts 3500 --machines 4 --altitude 1500` |
| `noise` | Whether a pool reading is within normal chance | `noise --hashrate 200TH --share-difficulty 1000000 --minutes 60 --reading 170TH` |
| `read` | What your miners report on port 4028 | `read 192.168.1.50-60` |

Every command has `--help`. Every command prints JSON with `--json`: values there are not rounded, hashrates are in H/s
and percentages are fractions (0.02 for 2 %).

Prices can be in USD, EUR, GBP, CAD, CHF, AUD or JPY with `--currency`.

`--coin` takes `bitcoin`, `litecoin`, `dogecoin`, `zcash` or `kaspa`. Live data covers Bitcoin only. For the others, pass
`--difficulty`, `--reward` and `--price`.

### The next difficulty change

```
python -m mining_maths difficulty
```

```
Next Bitcoin difficulty change

Inputs
  Difficulty now           134,676,186,573,114  (block 981,482 of 2026-12-24 22:50 UTC)
  Blocks so far            1,706 after the first of the period  (mempool.space, blocks 979,776 to 981,482)
  Time they took           12.65 days

Result
  Average block time       10.68 minutes (target 10)
  Estimated change         -6.3 %
  90 % range from luck     -7.7 % to -4.8 %
  Blocks until the change  310, about 2 days at this pace
  Effect on coins per day  +6.7 %

Note: the range covers block luck only. Machines switching on or off move it further.
```

Early in a period the range is wide, because a few hundred blocks say little about the hashrate.

### Reading your miners

```
python -m mining_maths read 192.168.1.50 192.168.1.60-80
python -m mining_maths read 192.168.1.50 --format csv --watch 60 > miner.csv
```

This is the output for the synthetic test machine in this repository. Start it with `python tests/fake_miner.py` to try
the reader without hardware.

```
Read 2026-12-24 23:03:15 UTC
Host             model          now      average  rejected  chip max          fans rpm  power  J/TH          up
127.0.0.1  Synthetic A  201.50 TH/s  200.00 TH/s    0.20 %      73 C  5400/5410/5390/0      -     -  24.0 hours
127.0.0.1 boards  1: 67.20 TH/s, 100 chips, 71 C; 2: 67.10 TH/s, 100 chips, 73 C; 3: 67.20 TH/s, 100 chips, 70 C
127.0.0.1 pool    stratum+tcp://pool.example:3333
127.0.0.1 NOTE    a fan reports 0 rpm
```

A dash means the firmware did not report the value. The reader sends `summary`, `stats`, `pools`, `devs` and `version`,
and has no way to send a command that changes a miner. It connects to local addresses only, and only to those you name.

**Keep port 4028 on your local network.** It has no encryption and usually no password. See [SECURITY.md](SECURITY.md).

Field names were taken from public API documents and driver source code. The reader has been tested against synthetic
replies, not against every firmware. Some machines need the API switched on first. If yours reads wrongly,
[CONTRIBUTING.md](CONTRIBUTING.md) says what to send.

## In Python

```python
from mining_maths import break_even_rate_from_hashprice, circuit_check, coins_per_day

coins_per_day(200e12, 134_676_186_573_114, 3.1518, pool_fee=0.02, uptime=0.95)  # 8.766e-05 BTC
break_even_rate_from_hashprice(23.08, j_per_th=15, pool_fee=0.02)               # 0.0628 USD/kWh
circuit_check(watts=3500, volts=240, breaker_amps=30).machines_that_fit         # 1
```

The functions take plain units: H/s, watts, fractions. They have type hints, and each docstring gives the formula. The
[examples](examples) folder has three scripts to start from. Install the package before running them:

- `break_even_by_hashprice.py`: break-even power price of each machine over a range of hashprices.
- `scrypt_merged.py`: Litecoin and Dogecoin income added up for merged mining.
- `check_miners.py`: prints only the miners that need a look, for a scheduled task.

`machines.csv` holds a few machines with the hashrate and power their makers publish, and a link to each source. For the
Sealminer rows, the maker gives a power range, and the watts are its hashrate times its J/TH.

## The formulas

**Coins per day.** A hash is a random 256-bit number. A block needs one below the target, and difficulty says how many
times smaller the target is than the easiest one. For Bitcoin that takes `difficulty x 2^32` hashes on average, so:

```
coins per day = hashrate x 86,400 / (difficulty x 2^32) x reward x uptime x (1 - pool fee)
```

The factor depends on what each network calls difficulty 1. These were checked in the node software:

| Coin | Algorithm | Hashes per block at difficulty 1 |
| --- | --- | --- |
| Bitcoin | SHA-256 | 2^32 |
| Litecoin, Dogecoin | Scrypt | 2^32 |
| Zcash | Equihash | 8,192 solutions |
| Kaspa | kHeavyHash | 2 |

**Hashprice** is the same formula for 1 PH/s, before the pool fee, times the coin price.

**Break-even power price.** 1 PH/s at E J/TH draws E kilowatts, which is 24 x E kWh a day:

```
break-even per kWh = hashprice x (1 - pool fee) / (24 x J/TH)
```

**Difficulty change.** Bitcoin sets a new difficulty every 2,016 blocks:

```
new difficulty = old difficulty x 1,209,600 seconds / time the period took      (at most x 4, at least / 4)
```

The node measures from the first to the last block of the period, which is 2,015 gaps. The tests repeat the real change
at block 979,776 this way. Coins per day change by `1 / (1 + difficulty change)`: 10 % more difficulty is 9.1 % fewer coins.

**Solo odds.** With `b` expected blocks a day, the chance of at least one in `N` days is `1 - e^(-b x N)`. Half of all
such miners find one within 0.69 of the average wait. Bad luck so far does not bring the block closer.

**Pool noise.** A pool sees shares, not hashes. With `n` shares in its window, the reading has a standard deviation of
`1 / sqrt(n)`. At 100 shares, 95 % of readings fall within about 20 % of the real hashrate.

**Circuit.** `amps = watts / volts`. In the United States, a load that runs for three hours or more may use 80 % of a
standard breaker's rating (National Electrical Code 210.20(A), which asks for 125 % the other way round). The command
uses 80 % everywhere unless you change it.

**Heat and airflow.** Practically all the power becomes heat: 1 W is 3.412 BTU/h. The air that carries it away:

```
CFM = 1.75 x watts / warming in C        (3.15 x watts / warming in F)
```

That is for air at 20 C and sea level (1.204 kg/m3, 1,006 J/kg K). `--altitude` corrects for thinner air.

## Limits

- Results are averages over a long time at today's inputs. They are not forecasts, and nothing here is a promise.
- `--reward` includes transaction fees. If your pool keeps the fees (plain PPS), pass the subsidy only: `--reward 3.125`.
- For Zcash, pass the part of the reward that goes to the miner, without the development funds.
- 2^32 is the usual shorthand. The exact Bitcoin factor is 0.0015 % higher.
- Uptime lowers income and power cost alike. A machine that is off is taken to draw nothing.
- `payback` holds the coin price level and lets difficulty grow evenly. It includes the next halving. It leaves out
  resale value, repairs and tax. Read the whole table, not one cell.
- `circuit` covers one single-phase circuit and is arithmetic only. A qualified electrician decides.
- Ethash, X11, Blake and other algorithms are missing because their difficulty conventions have not been checked yet.

## How to check our numbers

1. Every result lists its inputs. Take the quick start and work it out with a calculator:
   `200e12 x 86,400 / (134,676,186,573,114 x 4,294,967,296) x 3.1518 x 0.98 x 0.95 = 0.00008766`.
2. Compare `difficulty` with the estimate on [mempool.space](https://mempool.space), which uses the same blocks.
3. Run the tests: `python -m unittest discover -s tests -t .` The arithmetic behind each expected value is in the comments,
   worked out apart from the code.
4. Follow the sources: the node source file for each coin is linked in [income.py](mining_maths/income.py).

## Further reading

- [Mining calculators](https://projecthash.net/tools/mining-calculator/) in the browser, by coin and machine
- [Bitcoin difficulty](https://projecthash.net/network/bitcoin/difficulty/), current value and history
- [Solo mining odds](https://projecthash.net/tools/solo-mining-odds/) without a command line
- [Guides](https://projecthash.net/guides/) on running and hosting miners

## Contributing

Wrong numbers and miners that read badly are the most useful reports. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT, see [LICENSE](LICENSE). Maintained by Project Hash.
