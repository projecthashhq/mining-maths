import json
import urllib.request
from datetime import datetime, timezone

API = "https://mempool.space/api/v1"

def get(path):
    with urllib.request.urlopen(API + path, timeout=10) as r:
        return json.load(r)

def network():
    difficulty = get("/mining/hashrate/3d")["currentDifficulty"]
    price_usd = get("/prices")["USD"]
    stats = get("/mining/reward-stats/144")           # last 144 blocks, about one day
    blocks = int(stats["endBlock"]) - int(stats["startBlock"]) + 1
    reward_btc = int(stats["totalReward"]) / blocks / 1e8  # subsidy + fees per block
    return difficulty, price_usd, reward_btc

def estimate(th_s, watts, usd_per_kwh, pool_fee=0.02, uptime=0.95):
    difficulty, price, reward = network()
    hashes_per_day = th_s * 1e12 * 86400 * uptime
    btc_day = hashes_per_day * reward / (difficulty * 2**32) * (1 - pool_fee)
    revenue = btc_day * price
    hashprice = 1e15 * 86400 * reward / (difficulty * 2**32) * price  # USD per PH/s per day, gross
    power_cost = watts / 1000 * 24 * uptime * usd_per_kwh
    return {
        "time_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "difficulty": round(difficulty),
        "btc_price_usd": price,
        "reward_per_block_btc": round(reward, 4),
        "hashprice_usd_per_ph_day": round(hashprice, 2),
        "btc_per_day": round(btc_day, 8),
        "revenue_usd_day": round(revenue, 2),
        "power_usd_day": round(power_cost, 2),
        "margin_usd_day": round(revenue - power_cost, 2),
        "break_even_usd_per_kwh": round(revenue / (watts / 1000 * 24 * uptime), 4),
    }

if __name__ == "__main__":
    # Example inputs: 200 TH/s at 3,000 W (15 J/TH), power at $0.045 per kWh
    print(json.dumps(estimate(200, 3000, 0.045), indent=2))
