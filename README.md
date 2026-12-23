# Stellar Orbit Watch 🛰️

**Read-only Stellar account tracker with Telegram alerts.** Watch whale,
dev and treasury accounts on Stellar testnet or mainnet and get alerted on
large payments, dev/treasury outflows of any size, path payments,
claimable balances, new account funding, and trustline changes — with the
asset **issuer** on every credited-asset alert and a stellar.expert link
on every alert.

Built for **Stellar Hacks: Full Orbit** (DoraHacks, Dec 2026).

## Sample output

Offline demo (`python3 demo.py`, simulated records):

```
🐋 Whale-1 (whale) OUT: 250,000.00 XLM
GWHALE…LE7W → GOTHER…ER7O
https://stellar.expert/explorer/testnet/tx/aaaa…

🚨 Project Dev (dev) OUT: 42.50 USDC (issuer GISSUE…SUER)
GDEV7X…V7XL → GOTHER…ER7O
https://stellar.expert/explorer/testnet/tx/bbbb…

🚨 Treasury (treasury) OUT path payment: 21,000.00 XLM → 2,000.00 USDC (issuer GISSUE…SUER)
GTREAS…ASUR → GOTHER…ER7O
https://stellar.expert/explorer/testnet/tx/1111…
```

Real mainnet alert, captured 23 Dec 2026 from public Horizon (full proof
pack with tx hashes in [PROOF.md](PROOF.md)):

```
🐋 Mainnet account (whale) OUT path payment: 17.00 XPi (issuer GDOFJE…FUEF) → 5,772.72 USDX (issuer GA5G7H…CKKH)
GBXGHN…JBHH → GBVJIZ…COIB
https://stellar.expert/explorer/public/tx/3968e38f071a0df29391a8e26981a69764ce747c8bf626e23eb5400a03dd2ac4
```

## Why Stellar, specifically

- **Issuer-aware alerts.** On Stellar, an asset is code+issuer; anyone can
  mint a fake "USDC". Every alert shows the issuer, so a lookalike asset
  can never pass as the real one.
- **Path payments** (pay one asset, recipient receives another) and
  **claimable balances** (funds locked for later claim) are Stellar-native
  payment types most trackers skip; both alert here, with both legs and
  both issuers shown for path payments.
- **Role-based rules:** `dev`/`treasury` outflows alert at any size (a
  42-dollar dev sell matters); inbound dust to a dev wallet does not
  alert — it is not a sell. Trustline *removals* are labelled as removed,
  not "new".

## Who it is for
- Token/project teams watching dev + treasury wallets for unexpected outflows
- Traders following whale accounts
- Anyone who wants payment alerts for their own Stellar account in Telegram

## Safety model
- **Read-only.** Public Horizon REST API only. No secret keys, no signing,
  no transaction submission — there is no code path that can move funds.
- Python **standard library only** — zero dependencies to audit or install.
- Telegram token (optional) is read from environment variables only, and a
  Telegram outage never crashes the poller.

## How to run
```bash
# Offline demo (simulated records, no network)
python3 demo.py

# Live testnet data (shipped example config, capped at 5 alerts/pass)
python3 bot.py --once --no-state

# Live polling every 30 seconds, dedupe state persisted across restarts
python3 bot.py
```
Optional Telegram delivery:
```bash
TELEGRAM_BOT_TOKEN=<your bot token> TELEGRAM_CHAT_ID=<chat id> python3 bot.py
```

### Mainnet (read-only proof in one minute)
Copy `config.example.json` to `config.json`, set `"network": "mainnet"`,
replace the address with any public Stellar account, then:
```bash
python3 bot.py --once --config config.json --no-state
```
No key is needed or accepted. Captured real mainnet alerts + tx hashes:
[PROOF.md](PROOF.md).

### Config
`network` (`testnet`|`mainnet`), `large_payment_threshold`,
`asset_thresholds` (per-asset overrides, e.g. `{"USDC": 100}` or
issuer-specific `{"USDC:G…ISSUER": 50}` — most specific wins),
`max_alerts_per_account` (anti-spam cap per poll pass, 0 = unlimited),
`state_file` (persistent dedupe), and `accounts` with `address` /
`label` / `role` (`whale`/`watch` alert above threshold; `dev`/`treasury`
outflows alert at any size). Amounts are `Decimal` end-to-end (Stellar's
7-decimal precision is never rounded by float).

## Tests
```bash
python3 -m unittest discover -s tests   # 41 tests
```
Covers account/config validation, threshold boundaries, per-asset and
per-issuer thresholds, issuer display (fake vs real asset), dev
any-size-out vs inbound-dust, trustline removal, path payments,
claimable balances, Decimal precision, persistent dedupe across
restarts, alert caps, and per-account/per-record/Telegram failure
isolation.

## Honest limitations
- `demo.py` records are **simulated**; `bot.py` data is **real** Horizon
  data (testnet example + captured mainnet proof in PROOF.md).
- Polling (30s, latest 20 records/account/pass), not streaming — a burst
  larger than the page between polls can be missed. Horizon SSE is next.
- Dedupe state persists to a JSON file (capped at 5,000 IDs); deleting it
  re-alerts the latest page once. `--no-state` does this on purpose.
- Soroban `invoke_host_function` ops are not alerted yet; claim alerts
  carry the balance ID but no amount (Horizon claim ops omit it).
- USD valuation is not included; amounts are shown in the asset itself,
  with per-asset thresholds as the mitigation.
- Telegram delivery is implemented and failure-isolated, but has no
  captured live-delivery screenshot yet.

## Roadmap
Horizon streaming, Soroban op alerts, price-oracle USD values
(Reflector/Pyth), multi-account dashboard, Telegram Mini App UI.

## License
MIT — see [LICENSE](LICENSE).
