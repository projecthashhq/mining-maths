# Security

## Using the port 4028 reader safely

- Port 4028 has no encryption and usually no password. Keep it on your local network: no port forwarding, no public IP
  address on a miner. If you need to read miners from elsewhere, use a VPN into that network and run the tool there.
- The reader can send only `summary`, `stats`, `pools`, `devs` and `version`. It refuses any other command, and any
  address outside 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16 and 127.0.0.0/8.
- JSON, CSV and `--raw` output contains your pool address and worker name. With many pools the worker name includes
  your payout address. Check the output before you post it.
- Anything on your network can answer on port 4028. Treat what a miner reports as information, not as proof.

## Reporting a problem

Write to info@projecthash.net with "mining-maths security" in the subject instead of opening a public issue. A problem
worth reporting is, for example, a way to make the reader send another command, reach a public address, or run text that
came from a miner.
