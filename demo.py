"""Offline demo — simulated Horizon records, no network, no keys.
Run: python3 demo.py
For live data run: python3 bot.py --once --no-state
"""
from stellar_orbit import AlertEngine, Config


def _mk(seed):  # 56-char format-valid example account (not a real funded account)
    return ("G" + seed * 20)[:56]


WHALE, DEV, TREASURY, OTHER, ISSUER = (
    _mk("WHALE7"), _mk("DEV7XLM"), _mk("TREASURY"), _mk("OTHER7"), _mk("ISSUER7"))

cfg = Config({
    "network": "testnet",
    "large_payment_threshold": 1000,
    "asset_thresholds": {"USDC": 100},
    "accounts": [
        {"address": WHALE, "label": "Whale-1", "role": "whale"},
        {"address": DEV, "label": "Project Dev", "role": "dev"},
        {"address": TREASURY, "label": "Treasury", "role": "treasury"},
    ],
})
engine = AlertEngine(cfg)

records = [
    {"id": "1", "type": "payment", "from": WHALE, "to": OTHER, "amount": "250000.0000000",
     "asset_type": "native", "transaction_hash": "a" * 64},
    # Dev outflow of 42.50 — below every threshold, still alerts (any-size OUT),
    # and the USDC issuer is shown so a fake USDC could not pass as real.
    {"id": "2", "type": "payment", "from": DEV, "to": OTHER, "amount": "42.5000000",
     "asset_type": "credit_alphanum4", "asset_code": "USDC", "asset_issuer": ISSUER,
     "transaction_hash": "b" * 64},
    # Inbound dust to the dev wallet — NOT a sell, must be ignored.
    {"id": "3", "type": "payment", "from": OTHER, "to": DEV, "amount": "0.5000000",
     "asset_type": "native", "transaction_hash": "c" * 64},
    {"id": "4", "type": "change_trust", "trustor": TREASURY, "asset_code": "EURC",
     "asset_issuer": ISSUER, "limit": "1000000.0000000", "transaction_hash": "d" * 64},
    # Trustline removal (limit 0) — labelled as removed, not "new".
    {"id": "5", "type": "change_trust", "trustor": TREASURY, "asset_code": "OLD",
     "asset_issuer": ISSUER, "limit": "0.0000000", "transaction_hash": "e" * 64},
    {"id": "6", "type": "create_account", "account": OTHER, "funder": TREASURY,
     "starting_balance": "5000.0000000", "transaction_hash": "f" * 64},
    # Path payment: treasury pays XLM, recipient receives USDC (Stellar-native).
    {"id": "7", "type": "path_payment_strict_receive", "from": TREASURY, "to": OTHER,
     "amount": "2000.0000000", "asset_type": "credit_alphanum4", "asset_code": "USDC",
     "asset_issuer": ISSUER, "source_amount": "21000.0000000",
     "source_asset_type": "native", "transaction_hash": "1" * 64},
    # Claimable balance: dev locks USDC for a claimant (Stellar-native).
    {"id": "8", "type": "create_claimable_balance", "sponsor": DEV,
     "asset": f"USDC:{ISSUER}", "amount": "500.0000000",
     "claimants": [{"destination": OTHER}], "transaction_hash": "2" * 64},
    # duplicate of id 1 — must be suppressed
    {"id": "1", "type": "payment", "from": WHALE, "to": OTHER, "amount": "250000.0000000",
     "asset_type": "native", "transaction_hash": "a" * 64},
    # small whale move below threshold — must be ignored
    {"id": "9", "type": "payment", "from": OTHER, "to": WHALE, "amount": "12.0000000",
     "asset_type": "native", "transaction_hash": "3" * 64},
]

print("=== Stellar Orbit Watch — offline demo (simulated records) ===\n")
fired = 0
for rec in records:
    alert = engine.process(rec)
    if alert:
        fired += 1
        print(alert["text"], "\n")
    else:
        print(f"(suppressed/ignored: record {rec['id']} {rec['type']})\n")

print(f"DEMO COMPLETE — {fired} alerts fired, duplicate + inbound dust + "
      f"small move suppressed.")
print("Live mode: python3 bot.py --once --no-state   (real Horizon data, read-only)")
