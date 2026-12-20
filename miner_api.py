import json
import socket

def miner_command(host, command, port=4028, timeout=5):
    """Send one read-only command to a CGMiner-style API and return a dict."""
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall(json.dumps({"command": command}).encode())
        chunks = []
        while True:
            data = s.recv(4096)
            if not data:
                break
            chunks.append(data)
    raw = b"".join(chunks).rstrip(b"\x00").decode("utf-8", "replace")
    raw = raw.replace("}{", "},{")   # some bmminer builds forget a comma in "stats"
    return json.loads(raw)

def snapshot(host):
    summary = miner_command(host, "summary")["SUMMARY"][0]
    pools = miner_command(host, "pools")["POOLS"]
    ghs = float(summary.get("GHS av") or float(summary.get("MHS av", 0)) / 1000)
    active = next((p for p in pools if p.get("Stratum Active")), pools[0] if pools else {})
    return {
        "host": host,
        "uptime_h": round(summary.get("Elapsed", 0) / 3600, 1),
        "hashrate_ths_avg": round(ghs / 1000, 2),
        "accepted": summary.get("Accepted"),
        "rejected": summary.get("Rejected"),
        "hw_errors": summary.get("Hardware Errors"),
        "pool": active.get("URL"),
        "worker": active.get("User"),
    }

if __name__ == "__main__":
    import sys
    for host in sys.argv[1:]:
        try:
            print(json.dumps(snapshot(host)))
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(json.dumps({"host": host, "error": str(e)}))
