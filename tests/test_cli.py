"""The command line and the live-data module. No test uses the internet."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from mining_maths import live
from mining_maths.cli import main

from .fake_miner import FakeMiner

OFFLINE = ["--offline", "--difficulty", "1e14", "--reward", "3.125", "--price", "50000"]
MACHINE = ["--hashrate", "100TH", "--watts", "1500"]
HASHES = {"/blocks/tip/hash": "tiphash", "/block-height/979776": "starthash"}
ANSWERS = {
    "/block/tiphash": {"height": 981_481, "timestamp": 1_798_151_252, "difficulty": 134676186573113.9},
    "/block/starthash": {"height": 979_776, "timestamp": 1_797_059_800, "difficulty": 134676186573113.9},
    "/v1/mining/reward-stats/144": {"startBlock": 981_338, "endBlock": 981_481, "totalReward": "45383092459"},
    "/v1/prices": {"time": 1_798_151_708, "USD": 49248, "EUR": 46032},
}


def fake_fetch(path, timeout=10):
    return HASHES[path] if path in HASHES else json.dumps(ANSWERS[path])


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as stop:  # argparse
            code = stop.code
    return code, out.getvalue(), err.getvalue()


def run_json(*argv):
    code, out, err = run(*argv, "--json")
    assert code == 0, err
    return json.loads(out)


class Offline(unittest.TestCase):
    def setUp(self):
        patch = mock.patch("urllib.request.urlopen", side_effect=AssertionError("the internet was used"))
        patch.start()
        self.addCleanup(patch.stop)

    def test_income(self):
        # From test_formulas: 0.0000585266389 BTC a day. x 50,000 = 2.92633. Power 1.5 kW x 24 x 0.95 = 34.2 kWh
        # x 0.05 = 1.71. Left 1.21633. Break-even 2.92633 / 34.2 = 0.0855653.
        r = run_json("income", *MACHINE, "--rate", "0.05", *OFFLINE)["results"]
        self.assertAlmostEqual(r["coins_per_day"], 5.85266e-5, places=9)
        self.assertAlmostEqual(r["power_per_day"], 1.71)
        self.assertAlmostEqual(r["margin_per_day"], 1.21633, places=4)
        self.assertAlmostEqual(r["break_even_rate"], 0.0855653, places=6)

    def test_every_command_prints_text_and_json(self):
        sample = str(Path(__file__).parent.parent / "examples" / "machines.csv")
        for argv in (
            ["income", *MACHINE, "--rate", "0.05", *OFFLINE],
            ["breakeven", *MACHINE, *OFFLINE],
            ["compare", sample, "--rate", "0.05", *OFFLINE],
            ["payback", *MACHINE, "--rate", "0.05", "--cost", "500", *OFFLINE],
            ["solo", "--hashrate", "1TH", "--offline", "--difficulty", "1e14"],
            ["difficulty", "--blocks", "1000", "--elapsed-hours", "160"],
            ["halving", "--height", "900000"],
            ["hosting", "--watts", "3500", "--rate", "0.07", "--monthly-fee", "10"],
            ["circuit", "--watts", "3500", "--volts", "240", "--breaker", "30"],
            ["heat", "--watts", "3500"],
            ["noise", "--hashrate", "200TH", "--share-difficulty", "1e6", "--minutes", "60", "--reading", "190TH"],
        ):
            code, text, err = run(*argv)
            self.assertEqual((code, err), (0, ""), argv)
            self.assertTrue(text.isascii(), argv)
            data = run_json(*argv)
            self.assertEqual(data["command"], argv[0])
            self.assertTrue(data["inputs"] and data["results"], argv)

    def test_zcash_and_kaspa(self):
        # Zcash: 1 MSol/s = 86.4e9 Sol a day. / (1e8 x 8,192.0156) = 0.105468. x 1.25 = 0.131835 ZEC.
        zcash = run_json("income", "--coin", "zcash", "--hashrate", "1MSol", "--watts", "1500", "--rate", "0", "--offline",
                         "--difficulty", "1e8", "--reward", "1.25", "--price", "1", "--pool-fee", "0", "--uptime", "100")
        self.assertAlmostEqual(zcash["results"]["coins_per_day"], 0.131835, places=5)
        # Kaspa: 1 TH/s = 8.64e16 hashes a day. / (1e16 x 2) = 4.32 blocks. x 2 = 8.64 KAS.
        kaspa = run_json("income", "--coin", "kaspa", "--hashrate", "1TH", "--watts", "100", "--rate", "0", "--offline",
                         "--difficulty", "1e16", "--reward", "2", "--price", "1", "--pool-fee", "0", "--uptime", "100")
        self.assertAlmostEqual(kaspa["results"]["coins_per_day"], 8.64)

    def test_missing_figures_are_named(self):
        code, out, err = run("income", *MACHINE, "--rate", "0.05", "--offline", "--price", "50000")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--difficulty --reward", err)
        code, _, err = run("income", "--coin", "litecoin", *MACHINE, "--rate", "0.05")
        self.assertEqual(code, 2)
        self.assertIn("Bitcoin only", err)

    def test_likely_typing_errors_are_caught(self):
        for extra in (["--uptime", "0.95"], ["--pool-fee", "120"], ["--hashrate", "200"], ["--rate", "-1"],
                      ["--watts", "0"], ["--price", "nan"]):
            code, _, _ = run("income", *MACHINE, "--rate", "0.05", *OFFLINE, *extra)
            self.assertEqual(code, 2, extra)

    def test_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "m.csv"
            path.write_text("name,algorithm,hashrate,watts\nA,sha256,100TH,3000\nB,SHA256,100TH,1500\nC,scrypt,9GH,3000\n",
                            encoding="utf-8")
            data = run_json("compare", str(path), "--rate", "0.05", *OFFLINE)
            self.assertEqual([m["name"] for m in data["machines"]], ["B", "A"])  # best first
            self.assertIn("C", data["notes"][0])
            path.write_text("name,algorithm,hashrate,watts\nA,sha256,100,3000\n", encoding="utf-8")
            code, _, err = run("compare", str(path), "--rate", "0.05", *OFFLINE)
            self.assertEqual(code, 2)
            self.assertIn("line 2", err)
            path.write_text("name,watts\nA,3000\n", encoding="utf-8")
            self.assertIn("algorithm, hashrate", run("compare", str(path), "--rate", "0.05", *OFFLINE)[2])
        self.assertEqual(run("compare", "no-such-file.csv", "--rate", "0.05", *OFFLINE)[0], 2)


class Live(unittest.TestCase):
    def test_missing_figures_are_fetched_and_dated(self):
        with mock.patch.object(live, "fetch", fake_fetch):
            data = run_json("income", *MACHINE, "--rate", "0.05", "--price", "50000")
            text = run("income", *MACHINE, "--rate", "0.05")[1]
        # 45,383,092,459 satoshis / 144 blocks = 3.15160364 BTC.
        self.assertAlmostEqual(data["inputs"]["reward_per_block"], 3.15160364, places=8)
        self.assertEqual(data["inputs"]["price"], 50000)
        self.assertEqual(data["inputs"]["data_sources"]["price"], "given by you")
        self.assertIn("block 981,481 of 2026-12-24 22:27 UTC", text)

    def test_difficulty(self):
        with mock.patch.object(live, "fetch", fake_fetch):
            data = run_json("difficulty")
        # 1,705 gaps in 1,091,452 s = 640.148 s. 1,209,600 / (2,015 x 640.148) = 0.937748.
        self.assertAlmostEqual(data["results"]["change"], -0.062252, places=5)
        self.assertEqual(data["results"]["blocks_left"], 311)

    def test_halving_counted_in_payback(self):
        with mock.patch.object(live, "fetch", fake_fetch):
            data = run_json("payback", *MACHINE, "--rate", "0.05", "--cost", "500")
        # 1,050,000 - 981,481 = 68,519 blocks x 600 s = 475.83 days.
        self.assertAlmostEqual(data["inputs"]["halving_in_days"], 475.83, places=2)

    def test_failures_are_explained(self):
        limited = urllib.error.HTTPError("u", 429, "Too Many", None, io.BytesIO())
        for failure, words in ((limited, "too many requests"), (urllib.error.URLError("no route"), "no route"),
                               (TimeoutError("timed out"), "timed out")):
            with mock.patch("urllib.request.urlopen", side_effect=failure):
                code, out, err = run("income", *MACHINE, "--rate", "0.05")
            self.assertEqual((code, out), (1, ""))
            self.assertIn(words, err)
            self.assertIn("--offline", err)
        limited.close()

    def test_nonsense_is_not_used(self):
        for answer in ("<html>", "{}", '{"height":1,"timestamp":1,"difficulty":0}'):
            with mock.patch.object(live, "fetch", lambda path, timeout=10, answer=answer: answer):
                self.assertEqual(run("solo", "--hashrate", "1TH")[0], 1, answer)


class Read(unittest.TestCase):
    def test_formats(self):
        with FakeMiner("antminer_style") as miner:
            where = ["read", "127.0.0.1", "--port", str(miner.port)]
            code, table, _ = run(*where)
            self.assertEqual(code, 0)
            self.assertIn("201.50 TH/s", table)
            self.assertEqual(json.loads(run(*where, "--json")[1])[0]["model"], "Synthetic A")
            row = next(csv.DictReader(io.StringIO(run(*where, "--format", "csv")[1])))
            self.assertEqual((row["host"], row["fans_rpm"]), ("127.0.0.1", "5400;5410;5390;0"))
            self.assertIn("STATS", json.loads(run(*where, "--raw", "stats")[1]))

    def test_watch_prints_one_json_line_per_reading(self):
        with FakeMiner("avalon_style") as miner, mock.patch("time.sleep"):
            code, out, _ = run("read", "127.0.0.1", "--port", str(miner.port), "--json", "--watch", "5", "--count", "3")
        self.assertEqual((code, len([json.loads(line) for line in out.splitlines()])), (0, 3))

    def test_exit_codes(self):
        self.assertEqual(run("read", "8.8.8.8")[0], 2)
        self.assertEqual(run("read", "127.0.0.1", "--watch", "1")[0], 2)
        with FakeMiner("whatsminer_style") as miner:
            port = str(miner.port)
        code, out, _ = run("read", "127.0.0.1", "--port", port, "--timeout", "1")
        self.assertEqual(code, 1)
        self.assertIn("ERROR", out)


if __name__ == "__main__":
    unittest.main()
