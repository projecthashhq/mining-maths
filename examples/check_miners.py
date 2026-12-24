"""List only the miners that need a look. Suitable for cron or the Windows Task Scheduler.

    python examples/check_miners.py 180TH 192.168.1.50-60 192.168.1.80

Prints one line per problem and ends with exit code 1 if there is any. A given address that does not answer counts as
a problem, so list only addresses that belong to miners.
"""
import sys

from mining_maths import format_hashrate, parse_hashrate
from mining_maths.miner_api import expand_targets, read_many

HOTTEST_CHIP_C = 85  # an example: use the limit from your machine's manual
MOST_REJECTED_PERCENT = 2

if len(sys.argv) < 3:
    sys.exit("usage: check_miners.py LOWEST_HASHRATE ADDRESS...   for example: check_miners.py 180TH 192.168.1.50-60")

lowest = parse_hashrate(sys.argv[1])
problems = 0
for host, miner, error in read_many(expand_targets(sys.argv[2:])):
    found = [error] if miner is None else list(miner.notes)
    if miner is not None:
        if miner.hashrate_avg_hs is None or miner.hashrate_avg_hs < lowest:
            found.append(f"average hashrate {format_hashrate(miner.hashrate_avg_hs or 0)}")
        hot = [board.number for board in miner.boards if (board.chip_temp_c or 0) > HOTTEST_CHIP_C]
        if hot:
            found.append(f"chips above {HOTTEST_CHIP_C} C on board {', '.join(map(str, hot))}")
        if (miner.rejected_percent or 0) > MOST_REJECTED_PERCENT:
            found.append(f"{miner.rejected_percent:.1f} % rejected")
    for problem in found:
        problems += 1
        print(f"{host}: {problem}")
sys.exit(1 if problems else 0)
