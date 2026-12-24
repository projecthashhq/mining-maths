"""Known values. The arithmetic in the comments was done apart from the code, so it can be followed by hand."""
import math
import unittest

import mining_maths as mm
from mining_maths import chain, income


class Income(unittest.TestCase):
    def test_hashes_per_difficulty_match_each_networks_easiest_target(self):
        # Expected tries per block = 2^256 / (target + 1). Targets as written in the node software.
        easiest = {
            "bitcoin": 0xFFFF << 208, "litecoin": 0xFFFF << 208, "dogecoin": 0xFFFF << 208,
            "zcash": 0x07FFFF << 224,  # 2^243 - 1 in its compact form, 0x1f07ffff
            "kaspa": 2**255 - 1,
        }
        self.assertEqual(set(easiest), set(mm.COINS))
        for name, target in easiest.items():
            exact = 2**256 / (target + 1)
            # 2^32 is a shorthand that is 1/65536 = 0.0015 % low; nothing else may differ.
            self.assertAlmostEqual(mm.COINS[name].hashes_per_difficulty / exact, 1, delta=1.6e-5, msg=name)

    def test_coins_per_day(self):
        # 100 TH/s at difficulty 100 T: the 1e14 cancels, leaving 86,400 / 4,294,967,296 = 0.0000201165676 blocks.
        # x 3.125 BTC = 0.0000628642738 BTC.  x 0.98 (fee) x 0.95 (uptime) = 0.0000585266389 BTC.
        self.assertAlmostEqual(mm.expected_blocks_per_day(1e14, 1e14), 2.01165676e-5, places=12)
        self.assertAlmostEqual(mm.coins_per_day(1e14, 1e14, 3.125), 6.28642738e-5, places=12)
        self.assertAlmostEqual(mm.coins_per_day(1e14, 1e14, 3.125, pool_fee=0.02, uptime=0.95), 5.85266389e-5, places=12)

    def test_whole_network_finds_the_target_number_of_blocks(self):
        # Kaspa: 10 blocks a second need difficulty * 2 * 10 hashes a second. That rate must find 864,000 a day.
        self.assertAlmostEqual(mm.expected_blocks_per_day(1.25e16 * 2 * 10, 1.25e16, mm.COINS["kaspa"]), 864_000)

    def test_hashprice(self):
        # 1 PH/s is 10 x 100 TH/s: 0.000628642738 BTC x 50,000 = 31.4321369 a day.
        self.assertAlmostEqual(mm.hashprice(1e14, 3.125, 50_000), 31.4321369, places=6)

    def test_break_even(self):
        # 3,000 W for 24 h = 72 kWh. 3.60 a day / 72 = 0.05 per kWh.
        self.assertAlmostEqual(mm.break_even_rate(3.60, 3000), 0.05)
        # Hashprice 36, 15 J/TH: 36 / (24 x 15) = 0.10. With a 2 % fee: 0.098.
        self.assertAlmostEqual(mm.break_even_rate_from_hashprice(36, 15), 0.10)
        self.assertAlmostEqual(mm.break_even_rate_from_hashprice(36, 15, 0.02), 0.098)

    def test_both_break_even_formulas_agree_and_uptime_cancels(self):
        for uptime in (0.5, 0.95, 1.0):
            coins = mm.coins_per_day(200e12, 1.3e14, 3.15, pool_fee=0.02, uptime=uptime)
            long_way = mm.break_even_rate(coins * 60_000, 3000, uptime)
            short_way = mm.break_even_rate_from_hashprice(mm.hashprice(1.3e14, 3.15, 60_000), 15, 0.02)
            self.assertAlmostEqual(long_way, short_way, places=12)

    def test_power_cost(self):
        # 3.5 kW x 24 h x 0.95 = 79.8 kWh. x 0.08 = 6.384.
        self.assertAlmostEqual(mm.power_cost_per_day(3500, 0.08, 0.95), 6.384)

    def test_difficulty_effect(self):
        self.assertAlmostEqual(mm.income_factor(0.25), 0.8)  # 1 / 1.25
        self.assertAlmostEqual(mm.income_factor(-0.2), 1.25)  # 1 / 0.8

    def test_fractions_are_checked(self):
        with self.assertRaises(ValueError):
            mm.coins_per_day(1e14, 1e14, 3.125, pool_fee=2)  # 2 % is 0.02
        with self.assertRaises(ValueError):
            mm.coins_per_day(1e14, 0, 3.125)


class Payback(unittest.TestCase):
    def test_level_income(self):
        self.assertEqual(mm.payback_days(100, 3, 1, 0.0), 50)  # 2 a day, 100 / 2

    def test_halving(self):
        # Days 1 to 10 leave 2 each = 20. Then 1.50 - 1 = 0.50 a day for the other 80 = 160 days. Total 170.
        self.assertEqual(mm.payback_days(100, 3, 1, 0.0, halving_in_days=10, halving_factor=0.5), 170)

    def test_difficulty_growth(self):
        # +100 % a month halves income every 30.4375 days: revenue 3 falls to the running cost of 1 after
        # 30.4375 x log2(3) = 48.2 days. All margin until then is below 3 x 30.4375 / ln 2 = 131.7 minus 48 = 84.
        self.assertIsNone(mm.payback_days(100, 3, 1, 1.0))
        # Day 2 at +100 % a month earns 2^(-1/30.4375) = 0.97748 of day 1, so 197 needs a second, not a third, day.
        self.assertEqual(mm.payback_days(197, 100, 0, 1.0), 2)
        self.assertEqual(mm.payback_days(198, 100, 0, 1.0), 3)

    def test_table_has_a_row_per_difficulty_and_a_column_per_price(self):
        table = mm.payback_table(100, 3, 1, (0.0, 0.05), (-0.5, 0.0, 1.0))
        self.assertEqual(table[0], [200, 50, 20])  # 0.50, 2 and 5 a day
        self.assertGreater(table[1][1], 50)


class Chain(unittest.TestCase):
    def test_bitcoin_subsidy(self):
        for height, coins in ((0, 50), (209_999, 50), (210_000, 25), (840_000, 3.125), (1_050_000, 1.5625)):
            self.assertEqual(mm.subsidy_at_height(height), coins)
        # 13th halving: 5,000,000,000 / 8192 = 610,351.56 satoshis, cut to 610,351.
        self.assertEqual(mm.subsidy_at_height(13 * 210_000), 0.00610351)
        self.assertEqual(mm.subsidy_at_height(33 * 210_000), 0)

    def test_total_supply_stays_below_21_million(self):
        satoshis = sum(210_000 * round(mm.subsidy_at_height(i * 210_000) * 1e8) for i in range(64))
        self.assertEqual(satoshis, 2_099_999_997_690_000)

    def test_litecoin_subsidy(self):
        self.assertEqual(mm.subsidy_at_height(3_235_801, "litecoin"), 6.25)  # three halvings of 840,000: 50 / 8

    def test_next_halving(self):
        self.assertEqual(mm.next_halving_height(981_481), 1_050_000)
        self.assertEqual(mm.next_halving_height(1_050_000), 1_260_000)

    def test_retarget_reproduces_a_real_one(self):
        # Mainnet period 977,760 to 979,775. Header times of its first and last block: 1795756640 and 1797059766,
        # so 1,303,126 s. The header stores the target as 24 bits: 127,139 before, 136,969 after (block 979,776),
        # both with the same exponent. Target grows as difficulty falls: 127,139 x 1,303,126 / 1,209,600 = 136,969.4,
        # cut to 136,969. Measuring to block 979,776 instead would give 136,972.
        change = mm.retarget_change(1797059766 - 1795756640)
        self.assertAlmostEqual(change, -0.0717705, places=7)
        self.assertEqual(int((386003107 & 0xFFFFFF) / (1 + change)), 386012937 & 0xFFFFFF)
        self.assertEqual(int((386003107 & 0xFFFFFF) / (1 + mm.retarget_change(1797059800 - 1795756640))), 136_972)

    def test_retarget_limits(self):
        self.assertEqual(mm.retarget_change(1), 3)  # x4
        self.assertEqual(mm.retarget_change(10**9), -0.75)  # /4

    def test_estimate(self):
        # 1,000 gaps of 500 s. 2,015 x 500 = 1,007,500 s, and 1,209,600 / 1,007,500 = 1.2005955.
        estimate = mm.estimate_retarget(1000, 500_000)
        self.assertAlmostEqual(estimate.change, 0.2005955, places=6)
        self.assertEqual(estimate.blocks_left, 1016)
        # Spread: 1.645 x sqrt(1,015 / (1,000 x 2,015)) = 1.645 x 0.0224440 = 0.0369204.
        self.assertAlmostEqual(estimate.low, 1.2005955 / 1.0369204 - 1, places=5)
        self.assertAlmostEqual(estimate.high, 1.2005955 / 0.9630796 - 1, places=5)

    def test_estimate_has_no_spread_when_the_period_is_complete(self):
        estimate = mm.estimate_retarget(2015, 2015 * 600)
        self.assertAlmostEqual(estimate.low, estimate.high)
        self.assertEqual(estimate.blocks_left, 1)
        for gaps in (0, 2016):
            with self.assertRaises(ValueError):
                mm.estimate_retarget(gaps, 1000)

    def test_spread_formula_against_a_simulation(self):
        # Gamma(n) is the time n blocks take. Compare the real period length with the one estimated at gap 500.
        import random
        rng = random.Random(1)
        errors = []
        for _ in range(4000):
            seen, rest = rng.gammavariate(500, 1), rng.gammavariate(1515, 1)
            errors.append((seen + rest) / (seen / 500 * 2015) - 1)
        inside = sum(abs(e) <= 1.645 * math.sqrt(1515 / (500 * 2015)) for e in errors) / len(errors)
        self.assertAlmostEqual(inside, 0.90, delta=0.02)


class Luck(unittest.TestCase):
    def test_chance(self):
        # One block expected: 1 - 1/e = 0.6321206.
        self.assertAlmostEqual(mm.chance_of_block(1 / 365, 365), 0.6321206, places=7)
        # Tiny chances must not be lost to rounding: 1 - e^-x is x for a very small x.
        self.assertAlmostEqual(mm.chance_of_block(1e-18, 1) / 1e-18, 1)

    def test_wait(self):
        self.assertAlmostEqual(mm.days_until_chance(1 / 100, 0.5), 69.3147, places=4)  # 100 x ln 2
        self.assertAlmostEqual(mm.chance_of_block(0.01, mm.days_until_chance(0.01, 0.9)), 0.9)

    def test_shares(self):
        # 200 TH/s for 600 s = 1.2e17 hashes. / (1,000,000 x 4,294,967,296) = 27.9397 shares.
        self.assertAlmostEqual(mm.expected_shares(200e12, 600, 1e6), 27.9397, places=4)
        self.assertAlmostEqual(mm.hashrate_from_shares(27.9397, 600, 1e6) / 200e12, 1, places=5)
        self.assertAlmostEqual(mm.pool_estimate_spread(400), 0.05)  # 1 / 20


class Site(unittest.TestCase):
    def test_circuit(self):
        # 3,000 W / 240 V = 12.5 A. A 30 A breaker allows 24 A: one machine, a second would need 25 A.
        check = mm.circuit_check(3000, 240, 30, machines=2)
        self.assertEqual((check.amps_per_machine, check.usable_amps, check.machines_that_fit, check.fits),
                         (12.5, 24, 1, False))
        self.assertAlmostEqual(check.load_share, 25 / 30)

    def test_circuit_exactly_at_the_limit_fits(self):
        # 3,840 W / 240 V = 16 A = 80 % of 20 A. 1,440 W / 120 V = 12 A = 80 % of 15 A.
        self.assertTrue(mm.circuit_check(3840, 240, 20).fits)
        self.assertEqual(mm.circuit_check(1440, 120, 15).machines_that_fit, 1)
        self.assertEqual(mm.circuit_check(1441, 120, 15).machines_that_fit, 0)

    def test_heat(self):
        self.assertAlmostEqual(mm.heat_btu_per_hour(1000), 3412.14, places=2)

    def test_airflow(self):
        # 1,000 W / (1.204 x 1,006 x 10 K) = 0.0825623 m3/s. x 2,118.88 = 174.94 CFM.
        self.assertAlmostEqual(mm.airflow_cfm(1000, 10), 174.94, places=2)
        # The heating trade's rule BTU/h = 1.08 x CFM x F gives 3,412.14 / (1.08 x 18) = 175.5: within 1 %.
        self.assertAlmostEqual(mm.airflow_cfm(1000, 10) / 175.5, 1, delta=0.01)
        self.assertAlmostEqual(mm.temperature_rise_c(1000, mm.airflow_cfm(1000, 10)), 10)

    def test_thin_air_needs_more_airflow(self):
        # Standard atmosphere at 1,500 m: 0.96616^5.25588 = 0.8345 of sea-level pressure.
        density = mm.air_density_at(1500)
        self.assertAlmostEqual(density / 1.204, 0.8345, places=4)
        self.assertAlmostEqual(mm.airflow_cfm(1000, 10, density) / mm.airflow_cfm(1000, 10), 1 / 0.8345, places=3)

    def test_hosting(self):
        # 3.5 kW x 24 x 30 x 0.95 x 2 machines = 4,788 kWh. x 0.07 = 335.16, + 2 x 10 = 355.16.
        # 355.16 / 4,788 = 0.0741771 per kWh.
        bill = mm.hosting_cost(3500, 0.07, monthly_fee=10, machines=2, uptime=0.95, days=30)
        self.assertAlmostEqual(bill.kwh, 4788)
        self.assertAlmostEqual(bill.total, 355.16)
        self.assertAlmostEqual(bill.all_in_rate, 0.0741771, places=7)


class Units(unittest.TestCase):
    def test_parse(self):
        for text, value in (("200TH", 2e14), ("200 TH/s", 2e14), ("1.2T", 1.2e12), ("16 gh/s", 1.6e10),
                            ("840kSol", 8.4e5), ("840 KSol/s", 8.4e5), ("9,500 MH", 9.5e9), ("950 Sol/s", 950)):
            self.assertAlmostEqual(mm.parse_hashrate(text) / value, 1, msg=text)

    def test_a_number_without_unit_is_refused(self):
        for text in ("200", "", "TH", "-5TH", "200 W", "1.2.3TH"):
            with self.assertRaises(ValueError, msg=text):
                mm.parse_hashrate(text)

    def test_format(self):
        self.assertEqual(mm.format_hashrate(2e14), "200.00 TH/s")
        self.assertEqual(mm.format_hashrate(8.4e5, "Sol"), "840.00 kSol/s")
        self.assertEqual(mm.format_hashrate(0), "0.00 H/s")

    def test_efficiency(self):
        self.assertAlmostEqual(mm.joules_per_terahash(3000, 200e12), 15)
        self.assertAlmostEqual(mm.watts_from_efficiency(15, 200e12), 3000)

    def test_public_names_exist(self):
        for name in mm.__all__:
            self.assertTrue(hasattr(mm, name), name)
        self.assertEqual(income.DAYS_PER_MONTH, 30.4375)
        self.assertEqual(chain.TARGET_TIMESPAN, 1_209_600)


if __name__ == "__main__":
    unittest.main()
