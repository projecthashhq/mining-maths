# Contributing

**A wrong number** is the most useful report. Open an issue with the command you ran, the `--json` output, the figure you
expected and how you got it.

**A miner that is not read correctly:** run `python -m mining_maths read ADDRESS --raw stats` (and `summary`), remove
pool addresses, worker names, serial numbers and MAC addresses, and paste the rest with the model and firmware version.

**Code:**

- Standard library only, Python 3.9 or later.
- A new formula needs its units and source in the docstring, and a test whose expected value was worked out separately,
  with the arithmetic in a comment.
- A new coin needs its difficulty convention checked in the node's own source code, not in another calculator.
- The reader stays read-only. Pull requests that add commands which change a miner will be declined.
- Do not commit replies recorded from real machines. Write a synthetic fixture with the same fields.

Run the tests with `python -m unittest discover -s tests -t .`
