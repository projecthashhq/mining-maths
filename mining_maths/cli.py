"""Command line: python -m mining_maths <command>. The formulas live in the other modules."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import asdict
from typing import Any, NamedTuple, Optional

from . import __version__, chain, income, live, luck, miner_api, site, units
from .report import Report, align

ESTIMATE_NOTE = "an estimate from the inputs above, not a forecast. Difficulty, price and fees change."


# --- argument types ----------------------------------------------------------------------------------------------

def _number(text: str) -> float:
    try:
        value = float(text.replace(",", "").replace("_", ""))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise argparse.ArgumentTypeError(f"{text!r} is not a usable number")
    return value


def positive(text: str) -> float:
    value = _number(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be above zero")
    return value


def not_negative(text: str) -> float:
    value = _number(text)
    if value < 0:
        raise argparse.ArgumentTypeError("cannot be negative")
    return value


def whole(text: str) -> int:
    value = _number(text)
    if value != int(value) or value < 1:
        raise argparse.ArgumentTypeError("must be a whole number from 1")
    return int(value)


def block_height(text: str) -> int:
    value = _number(text)
    if value != int(value) or value < 0:
        raise argparse.ArgumentTypeError("must be a whole number from 0")
    return int(value)


def percent(text: str) -> float:
    """A percentage from 0 to 100, stored as a fraction."""
    value = _number(text)
    if not 0 <= value <= 100:
        raise argparse.ArgumentTypeError("must be a percentage from 0 to 100")
    return value / 100


def running_percent(text: str) -> float:
    """Like percent, but catches 0.95 typed for 95 %."""
    value = percent(text)
    if value <= 0.01:
        raise argparse.ArgumentTypeError("is a percentage: write 95 for 95 %")
    return value


def hashrate(text: str) -> float:
    try:
        value = units.parse_hashrate(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be above zero")
    return value


# --- text helpers ------------------------------------------------------------------------------------------------

def money(value: float, currency: str, places: int = 2) -> str:
    return f"{value:,.{places}f} {currency}"


def pct(fraction: float, places: int = 1, sign: bool = False) -> str:
    return f"{fraction * 100:{'+' if sign else ''}.{places}f} %"


def amount(value: float) -> str:
    """Coins with enough digits to be useful: 0.00009415, 12.3457, 1,234.57."""
    if value >= 1000:
        return f"{value:,.2f}"
    return f"{value:,.4f}" if value >= 1 else f"{value:.8f}"


def duration(days: float) -> str:
    if days < 2:
        return f"{days * 24:,.1f} hours"
    if days < 730:
        return f"{days:,.0f} days"
    return f"{days / 365.25:,.1f} years"


# --- network figures ---------------------------------------------------------------------------------------------

class Network(NamedTuple):
    coin: income.Coin
    difficulty: float
    reward: float
    price: float
    currency: str
    height: Optional[int]


def network(args: argparse.Namespace, report: Report, need: tuple[str, ...] = ("difficulty", "reward", "price")
            ) -> Network:
    """Use what the user typed, fetch what is missing (Bitcoin only), and record both with their time."""
    coin = income.COINS[args.coin]
    values: dict[str, float] = {name: getattr(args, name) for name in need if getattr(args, name) is not None}
    missing = [name for name in need if name not in values]
    if missing and (args.offline or coin is not income.BITCOIN):
        flags = " ".join("--" + name for name in missing)
        reason = "--offline is set" if args.offline else f"live data covers Bitcoin only, not {coin.name}"
        raise ValueError(f"{reason}, so please also give: {flags}")

    source = {name: "given by you" for name in need}
    height = None
    if "difficulty" in missing:
        tip = live.tip(args.timeout)
        values["difficulty"], height = tip.difficulty, tip.height
        source["difficulty"] = f"mempool.space, block {tip.height:,} of {live.utc(tip.time)}"
    if "reward" in missing:
        values["reward"] = live.average_reward(144, args.timeout)
        source["reward"] = f"mempool.space, average of the last 144 blocks, read {live.utc(time.time())}"
    if "price" in missing:
        values["price"], taken = live.price(args.currency, args.timeout)
        source["price"] = f"mempool.space, {live.utc(taken)}"

    report.given("coin", "Coin", coin.name)
    report.given("difficulty", "Difficulty", values["difficulty"],
                 f"{values['difficulty']:,.0f}  ({source['difficulty']})")
    if "reward" in need:
        report.given("reward_per_block", "Reward per block", values["reward"],
                     f"{amount(values['reward'])} {coin.ticker}  ({source['reward']})")
    if "price" in need:
        report.given("price", "Coin price", values["price"],
                     f"{money(values['price'], args.currency)}  ({source['price']})")
        report.given("currency", "", args.currency)
    report.given("data_sources", "", source, "")  # no label: shown in the JSON only, the text has it in brackets
    return Network(coin, values["difficulty"], values.get("reward", 0.0), values.get("price", 0.0),
                   getattr(args, "currency", ""), height)


class Machine(NamedTuple):
    coins: float
    revenue: float
    power: float
    break_even: float


def run_machine(rate: float, watts: float, net: Network, args: argparse.Namespace) -> Machine:
    coins = income.coins_per_day(rate, net.difficulty, net.reward, net.coin, args.pool_fee, args.uptime)
    revenue = coins * net.price
    return Machine(coins, revenue, income.power_cost_per_day(watts, args.rate or 0.0, args.uptime),
                   income.break_even_rate(revenue, watts, args.uptime))


def machine_inputs(args: argparse.Namespace, report: Report, coin: income.Coin) -> None:
    report.given("hashrate", "Hashrate", args.hashrate, units.format_hashrate(args.hashrate, coin.rate_unit))
    report.given("watts", "Power at the wall", args.watts, f"{args.watts:,.0f} W")
    running_inputs(args, report)


def running_inputs(args: argparse.Namespace, report: Report) -> None:
    if args.rate is not None:
        report.given("rate_per_kwh", "Power price", args.rate, money(args.rate, args.currency + "/kWh", 4))
    report.given("pool_fee", "Pool fee", args.pool_fee, pct(args.pool_fee))
    report.given("uptime", "Uptime", args.uptime, pct(args.uptime))


def hashprice_line(net: Network, report: Report) -> None:
    value = income.hashprice(net.difficulty, net.reward, net.price, net.coin)
    unit = units.format_hashrate(net.coin.price_unit, net.coin.rate_unit).split()[1]
    report.result("hashprice", "Hashprice", value, f"{money(value, net.currency)} per {unit} per day, before pool fee")


# --- commands ----------------------------------------------------------------------------------------------------

def cmd_income(args: argparse.Namespace) -> Report:
    report = Report("income", "Expected income of one machine")
    net = network(args, report)
    machine_inputs(args, report, net.coin)
    day = run_machine(args.hashrate, args.watts, net, args)
    hashprice_line(net, report)
    report.result("coins_per_day", "Coins per day", day.coins, f"{amount(day.coins)} {net.coin.ticker}")
    report.result("revenue_per_day", "Revenue per day", day.revenue, money(day.revenue, net.currency, 3))
    report.result("power_per_day", "Power per day", day.power, money(day.power, net.currency, 3))
    margin = day.revenue - day.power
    report.result("margin_per_day", "Left per day", margin, money(margin, net.currency, 3))
    report.result("margin_per_month", "Left per month", margin * income.DAYS_PER_MONTH,
                  money(margin * income.DAYS_PER_MONTH, net.currency) + "  (30.44 days)")
    report.result("break_even_rate", "Break-even power price", day.break_even,
                  money(day.break_even, net.currency + "/kWh", 4))
    report.notes.append(ESTIMATE_NOTE)
    return report


def cmd_breakeven(args: argparse.Namespace) -> Report:
    report = Report("breakeven", "Highest power price at which the machine covers its electricity")
    net = network(args, report)
    args.rate = None
    machine_inputs(args, report, net.coin)
    day = run_machine(args.hashrate, args.watts, net, args)
    hashprice_line(net, report)
    if net.coin is income.BITCOIN:
        efficiency = units.joules_per_terahash(args.watts, args.hashrate)
        report.result("j_per_th", "Efficiency", efficiency, f"{efficiency:.2f} J/TH")
    report.result("break_even_rate", "Break-even power price", day.break_even,
                  money(day.break_even, net.currency + "/kWh", 4))
    report.table_key = "after_difficulty_change"
    report.table_text = [["If difficulty changes by", "coins per day", "break-even"]]
    for change in (-0.10, -0.05, 0.05, 0.10, 0.20):
        factor = income.income_factor(change)
        report.table.append({"difficulty_change": change, "income_factor": factor,
                             "break_even_rate": day.break_even * factor})
        report.table_text.append([pct(change, 0, True), pct(factor - 1, 1, True),
                                  money(day.break_even * factor, net.currency + "/kWh", 4)])
    report.notes.append(ESTIMATE_NOTE)
    return report


def cmd_compare(args: argparse.Namespace) -> Report:
    machines, skipped = read_machines(args.file, income.COINS[args.coin])
    report = Report("compare", f"Machines compared ({args.file})")
    net = network(args, report)
    running_inputs(args, report)
    hashprice_line(net, report)
    found: list[dict[str, Any]] = []
    for name, rate, watts in machines:
        day = run_machine(rate, watts, net, args)
        found.append({"name": name, "hashrate": rate, "watts": watts, "coins_per_day": day.coins,
                      "revenue_per_day": day.revenue, "power_per_day": day.power,
                      "margin_per_day": day.revenue - day.power, "break_even_rate": day.break_even})
    column = {"margin": "margin_per_day", "breakeven": "break_even_rate", "revenue": "revenue_per_day"}.get(args.sort)
    if column:
        found.sort(key=lambda row: row[column], reverse=True)
    report.table_key, report.table = "machines", found
    # J/TH is the usual measure for SHA-256 machines only; other algorithms are compared by the break-even price.
    bitcoin = net.coin is income.BITCOIN
    report.table_text = [["Machine", "hashrate", "W", *(["J/TH"] if bitcoin else []), net.coin.ticker + "/day", "revenue",
                          "power", "left/day", "break-even/kWh"]]
    for row in found:
        report.table_text.append([
            row["name"], units.format_hashrate(row["hashrate"], net.coin.rate_unit), f"{row['watts']:,.0f}",
            *([f"{units.joules_per_terahash(row['watts'], row['hashrate']):.1f}"] if bitcoin else []),
            amount(row["coins_per_day"]), f"{row['revenue_per_day']:,.2f}", f"{row['power_per_day']:,.2f}",
            f"{row['margin_per_day']:,.2f}", f"{row['break_even_rate']:.4f}"])
    if skipped:
        report.notes.append(f"left out, not {net.coin.algorithm}: " + ", ".join(skipped))
    report.notes.append(ESTIMATE_NOTE)
    return report


def read_machines(path: str, coin: income.Coin) -> tuple[list[tuple[str, float, float]], list[str]]:
    """CSV with the columns name, algorithm, hashrate (with its unit) and watts. Other columns are ignored."""
    machines, skipped = [], []
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        needed = {"name", "algorithm", "hashrate", "watts"}
        lacking = needed - set(reader.fieldnames or [])
        if lacking:
            raise ValueError(f"{path} lacks the column(s): {', '.join(sorted(lacking))}")
        for row in reader:
            if (row["algorithm"] or "").strip().lower() != coin.algorithm:
                skipped.append(row["name"] or "?")
                continue
            try:
                machines.append((row["name"], hashrate(row["hashrate"] or ""), positive(row["watts"] or "")))
            except argparse.ArgumentTypeError as error:
                raise ValueError(f"{path}, line {reader.line_num}: {error}") from None
    if not machines:
        raise ValueError(f"{path} has no {coin.algorithm} machines")
    return machines, skipped


def cmd_payback(args: argparse.Namespace) -> Report:
    report = Report("payback", "Days until added-up margins cover the cost, for a range of futures")
    net = network(args, report)
    machine_inputs(args, report, net.coin)
    report.given("cost", "Cost to cover", args.cost, money(args.cost, net.currency))
    report.given("monthly_fee", "Monthly fee", args.monthly_fee, money(args.monthly_fee, net.currency))
    day = run_machine(args.hashrate, args.watts, net, args)
    running = day.power + args.monthly_fee / income.DAYS_PER_MONTH

    halving_days, factor = None, 1.0
    if args.halving_in_days is not None:
        halving_days, factor = args.halving_in_days, 0.5
    elif net.height is not None:
        left = chain.next_halving_height(net.height) - net.height
        halving_days = left * chain.TARGET_SPACING / income.SECONDS_PER_DAY
        subsidy = chain.subsidy_at_height(net.height)
        factor = max(0.0, net.reward - subsidy / 2) / net.reward  # fees stay, the subsidy halves
    if halving_days is None:
        report.given("halving_in_days", "Next halving", None, "not included (give --halving-in-days)")
    else:
        report.given("halving_in_days", "Next halving", halving_days,
                     f"in about {halving_days:,.0f} days, revenue x {factor:.3f} from then on")
    report.result("margin_per_day_today", "Left per day today", day.revenue - running,
                  money(day.revenue - running, net.currency))

    limit = round(args.years * 365.25)
    difficulties, prices = (-0.02, 0.0, 0.02, 0.04, 0.06), (-0.3, 0.0, 0.3)
    grid = income.payback_table(args.cost, day.revenue, running, difficulties, prices, halving_days, factor, limit)
    report.table_key = "payback_days"
    header = [f"price {pct(p, 0, True)}" if p else "price today" for p in prices]
    report.table_text = [["Difficulty per month", *header]]
    for change, line in zip(difficulties, grid):
        report.table_text.append([pct(change, 0, True) if change else "unchanged"]
                                 + [f"{days:,} days" if days else "not reached" for days in line])
        report.table += [{"difficulty_change_per_month": change, "price_change": p, "days": days}
                         for p, days in zip(prices, line)]
    if halving_days is not None:
        report.notes.append("the halving is applied without any reaction of coin price or difficulty to it.")
    report.notes += [
        f"'not reached' means not within {args.years:g} years. Resale value, repairs and tax are not included.",
        "the spread between the cells is the answer. No cell is a forecast.",
    ]
    return report


def cmd_solo(args: argparse.Namespace) -> Report:
    report = Report("solo", "Chance of finding a block alone")
    net = network(args, report, ("difficulty",))
    report.given("hashrate", "Hashrate", args.hashrate, units.format_hashrate(args.hashrate, net.coin.rate_unit))
    report.given("days", "Period", args.days, f"{args.days:g} days")
    per_day = income.expected_blocks_per_day(args.hashrate, net.difficulty, net.coin)
    chance = luck.chance_of_block(per_day, args.days)
    report.result("chance", f"Chance in {args.days:g} days", chance, odds(chance))
    report.result("average_wait_days", "Average wait", 1 / per_day, duration(1 / per_day))
    report.table_key = "wait_percentiles"
    report.table_text = [["Of 100 such miners", "have found a block after"]]
    for share in (0.1, 0.5, 0.9):
        wait = luck.days_until_chance(per_day, share)
        report.table.append({"chance": share, "days": wait})
        report.table_text.append([f"{share * 100:.0f}", duration(wait)])
    report.notes.append("difficulty is held at today's level. Past days without a block do not raise the chance.")
    return report


def odds(chance: float) -> str:
    if chance <= 0:
        return "0 %"
    if chance >= 0.1:
        return pct(chance)
    return f"{chance * 100:.3g} %  (1 in {1 / chance:,.0f})"


def cmd_difficulty(args: argparse.Namespace) -> Report:
    report = Report("difficulty", "Next Bitcoin difficulty change")
    if args.blocks is not None and args.elapsed_hours is not None:
        gaps, elapsed = args.blocks, args.elapsed_hours * 3600
        origin = "given by you"
    elif args.offline or args.blocks is not None or args.elapsed_hours is not None:
        raise ValueError("please give both --blocks and --elapsed-hours")
    else:
        tip = live.tip(args.timeout)
        start = live.period_start(tip.height, args.timeout)
        gaps, elapsed = tip.height - start.height, tip.time - start.time
        origin = f"mempool.space, blocks {start.height:,} to {tip.height:,}"
        if gaps < 1 or elapsed <= 0:
            raise ValueError("a new difficulty period has only just begun: try again in a few blocks")
        report.given("difficulty", "Difficulty now", tip.difficulty,
                     f"{tip.difficulty:,.0f}  (block {tip.height:,} of {live.utc(tip.time)})")
    report.given("blocks", "Blocks so far", gaps, f"{gaps:,} after the first of the period  ({origin})")
    report.given("elapsed_seconds", "Time they took", elapsed, f"{elapsed / 86400:.2f} days")
    estimate = chain.estimate_retarget(gaps, elapsed)
    report.result("average_block_seconds", "Average block time", estimate.average_spacing,
                  f"{estimate.average_spacing / 60:.2f} minutes (target 10)")
    report.result("change", "Estimated change", estimate.change, pct(estimate.change, 1, True))
    report.result("change_range_90", "90 % range from luck", [estimate.low, estimate.high],
                  f"{pct(estimate.low, 1, True)} to {pct(estimate.high, 1, True)}")
    left_days = estimate.blocks_left * estimate.average_spacing / 86400
    report.result("blocks_left", "Blocks until the change", estimate.blocks_left,
                  f"{estimate.blocks_left:,}, about {duration(left_days)} at this pace")
    effect = income.income_factor(estimate.change)
    report.result("income_factor", "Effect on coins per day", effect, pct(effect - 1, 1, True))
    report.notes.append("the range covers block luck only. Machines switching on or off move it further.")
    return report


def cmd_halving(args: argparse.Namespace) -> Report:
    report = Report("halving", f"Block subsidy and halvings of {args.coin}")
    mined = None
    if args.height is not None:
        height = args.height
        report.given("height", "Block height", height, f"{height:,}  (given by you)")
    elif args.offline or args.coin != "bitcoin":
        raise ValueError("please give --height (live data covers Bitcoin only)")
    else:
        tip = live.tip(args.timeout)
        height, mined = tip.height, tip.time
        report.given("height", "Block height", height, f"{height:,}  (mempool.space, {live.utc(tip.time)})")
    rule = chain.HALVING_RULES[args.coin]
    ticker = income.COINS[args.coin].ticker
    upcoming = chain.next_halving_height(height, args.coin)
    days = (upcoming - height) * rule.spacing / 86400
    now = chain.subsidy_at_height(height, args.coin)
    report.result("subsidy", "Subsidy now", now, f"{now:.8f} {ticker} per block, plus fees")
    report.result("next_halving_height", "Next halving", upcoming, f"block {upcoming:,}")
    report.result("blocks_left", "Blocks left", upcoming - height, f"{upcoming - height:,}")
    report.result("days_left", "Time left", days, f"about {duration(days)} at {rule.spacing / 60:g} minutes a block")
    if mined is not None:
        report.result("estimated_date", "Around", live.utc(mined + days * 86400)[:10],
                      time.strftime("%B %Y", time.gmtime(mined + days * 86400)))
    report.table_key = "schedule"
    report.table_text = [["From block", "subsidy"]]
    first = height // rule.interval * rule.interval
    for start in range(first, first + 5 * rule.interval, rule.interval):
        subsidy = chain.subsidy_at_height(start, args.coin)
        report.table.append({"height": start, "subsidy": subsidy})
        report.table_text.append([f"{start:,}", f"{subsidy:.8f} {ticker}"])
    return report


def cmd_hosting(args: argparse.Namespace) -> Report:
    report = Report("hosting", "Hosting bill")
    report.given("watts", "Power per machine", args.watts, f"{args.watts:,.0f} W")
    report.given("machines", "Machines", args.machines)
    report.given("rate_per_kwh", "Power price", args.rate, money(args.rate, args.currency + "/kWh", 4))
    report.given("monthly_fee", "Fee per machine", args.monthly_fee,
                 money(args.monthly_fee, args.currency) + " a month")
    report.given("uptime", "Uptime", args.uptime, pct(args.uptime))
    report.given("days", "Days in the month", args.days, f"{args.days:g}")
    bill = site.hosting_cost(args.watts, args.rate, args.monthly_fee, args.machines, args.uptime, args.days)
    report.result("kwh", "Energy used", bill.kwh, f"{bill.kwh:,.0f} kWh")
    report.result("energy", "Energy", bill.energy, money(bill.energy, args.currency))
    report.result("fees", "Fees", bill.fees, money(bill.fees, args.currency))
    report.result("total", "Total a month", bill.total, money(bill.total, args.currency))
    report.result("all_in_rate", "All-in power price", bill.all_in_rate,
                  money(bill.all_in_rate, args.currency + "/kWh", 4))
    report.notes.append("compare offers by the all-in price, and use it as --rate in the other commands. Ask whether "
                        "the site bills measured or rated power, and what happens to the fee while a machine is off.")
    return report


def cmd_circuit(args: argparse.Namespace) -> Report:
    report = Report("circuit", "Load on one single-phase circuit")
    report.given("watts", "Power per machine", args.watts, f"{args.watts:,.0f} W")
    report.given("machines", "Machines", args.machines)
    report.given("volts", "Voltage", args.volts, f"{args.volts:g} V")
    report.given("breaker_amps", "Breaker", args.breaker, f"{args.breaker:g} A")
    report.given("continuous_share", "Allowed for constant load", args.continuous,
                 pct(args.continuous, 0) + " of the breaker rating")
    report.given("power_factor", "Power factor", args.power_factor)
    check = site.circuit_check(args.watts, args.volts, args.breaker, args.machines, args.continuous, args.power_factor)
    report.result("amps_per_machine", "Current per machine", check.amps_per_machine, f"{check.amps_per_machine:.1f} A")
    report.result("usable_amps", "Usable on this circuit", check.usable_amps, f"{check.usable_amps:.1f} A")
    report.result("load_share", "Load with your machines", check.load_share,
                  f"{check.amps_per_machine * args.machines:.1f} A, {pct(check.load_share, 0)} of the breaker rating")
    report.result("fits", "Within the limit", check.fits, "yes" if check.fits else "NO")
    report.result("machines_that_fit", "Machines that fit", check.machines_that_fit)
    report.notes.append("this is arithmetic, not an electrical design. Wire size, length, sockets, temperature and "
                        "local rules also count. A qualified electrician decides.")
    if args.volts < 200:
        report.notes.append("many ASIC power supplies need 200 V or more. Check the input range on the label.")
    return report


def cmd_heat(args: argparse.Namespace) -> Report:
    report = Report("heat", "Heat and airflow")
    watts = args.watts * args.machines
    density = site.air_density_at(args.altitude)
    report.given("watts", "Power per machine", args.watts, f"{args.watts:,.0f} W")
    report.given("machines", "Machines", args.machines)
    report.given("altitude_m", "Altitude", args.altitude, f"{args.altitude:,.0f} m (air {density:.3f} kg/m3 at 20 C)")
    heat = site.heat_btu_per_hour(watts)
    report.result("heat_btu_per_hour", "Heat", heat, f"{heat:,.0f} BTU/h ({watts / 1000:,.2f} kW)")
    if args.cfm is not None:
        report.given("cfm", "Airflow, all machines", args.cfm, f"{args.cfm:,.0f} CFM")
        rise = site.temperature_rise_c(watts, args.cfm, density)
        report.result("rise_c", "Air leaves warmer by", rise, f"{rise:.1f} C ({rise * 1.8:.1f} F)")
    else:
        report.given("rise_c", "Allowed air warming", args.rise, f"{args.rise:g} C ({args.rise * 1.8:.0f} F)")
        flow = site.airflow_cfm(watts, args.rise, density)
        report.result("airflow_cfm", "Airflow needed", flow,
                      f"{flow:,.0f} CFM ({flow / site.CFM_PER_M3_S * 3600:,.0f} m3/h)")
    report.notes.append("fans are rated in free air and move less through ducts and filters, so plan a reserve.")
    return report


def cmd_noise(args: argparse.Namespace) -> Report:
    report = Report("noise", "How far a pool's hashrate reading strays by chance")
    report.given("hashrate", "Real hashrate", args.hashrate, units.format_hashrate(args.hashrate))
    report.given("share_difficulty", "Share difficulty", args.share_difficulty, f"{args.share_difficulty:,.0f}")
    report.given("minutes", "Averaging window", args.minutes, f"{args.minutes:g} minutes")
    shares = luck.expected_shares(args.hashrate, args.minutes * 60, args.share_difficulty)
    spread = 1.96 * luck.pool_estimate_spread(shares)
    low, high = args.hashrate * max(0.0, 1 - spread), args.hashrate * (1 + spread)
    report.result("expected_shares", "Shares in the window", shares, f"{shares:,.1f} on average")
    report.result("spread_95", "Normal spread (95 %)", spread, f"+/- {pct(spread)}")
    report.result("range_95", "Readings to expect", [low, high],
                  f"{units.format_hashrate(low)} to {units.format_hashrate(high)}")
    if args.reading is not None:
        inside = low <= args.reading <= high
        report.given("reading", "Pool shows", args.reading, units.format_hashrate(args.reading))
        report.result("reading_is_normal", "Your reading", inside,
                      "within normal chance" if inside else "outside normal chance: look for a cause")
    if shares < 30:
        report.notes.append("fewer than 30 shares: treat the range as a rough guide and use a longer window.")
    report.notes.append("SHA-256 share difficulty only. Rejected shares and downtime lower the reading as well.")
    return report


# --- the miner reader --------------------------------------------------------------------------------------------

READ_COLUMNS = ["read_at", "host", "error", "model", "uptime_s", "hashrate_hs", "hashrate_avg_hs", "power_w",
                "accepted", "rejected", "rejected_percent", "hardware_errors", "fans_rpm", "board_hashrates_hs",
                "board_chip_temps_c", "board_temps_c", "pool", "worker", "notes"]


def cmd_read(args: argparse.Namespace) -> int:
    hosts = miner_api.expand_targets(args.hosts)
    is_range = len(hosts) > len(args.hosts)
    if args.raw:
        if is_range or len(hosts) != 1:
            raise ValueError("--raw reads one miner at a time")
        print(json.dumps(miner_api.query(hosts[0], args.raw, args.port, args.timeout), indent=2))
        return 0

    round_number = 0
    while True:
        started = time.monotonic()
        found = miner_api.read_many(hosts, args.port, args.timeout)
        answered = [entry for entry in found if entry[1]]
        # In a range most addresses are not miners, so silence there is normal and only counted.
        shown = answered if is_range else found
        if args.format == "json":
            print(json.dumps([_as_dict(entry) for entry in shown], indent=None if args.watch else 2))
        elif args.format == "csv":
            _print_csv(shown, header=round_number == 0)
        else:
            if round_number:
                print()
            _print_miners(shown)
        if is_range:
            print(f"{len(answered)} of {len(hosts)} addresses answered on port {args.port}.", file=sys.stderr)
        sys.stdout.flush()
        round_number += 1
        if not args.watch or round_number == args.count:
            return 0 if len(answered) == len(shown) and answered else 1
        time.sleep(max(0.0, args.watch - (time.monotonic() - started)))


def _as_dict(entry: tuple[str, Optional[miner_api.Snapshot], Optional[str]]) -> dict[str, Any]:
    host, snapshot, error = entry
    if snapshot is None:
        return {"host": host, "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "error": error}
    return asdict(snapshot)


def _print_csv(entries: list[Any], header: bool) -> None:
    writer = csv.DictWriter(sys.stdout, READ_COLUMNS, extrasaction="ignore", lineterminator="\n")
    if header:
        writer.writeheader()
    for entry in entries:
        row = _as_dict(entry)
        boards = row.get("boards", [])
        row["board_hashrates_hs"] = [board["hashrate_hs"] for board in boards]
        row["board_chip_temps_c"] = [board["chip_temp_c"] for board in boards]
        row["board_temps_c"] = [board["board_temp_c"] for board in boards]
        writer.writerow({key: ";".join("" if v is None else str(v) for v in value) if isinstance(value, list) else value
                         for key, value in row.items()})


def measured_efficiency(s: miner_api.Snapshot) -> Optional[float]:
    """J/TH from the miner's own power reading; None without one, and for rates too low to be SHA-256 machines."""
    if s.power_w is None or not s.hashrate_avg_hs or s.hashrate_avg_hs < 1e11:
        return None
    return units.joules_per_terahash(s.power_w, s.hashrate_avg_hs)


def _print_miners(entries: list[Any]) -> None:
    def show(value: Any, text: str) -> str:
        return "-" if value is None else text.format(value)

    def rate(value: Optional[float]) -> str:
        return "-" if value is None else units.format_hashrate(value)

    table = [["Host", "model", "now", "average", "rejected", "chip max", "fans rpm", "power", "J/TH", "up"]]
    details = []
    for host, s, error in entries:
        if s is None:
            details.append(f"{host} ERROR   {error}")
            continue
        temps = [b.chip_temp_c or b.board_temp_c for b in s.boards if b.chip_temp_c or b.board_temp_c]
        table.append([host, s.model or "-", rate(s.hashrate_hs), rate(s.hashrate_avg_hs),
                      show(s.rejected_percent, "{:.2f} %"), show(max(temps) if temps else None, "{:.0f} C"),
                      "/".join(map(str, s.fans_rpm)) or "-", show(s.power_w, "{:,.0f} W"),
                      show(measured_efficiency(s), "{:.1f}"),
                      "-" if s.uptime_s is None else duration(s.uptime_s / 86400)])
        if s.boards:
            boards = "; ".join(
                f"{b.number}: " + ", ".join(filter(None, [
                    rate(b.hashrate_hs) if b.hashrate_hs is not None else "",
                    f"{b.chips} chips" if b.chips else "",
                    f"{b.chip_temp_c:.0f} C" if b.chip_temp_c else ""])) for b in s.boards)
            details.append(f"{host} boards  {boards}")
        if s.pool:
            details.append(f"{host} pool    {s.pool}")
        details += [f"{host} NOTE    {note}" for note in s.notes]
    print(time.strftime("Read %Y-%m-%d %H:%M:%S UTC", time.gmtime()))
    if len(table) > 1:
        print("\n".join(line.rstrip() for line in align(table)))
    if details:
        print("\n".join(details))
    if not entries:
        print("No miner answered.")


# --- parser ------------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mining_maths", description="Mining formulas for people who run ASIC miners. Percentages are written "
        "as 2 for 2 %. Bitcoin figures you leave out are read from mempool.space.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--json", action="store_true", help="print JSON with unrounded values")
    online = argparse.ArgumentParser(add_help=False)
    online.add_argument("--offline", action="store_true", help="never use the internet; all figures must be given")
    online.add_argument("--timeout", type=positive, default=10, metavar="S", help="seconds per request (default 10)")
    currency = argparse.ArgumentParser(add_help=False)
    currency.add_argument("--currency", type=str.upper, default="USD", metavar="CODE",
                          help="USD (default), EUR, GBP, CAD, CHF, AUD or JPY; any code if you give the price")
    chain_args = argparse.ArgumentParser(add_help=False)
    chain_args.add_argument("--coin", choices=list(income.COINS), default="bitcoin")
    chain_args.add_argument("--difficulty", type=positive, help="network difficulty")
    market = argparse.ArgumentParser(add_help=False)
    market.add_argument("--reward", type=positive, help="coins paid to the miner per block, fees included")
    market.add_argument("--price", type=positive, help="price of one coin")
    machine = argparse.ArgumentParser(add_help=False)
    machine.add_argument("--hashrate", type=hashrate, required=True, help="with its unit: 200TH, 16GH, 840kSol")
    machine.add_argument("--watts", type=positive, required=True, help="power at the wall")
    running = argparse.ArgumentParser(add_help=False)
    running.add_argument("--pool-fee", type=percent, default=0.02, metavar="PCT", help="percent (default 2)")
    running.add_argument("--uptime", type=running_percent, default=0.95, metavar="PCT", help="percent (default 95)")
    rate = argparse.ArgumentParser(add_help=False)
    rate.add_argument("--rate", type=not_negative, required=True, help="electricity price per kWh")
    estimate = [output, online, currency, chain_args, market, running]

    def add(name: str, run: Any, text: str, parents: list[argparse.ArgumentParser]) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, parents=parents, help=text, description=text)
        sub.set_defaults(run=run)
        return sub

    add("income", cmd_income, "coins, revenue, power cost and margin per day", [*estimate, machine, rate])
    add("breakeven", cmd_breakeven, "highest power price that still covers electricity", [*estimate, machine])
    sub = add("compare", cmd_compare, "several machines from a CSV file, side by side", [*estimate, rate])
    sub.add_argument("file", help="CSV with the columns name, algorithm, hashrate, watts")
    sub.add_argument("--sort", choices=["margin", "breakeven", "revenue", "file"], default="margin")
    sub = add("payback", cmd_payback, "days to cover a cost, for a range of difficulty and price changes",
              [*estimate, machine, rate])
    sub.add_argument("--cost", type=positive, required=True, help="machine, delivery, installation")
    sub.add_argument("--monthly-fee", type=not_negative, default=0.0, help="hosting or other fixed cost per month")
    sub.add_argument("--halving-in-days", type=not_negative, help="days to the next halving, if not read live")
    sub.add_argument("--years", type=positive, default=5, help="how far to look (default 5)")
    sub = add("solo", cmd_solo, "chance of finding a block alone", [output, online, chain_args])
    sub.add_argument("--hashrate", type=hashrate, required=True, help="with its unit: 1.2TH, 500GH")
    sub.add_argument("--days", type=positive, default=365, help="period to look at (default 365)")
    sub = add("difficulty", cmd_difficulty, "estimate of the next Bitcoin difficulty change", [output, online])
    sub.add_argument("--blocks", type=whole, help="blocks since the first block of the period (1 to 2015)")
    sub.add_argument("--elapsed-hours", type=positive, help="hours those blocks took")
    sub = add("halving", cmd_halving, "block subsidy now and after the next halvings", [output, online])
    sub.add_argument("--coin", choices=list(chain.HALVING_RULES), default="bitcoin")
    sub.add_argument("--height", type=block_height, help="block height")
    sub = add("hosting", cmd_hosting, "monthly hosting bill and all-in price per kWh", [output, currency, rate])
    sub.add_argument("--watts", type=positive, required=True, help="power per machine at the wall")
    sub.add_argument("--machines", type=whole, default=1)
    sub.add_argument("--monthly-fee", type=not_negative, default=0.0, help="fee per machine per month")
    sub.add_argument("--uptime", type=running_percent, default=1.0, metavar="PCT", help="percent (default 100)")
    sub.add_argument("--days", type=positive, default=income.DAYS_PER_MONTH, help="days in the month (default 30.4375)")
    sub = add("circuit", cmd_circuit, "current draw and machines per circuit", [output])
    sub.add_argument("--watts", type=positive, required=True, help="power per machine at the wall")
    sub.add_argument("--volts", type=positive, required=True, help="120, 208 or 240 in the US, 230 in Europe")
    sub.add_argument("--breaker", type=positive, required=True, help="breaker rating in amps")
    sub.add_argument("--machines", type=whole, default=1)
    sub.add_argument("--continuous", type=running_percent, default=0.8, metavar="PCT",
                     help="share of the breaker rating allowed for a constant load (default 80, the US rule)")
    sub.add_argument("--power-factor", type=positive, default=1.0, help="from the power supply label (default 1)")
    sub = add("heat", cmd_heat, "heat output and the airflow to carry it away", [output])
    sub.add_argument("--watts", type=positive, required=True, help="power per machine at the wall")
    sub.add_argument("--machines", type=whole, default=1)
    way = sub.add_mutually_exclusive_group()
    way.add_argument("--rise", type=positive, default=15, help="allowed warming of the air in C (default 15)")
    way.add_argument("--cfm", type=positive, help="known airflow in CFM: prints the warming instead")
    sub.add_argument("--altitude", type=_number, default=0, help="metres above sea level (default 0)")
    sub = add("noise", cmd_noise, "is the pool's hashrate reading off, or is it chance?", [output])
    sub.add_argument("--hashrate", type=hashrate, required=True, help="what the machine really does: 200TH")
    sub.add_argument("--share-difficulty", type=positive, required=True, help="as shown by the pool or miner")
    sub.add_argument("--minutes", type=positive, required=True, help="window the pool averages over")
    sub.add_argument("--reading", type=hashrate, help="what the pool shows, to check it")

    sub = add("read", cmd_read, "read miners on your own network through port 4028 (read-only)", [])
    sub.add_argument("hosts", nargs="+", metavar="address",
                     help="192.168.1.50, 192.168.1.50-60, 192.168.1.0/28 or a local host name")
    sub.add_argument("--format", choices=["table", "json", "csv"], default="table")
    sub.add_argument("--json", dest="format", action="store_const", const="json", help="same as --format json")
    sub.add_argument("--watch", type=positive, metavar="S", help="repeat every S seconds until Ctrl+C (at least 5)")
    sub.add_argument("--count", type=whole, help="with --watch: stop after this many readings")
    sub.add_argument("--raw", choices=miner_api.READ_ONLY_COMMANDS, help="print one untouched reply of one miner")
    sub.add_argument("--port", type=whole, default=miner_api.DEFAULT_PORT)
    sub.add_argument("--timeout", type=positive, default=5, metavar="S", help="seconds per request (default 5)")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a pool name in another script must not crash an old console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "watch", None) and args.watch < 5:
        parser.error("--watch must be at least 5 seconds, to leave the miner time for its work")
    try:
        result = args.run(args)
        if isinstance(result, Report):
            print(result.as_json() if args.json else result.as_text())
            return 0
        return int(result)
    except KeyboardInterrupt:
        return 130
    except (live.LiveDataError, miner_api.MinerError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
