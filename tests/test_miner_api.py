"""The port 4028 reader, against synthetic replies and pretend miners on 127.0.0.1 only."""
import json
import socket
import threading
import time
import unittest
from unittest import mock

from mining_maths import miner_api
from mining_maths.miner_api import MinerError, build_snapshot, expand_targets, number, parse_reply, query, read_many

from .fake_miner import FakeMiner


class Addresses(unittest.TestCase):
    def test_single_range_and_block(self):
        self.assertEqual(expand_targets(["192.168.1.50"]), ["192.168.1.50"])
        self.assertEqual(expand_targets(["10.0.0.8-10"]), ["10.0.0.8", "10.0.0.9", "10.0.0.10"])
        self.assertEqual(expand_targets(["10.0.0.255-10.0.1.1"]), ["10.0.0.255", "10.0.1.0", "10.0.1.1"])
        self.assertEqual(expand_targets(["192.168.1.0/30"]), ["192.168.1.1", "192.168.1.2"])
        self.assertEqual(expand_targets(["192.168.1.7/32"]), ["192.168.1.7"])

    def test_repeats_are_read_once(self):
        self.assertEqual(len(expand_targets(["10.0.0.1-5", "10.0.0.3", "10.0.0.5-6"])), 6)

    def test_public_addresses_are_refused(self):
        for target in ("8.8.8.8", "8.8.8.0/24", "172.32.0.1", "192.169.0.1", "100.64.0.1", "0.0.0.0/0",
                       "192.168.255.250-192.169.0.5", "9.255.255.250-10.0.0.5"):
            with self.assertRaisesRegex(ValueError, "not a local network|limit", msg=target):
                expand_targets([target])

    def test_unusable_input(self):
        for target in ("", "192.168.1", "192.168.1.300", "192.168.1.9-5", "10.0.0.0/8", "http://10.0.0.1", "-x", "300"):
            with self.assertRaises(ValueError, msg=target):
                expand_targets([target])

    def test_a_name_that_points_to_a_public_address_is_refused_before_connecting(self):
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 0))]
        with mock.patch("socket.getaddrinfo", return_value=answer), mock.patch("socket.create_connection") as connect:
            with self.assertRaisesRegex(ValueError, "not a local network"):
                query("miner.example", "summary")
            connect.assert_not_called()


class Parsing(unittest.TestCase):
    def test_null_and_missing_comma(self):
        reply = parse_reply(b'{"STATS":[{"Type":"A"}{"GHS 5s":"1.5"}],"id":1}\x00')
        self.assertEqual(reply["STATS"], [{"Type": "A"}, {"GHS 5s": "1.5"}])

    def test_braces_inside_a_string_are_left_alone(self):
        text = {"POOLS": [{"User": 'a}{b"}{\\'}]}
        self.assertEqual(parse_reply(json.dumps(text).encode()), text)

    def test_bad_replies(self):
        for raw in (b"", b"\x00", b'{"SUMMARY":[{"Elapsed":1', b"[1]", b"hello"):
            with self.assertRaises(MinerError, msg=raw):
                parse_reply(raw)

    def test_number(self):
        for value, expected in (("90.12", 90.12), (" 29 ", 29), ("1,234", 1234), (0, 0), ("", None), ("--", None),
                                (None, None), (True, None), ("nan", None), ([], None)):
            self.assertEqual(number(value), expected, value)

    def test_hashrate_units(self):
        # The same 200 TH/s written four ways.
        for row in ({"MHS av": 200_000_000}, {"GHS av": "200000.0"}, {"THS av": 200}, {"KHS av": 2e11}):
            self.assertEqual(miner_api.hashrate(row, "av"), 2e14, row)
        self.assertEqual(miner_api.hashrate({"GHS 5s": 0, "GHS av": 5}, "5s", "av"), 0)  # zero is a reading
        self.assertIsNone(miner_api.hashrate({}, "av"))

    def test_board_rate_units(self):
        # Three boards of 67 TH/s, reported in MH, GH or TH, on a machine doing 201 TH/s.
        for unit in (1e6, 1e9, 1e12):
            self.assertEqual(miner_api._board_rate_unit([67e12 / unit] * 3, 201e12), unit)
        self.assertIsNone(miner_api._board_rate_unit([5.0], 201e12))


class Snapshots(unittest.TestCase):
    def read(self, name):
        with FakeMiner(name) as miner:
            return miner_api.read_miner("127.0.0.1", miner.port, 3), miner

    def test_antminer_style(self):
        s, _ = self.read("antminer_style")
        self.assertEqual((s.model, s.uptime_s, s.hashrate_hs, s.hashrate_avg_hs), ("Synthetic A", 86400, 201.5e12, 2e14))
        self.assertAlmostEqual(s.rejected_percent, 0.2)  # 10,000 / 5,000,000 by difficulty, not 20 / 5,020 by count
        self.assertEqual(s.fans_rpm, [5400, 5410, 5390, 0])  # fan_num is 4, so one of the empty slots is a dead fan
        self.assertEqual([b.chip_temp_c for b in s.boards], [71, 73, 70])
        self.assertEqual([b.board_temp_c for b in s.boards], [61, 63, 60])
        self.assertAlmostEqual(sum(b.hashrate_hs for b in s.boards) / 201.5e12, 1, places=6)
        self.assertEqual((s.pool, s.worker), ("stratum+tcp://pool.example:3333", "example.worker1"))
        self.assertEqual(s.notes, ["a fan reports 0 rpm"])

    def test_whatsminer_style(self):
        s, miner = self.read("whatsminer_style")
        self.assertEqual((s.hashrate_hs, s.hashrate_avg_hs, s.power_w), (181e12, 180e12, 3330))
        self.assertEqual(s.fans_rpm, [4800, 4850])
        self.assertEqual([b.chip_temp_c for b in s.boards], [83, 85.5, 55])
        self.assertIsNone(s.hardware_errors)  # not reported, so not zero
        self.assertEqual(s.notes, ["no pool connection is active", "board 3 reports no hashrate",
                                   "no answer to: stats, version"])
        self.assertIn({"cmd": "summary"}, miner.requests)  # asked again in this maker's form

    def test_avalon_style(self):
        s, _ = self.read("avalon_style")
        self.assertEqual((s.model, s.hashrate_hs, s.fans_rpm), ("Synthetic C", 50.5e12, [3700, 3650]))
        self.assertEqual([(b.hashrate_hs, b.chip_temp_c) for b in s.boards],
                         [(16.7e12, 75), (16.8e12, 72), (16.9e12, 74)])

    def test_empty_replies_give_none_not_zero(self):
        s = build_snapshot("x", {"summary": {"SUMMARY": [{}]}})
        self.assertEqual((s.hashrate_hs, s.accepted, s.rejected_percent, s.boards, s.notes), (None, None, None, [], []))

    def test_control_characters_do_not_reach_the_terminal(self):
        s = build_snapshot("x", {"pools": {"POOLS": [{"URL": "a\x1b[2Jb", "Stratum Active": True}]}})
        self.assertEqual(s.pool, "a[2Jb")


class Network(unittest.TestCase):
    def test_only_reading_commands_can_be_sent(self):
        with mock.patch("socket.create_connection") as connect:
            for command in ("restart", "quit", "addpool", "ascset", "summary+restart", "", "SUMMARY"):
                with self.assertRaisesRegex(ValueError, "read-only"):
                    query("127.0.0.1", command)
            connect.assert_not_called()

    def test_a_full_reading_sends_nothing_else(self):
        for name in ("antminer_style", "whatsminer_style", "avalon_style"):
            with FakeMiner(name) as miner:
                miner_api.read_miner("127.0.0.1", miner.port, 3)
                for request in miner.requests:
                    self.assertEqual(len(request), 1)
                    self.assertIn(next(iter(request.values())), miner_api.READ_ONLY_COMMANDS)

    def serve(self, behaviour):
        """A one-connection server with its own behaviour. Returns the port."""
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        done = threading.Event()
        self.addCleanup(done.set)

        def run():
            try:
                connection, _ = listener.accept()
                with connection:
                    connection.recv(4096)
                    behaviour(connection, done)
            except OSError:
                pass
        threading.Thread(target=run, daemon=True).start()
        return listener.getsockname()[1]

    def test_silent_miner_times_out(self):
        port = self.serve(lambda connection, done: done.wait(5))
        started = time.monotonic()
        with self.assertRaisesRegex(MinerError, "no answer on port"):
            query("127.0.0.1", "summary", port, 0.4)
        self.assertLess(time.monotonic() - started, 3)

    def test_reply_without_null_on_an_open_connection_is_still_read(self):
        def behaviour(connection, done):
            connection.sendall(b'{"SUMMARY":[{"Elapsed":5}]}')
            done.wait(5)
        self.assertEqual(query("127.0.0.1", "summary", self.serve(behaviour), 0.4)["SUMMARY"], [{"Elapsed": 5}])

    def test_reply_cut_short(self):
        port = self.serve(lambda connection, done: connection.sendall(b'{"SUMMARY":[{"Ela'))
        with self.assertRaisesRegex(MinerError, "not complete"):
            query("127.0.0.1", "summary", port, 2)

    def test_refusal_is_reported_with_the_miners_words(self):
        with FakeMiner("whatsminer_style") as miner:
            with self.assertRaisesRegex(MinerError, "invalid cmd"):
                query("127.0.0.1", "version", miner.port, 3)

    def test_one_dead_miner_does_not_stop_the_others(self):
        with socket.create_server(("127.0.0.1", 0)) as unused:
            closed_port = unused.getsockname()[1]
        host, snapshot, error = read_many(["127.0.0.1"], closed_port, 2)[0]
        self.assertEqual((host, snapshot), ("127.0.0.1", None))
        self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
