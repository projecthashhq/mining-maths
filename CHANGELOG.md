# Changelog

## 1.0.0

The two scripts became an installable package with a command line and tests.

Changed for users of the scripts:

- `python mining_maths.py` is now `python -m mining_maths income`, with the machine given as options.
- `python miner_api.py ADDRESS` is now `python -m mining_maths read ADDRESS`. From Python, `miner_command()` is
  `mining_maths.miner_api.query()` and `snapshot()` is `mining_maths.miner_api.read_miner()`.
- Python 3.9 or later is needed (3.8 before).

Fixed:

- A miner reporting 0 for `GHS av` was treated as if the value were missing.
- `}{` inside a pool password or worker name was changed as well as the missing comma between two objects.

Added:

- Commands: breakeven, compare, payback, solo, difficulty, halving, hosting, circuit, heat, noise.
- Litecoin, Dogecoin, Zcash and Kaspa next to Bitcoin.
- Reader: address ranges, hashboards, temperatures, fans, table, JSON and CSV output, `--watch`, and a refusal to connect
  to public addresses.

## First version, December 2026

Two scripts: daily income from live data, and a port 4028 reader.
