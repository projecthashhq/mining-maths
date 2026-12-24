"""Read-only client for the CGMiner-style API that ASIC miners offer on TCP port 4028.

It sends five commands that only report: summary, stats, pools, devs and version. Any other command is refused
before a connection is opened, and so is any address outside your own network.

Field names come from cgminer's API-README and api.c, Bitmain's published cgminer driver, Canaan's Avalon A10 API
manual, and the Whatsminer 2.0.5 and Foundry firmware API descriptions. Firmware differs: a value the miner does
not report is None, never zero.
"""
from __future__ import annotations

import ipaddress
import json
import math
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

READ_ONLY_COMMANDS = ("summary", "stats", "pools", "devs", "version")
DEFAULT_PORT = 4028
MAX_REPLY_BYTES = 4_000_000
MAX_HOSTS = 1024
LOCAL_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",  # private networks, RFC 1918
    "169.254.0.0/16",  # link-local, RFC 3927
    "127.0.0.0/8",  # this computer
))


class MinerError(RuntimeError):
    """The miner did not answer, or its answer could not be read."""


# --- addresses ---------------------------------------------------------------------------------------------------

def require_local(address: str) -> str:
    """Return the IPv4 address if it is on a local network, otherwise raise ValueError."""
    ip = ipaddress.IPv4Address(address)
    if not any(ip in network for network in LOCAL_NETWORKS):
        raise ValueError(
            f"{ip} is not a local network address. Port 4028 is unencrypted and usually has no password, so it "
            "should never be reachable from the internet and this tool does not connect to it there. To read miners "
            "at another site, run it on that site's network.")
    return str(ip)


def expand_targets(targets: Iterable[str]) -> list[str]:
    """Turn what the user typed into a list of hosts, in order and without repeats.

    Accepted: 192.168.1.50, 192.168.1.50-60, 192.168.1.50-192.168.1.60, 192.168.1.0/28 and host names.
    Every address is checked before any connection is made.
    """
    hosts: dict[str, None] = {}
    for target in targets:
        for host in _expand(target.strip()):
            hosts[host] = None
            if len(hosts) > MAX_HOSTS:
                raise ValueError(f"more than {MAX_HOSTS} addresses: give a smaller range")
    return list(hosts)


def _expand(target: str) -> Iterable[str]:
    dotted = r"\d+\.\d+\.\d+\.\d+"
    if re.fullmatch(dotted, target):
        return [require_local(target)]
    if re.fullmatch(dotted + r"/\d+", target):
        network = ipaddress.IPv4Network(target, strict=False)
        require_local(str(network.network_address))
        require_local(str(network.broadcast_address))
        if network.num_addresses > MAX_HOSTS:
            raise ValueError(f"{target} holds {network.num_addresses:,} addresses, the limit is {MAX_HOSTS}")
        return [str(ip) for ip in (network if network.prefixlen >= 31 else network.hosts())]
    span = re.fullmatch(rf"({dotted})-({dotted}|\d+)", target)
    if span:
        first = ipaddress.IPv4Address(span.group(1))
        end = span.group(2)
        last = ipaddress.IPv4Address(end if "." in end else f"{span.group(1).rsplit('.', 1)[0]}.{end}")
        if last < first:
            raise ValueError(f"the range {target} ends before it starts")
        if int(last) - int(first) >= MAX_HOSTS:
            raise ValueError(f"the range {target} is larger than the limit of {MAX_HOSTS} addresses")
        return [require_local(str(ipaddress.IPv4Address(n))) for n in range(int(first), int(last) + 1)]
    if re.fullmatch(r"[A-Za-z0-9_]([A-Za-z0-9_.-]*[A-Za-z0-9])?", target) and not re.fullmatch(r"[\d.]+", target):
        return [target]  # a host name: resolved and checked in query()
    raise ValueError(f"cannot read address {target!r}: use 192.168.1.50, 192.168.1.50-60 or 192.168.1.0/28")


def _resolve(host: str) -> str:
    """IPv4 address to connect to. The checked address itself is used, so a name cannot change in between."""
    try:
        return require_local(host)
    except ipaddress.AddressValueError:
        pass
    try:
        found = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise MinerError(f"cannot find an IPv4 address for {host}") from error
    return require_local(str(found[0][4][0]))


# --- one request -------------------------------------------------------------------------------------------------

def query(host: str, command: str, port: int = DEFAULT_PORT, timeout: float = 5) -> dict[str, Any]:
    """Send one read-only command and return the reply as a dict."""
    if command not in READ_ONLY_COMMANDS:
        raise ValueError(f"{command!r} is not one of the read-only commands: {', '.join(READ_ONLY_COMMANDS)}")
    address = _resolve(host)
    reply = parse_reply(_exchange(address, port, {"command": command}, timeout))
    if _is_error(reply):  # Whatsminer's manual names the key "cmd"
        reply = parse_reply(_exchange(address, port, {"cmd": command}, timeout))
    if _is_error(reply):
        message = rows(reply, "STATUS")[0].get("Msg") if rows(reply, "STATUS") else reply.get("Msg")
        raise MinerError(f"the miner refused '{command}': {message or 'no reason given'}")
    return reply


def _exchange(address: str, port: int, request: dict[str, str], timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    data = bytearray()
    try:
        with socket.create_connection((address, port), timeout=timeout) as connection:
            connection.sendall(json.dumps(request).encode("ascii"))
            while not data.endswith(b"\x00"):  # the end is a null byte, a closed connection, or both
                left = deadline - time.monotonic()
                if left <= 0:
                    raise socket.timeout
                connection.settimeout(left)
                chunk = connection.recv(65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > MAX_REPLY_BYTES:
                    raise MinerError(f"the reply is longer than {MAX_REPLY_BYTES:,} bytes")
    except socket.timeout as error:
        if data:  # some firmware neither closes nor ends with a null; parse_reply decides if it is complete
            return bytes(data)
        raise MinerError(f"no answer on port {port} within {timeout:g} s") from error
    except OSError as error:
        raise MinerError(f"cannot connect to port {port}: {error.strerror or error}") from error
    return bytes(data)


def parse_reply(raw: bytes) -> dict[str, Any]:
    """Decode a reply: drops the trailing null, adds the comma some firmware forgets between two objects."""
    text = raw.decode("utf-8", "replace").strip("\x00 \r\n\t")
    if not text:
        raise MinerError("the miner closed the connection without an answer")
    try:
        reply = json.loads(_add_missing_commas(text), strict=False)
    except ValueError as error:
        raise MinerError(f"the reply is not complete JSON ({len(raw)} bytes): {error}") from error
    if not isinstance(reply, dict):
        raise MinerError("the reply is JSON but not an object")
    return reply


def _add_missing_commas(text: str) -> str:
    """'}{' becomes '},{' unless it is inside a string, such as a pool password or worker name."""
    # Alternation order matters: whole strings are matched first and returned unchanged.
    return re.sub(r'"(?:[^"\\]|\\.)*"|\}\s*(?=\{)', lambda m: m.group() if m.group()[0] == '"' else "},", text,
                  flags=re.DOTALL)


def _is_error(reply: dict[str, Any]) -> bool:
    status = reply.get("STATUS")
    if isinstance(status, list) and status and isinstance(status[0], dict):
        status = status[0].get("STATUS")
    return status in ("E", "F")


# --- reading values ----------------------------------------------------------------------------------------------

def rows(reply: dict[str, Any], section: str) -> list[dict[str, Any]]:
    """A section as a list of dicts, whether the firmware sends a list, one object or an object of objects."""
    content = reply.get(section)
    if isinstance(content, dict):
        inner = [value for value in content.values() if isinstance(value, dict)]
        content = inner or [content]
    return [row for row in content if isinstance(row, dict)] if isinstance(content, list) else []


def number(value: Any) -> Optional[float]:
    """A number from 90, '90.12', '1,234' or ' 29 '; None for anything else, including booleans and NaN."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value.replace(",", "") if isinstance(value, str) else value)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


_RATE_UNITS = {"HS": 1.0, "KHS": 1e3, "MHS": 1e6, "GHS": 1e9, "THS": 1e12, "PHS": 1e15}


def hashrate(row: dict[str, Any], *windows: str) -> Optional[float]:
    """Hashrate in H/s from fields such as 'GHS 5s' or 'MHS av'. The first window that is present wins."""
    for window in windows:
        for unit, factor in _RATE_UNITS.items():
            value = number(row.get(f"{unit} {window}"))
            if value is not None:
                return value * factor
    return None


@dataclass
class Board:
    number: int
    hashrate_hs: Optional[float] = None
    chips: Optional[int] = None
    chip_temp_c: Optional[float] = None  # hottest chip reading
    board_temp_c: Optional[float] = None  # hottest circuit-board reading


@dataclass
class Snapshot:
    """What one miner reported in one reading. None means the firmware did not say."""

    host: str
    read_at: str
    model: Optional[str] = None
    uptime_s: Optional[int] = None
    hashrate_hs: Optional[float] = None  # short window, 5 seconds to 1 minute
    hashrate_avg_hs: Optional[float] = None  # since the mining software started
    power_w: Optional[float] = None
    accepted: Optional[int] = None
    rejected: Optional[int] = None
    rejected_percent: Optional[float] = None
    hardware_errors: Optional[int] = None
    fans_rpm: list[int] = field(default_factory=list)
    boards: list[Board] = field(default_factory=list)
    pool: Optional[str] = None
    worker: Optional[str] = None
    notes: list[str] = field(default_factory=list)


def read_miner(host: str, port: int = DEFAULT_PORT, timeout: float = 5) -> Snapshot:
    """Ask one miner for all five reports. summary must work; the others are filled in when available."""
    replies = {"summary": query(host, "summary", port, timeout)}
    missing = []
    for command in ("pools", "stats", "devs", "version"):
        try:
            replies[command] = query(host, command, port, timeout)
        except MinerError:
            missing.append(command)
    snapshot = build_snapshot(host, replies)
    if missing:
        snapshot.notes.append("no answer to: " + ", ".join(missing))
    return snapshot


def read_many(hosts: list[str], port: int = DEFAULT_PORT, timeout: float = 5,
              workers: int = 32) -> list[tuple[str, Optional[Snapshot], Optional[str]]]:
    """Read several miners at the same time. Returns (host, snapshot or None, error or None) in the given order."""
    def attempt(host: str) -> tuple[str, Optional[Snapshot], Optional[str]]:
        try:
            return host, read_miner(host, port, timeout), None
        except (MinerError, ValueError) as error:
            return host, None, str(error)

    if not hosts:
        return []
    with ThreadPoolExecutor(max_workers=min(workers, len(hosts))) as pool:
        return list(pool.map(attempt, hosts))


def build_snapshot(host: str, replies: dict[str, dict[str, Any]]) -> Snapshot:
    """Combine raw replies into one Snapshot. Separate from the network code so it can be tested."""
    summary = (rows(replies.get("summary", {}), "SUMMARY") or [{}])[0]
    stats = _merge(rows(replies.get("stats", {}), "STATS"))
    devices = rows(replies.get("devs", {}), "DEVS")
    pools = rows(replies.get("pools", {}), "POOLS")
    version = _merge(rows(replies.get("version", {}), "VERSION"))
    avalon = _avalon(stats)

    now = hashrate(summary, "5s", "30s", "1m")
    now = now if now is not None else hashrate(stats, "5s")
    average = hashrate(summary, "av")
    result = Snapshot(
        host=host,
        read_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        model=_text(stats.get("Type") or version.get("Type") or version.get("PROD") or version.get("MODEL")),
        uptime_s=_whole(summary.get("Elapsed", stats.get("Elapsed"))),
        hashrate_hs=now,
        hashrate_avg_hs=average if average is not None else hashrate(stats, "av"),
        power_w=number(summary.get("Power")),
        accepted=_whole(summary.get("Accepted")),
        rejected=_whole(summary.get("Rejected")),
        hardware_errors=_whole(summary.get("Hardware Errors")),
        fans_rpm=_fans(summary, stats, avalon),
    )
    # Share difficulty can change while mining, so difficulty-weighted counts are preferred over share counts.
    good, bad = number(summary.get("Difficulty Accepted")), number(summary.get("Difficulty Rejected"))
    if good is None or bad is None or good + bad == 0:
        good, bad = result.accepted, result.rejected
    if good is not None and bad is not None and good + bad > 0:
        result.rejected_percent = 100 * bad / (good + bad)

    result.boards = (_boards_from_avalon(avalon) or _boards_from_stats(stats, now or result.hashrate_avg_hs)
                     or _boards_from_devs(devices))
    active = next((p for p in pools if str(p.get("Stratum Active")).lower() == "true"), None)
    if active:
        result.pool, result.worker = _text(active.get("URL")), _text(active.get("User"))
    elif any("Stratum Active" in p for p in pools):
        result.notes.append("no pool connection is active")
    for board in result.boards:
        if board.hashrate_hs == 0:
            result.notes.append(f"board {board.number} reports no hashrate")
    if any(result.fans_rpm) and 0 in result.fans_rpm:
        result.notes.append("a fan reports 0 rpm")
    return result


def _merge(parts: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for part in parts:
        merged.update(part)
    return merged


def _text(value: Any) -> Optional[str]:
    """Text from the miner without control characters, which could otherwise steer the terminal."""
    if value in (None, ""):
        return None
    return "".join(ch for ch in str(value) if ch.isprintable())[:200]


def _whole(value: Any) -> Optional[int]:
    result = number(value)
    return None if result is None else int(result)


def _hottest(*values: Any) -> Optional[float]:
    """Highest reading in values such as 66 or '53-53-61-61'. Zero means 'no sensor' in Antminer firmware."""
    found = []
    for value in values:
        parts = re.findall(r"\d+(?:\.\d+)?", value) if isinstance(value, str) else [value]
        found += [n for n in map(number, parts) if n]
    return max(found) if found else None


def _fans(summary: dict[str, Any], stats: dict[str, Any], avalon: dict[str, list[float]]) -> list[int]:
    if avalon:
        return [int(avalon[key][0]) for key in sorted(avalon) if re.fullmatch(r"Fan\d+", key) and avalon[key]]
    in_and_out = (_whole(summary.get(key)) for key in ("Fan Speed In", "Fan Speed Out"))
    speeds = [speed for speed in in_and_out if speed is not None]
    if speeds:
        return speeds
    # Antminer firmware lists empty fan slots as 0 as well; fan_num says how many fans there really are.
    slots = [speed for speed in (_whole(stats.get(f"fan{i}")) for i in range(1, 17)) if speed is not None]
    spinning = [speed for speed in slots if speed > 0]
    expected = _whole(stats.get("fan_num")) or 0
    return spinning + [0] * max(0, min(expected, len(slots)) - len(spinning))


def _boards_from_stats(stats: dict[str, Any], total: Optional[float]) -> list[Board]:
    """Antminer-style fields: chain_acn1, chain_rate1, temp_chip1, temp2_1, temp_pcb1, temp1."""
    boards, rates = [], []
    for i in range(1, 17):
        chips = _whole(stats.get(f"chain_acn{i}"))
        rate = number(stats.get(f"chain_rate{i}"))
        if not chips and not rate:
            continue  # an empty slot
        boards.append(Board(i, None, chips, _hottest(stats.get(f"temp_chip{i}"), stats.get(f"temp2_{i}")),
                            _hottest(stats.get(f"temp_pcb{i}"), stats.get(f"temp{i}"))))
        rates.append(rate)
    factor = _board_rate_unit([rate for rate in rates if rate is not None], total)
    if factor:
        for board, rate in zip(boards, rates):
            board.hashrate_hs = None if rate is None else rate * factor
    return boards


def _board_rate_unit(rates: list[float], total: Optional[float]) -> Optional[float]:
    """chain_rate has no reliable unit: MH, GH and TH all occur. Use the one whose sum matches the whole machine.

    The candidates are a factor of 1,000 apart, so a sum within a factor of 3 of the total settles it.
    """
    if not total or not sum(rates):
        return None
    for factor in (1e9, 1e12, 1e6):
        if 1 / 3 < sum(rates) * factor / total < 3:
            return factor
    return None


def _boards_from_devs(devices: list[dict[str, Any]]) -> list[Board]:
    """Whatsminer and plain cgminer: one entry per board. A single entry is the whole machine, not a board."""
    if len(devices) < 2:
        return []
    return [Board(number=i, hashrate_hs=hashrate(device, "5s", "1m", "av"), chips=_whole(device.get("Effective Chips")),
                  chip_temp_c=_hottest(device.get("Chip Temp Max")), board_temp_c=_hottest(device.get("Temperature")))
            for i, device in enumerate(devices, start=1)]


def _avalon(stats: dict[str, Any]) -> dict[str, list[float]]:
    """Avalon packs its details into one string, 'MM ID0': 'Temp[25] Fan1[3671] MGHS[16645.36 16761.64] ...'."""
    text = next((v for k, v in stats.items() if k.startswith("MM ID") and isinstance(v, str)), "")
    return {key: [n for n in map(number, re.findall(r"-?\d+(?:\.\d+)?", content)) if n is not None]
            for key, content in re.findall(r"(\w+)\[([^\]]*)\]", text)}


def _boards_from_avalon(avalon: dict[str, list[float]]) -> list[Board]:
    hottest = avalon.get("MTmax", [])
    return [Board(i, rate * 1e9, None, hottest[i - 1] if len(hottest) >= i else None)
            for i, rate in enumerate(avalon.get("MGHS", []), start=1)]
