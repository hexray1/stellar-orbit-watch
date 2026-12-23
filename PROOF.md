# On-Stellar proof (captured, read-only)

Captured 23 Dec 2026 ~04:26 UTC from the public mainnet Horizon API
(`horizon.stellar.org/payments`) — read-only GET requests only, no keys,
no signing, nothing submitted. The alert text below was produced by this
repo's `AlertEngine` (network `mainnet`, threshold 1,000) from the real
records. Verify any line by opening its stellar.expert link.

## Real mainnet alerts

```
🐋 Mainnet account (whale) OUT path payment: 17.00 XPi (issuer GDOFJE…FUEF) → 5,772.72 USDX (issuer GA5G7H…CKKH)
GBXGHN…JBHH → GBVJIZ…COIB
https://stellar.expert/explorer/public/tx/3968e38f071a0df29391a8e26981a69764ce747c8bf626e23eb5400a03dd2ac4

🐋 Mainnet account (whale) OUT path payment: 2.11 USDZ (issuer GAKTLP…6XPR) → 4,465.23 BTCZ (issuer GAT63G…BTCZ)
GDR5SC…SRHS → GBOXUS…W5OU
https://stellar.expert/explorer/public/tx/2e5aa2ad72795b34eb6197a1ea72dc461b61e538c0f996f186472ef742860a6f

🐋 Mainnet account (whale) OUT path payment: 1.94 USDZ (issuer GAKTLP…6XPR) → 4,110.34 BTCZ (issuer GAT63G…BTCZ)
GDR5SC…SRHS → GBOXUS…W5OU
https://stellar.expert/explorer/public/tx/5142407aeb3a33702491869ecfaf8fa88dab7bc21812411551b9c28dbfdb3266
```

Record details (first alert): operation `284076515711377409`,
`path_payment_strict_send`, created `2026-12-23T04:26:37Z`, from
`GBXGHNTU7AJ2LLLD43LTDEEV3ROKW563SOPJLDYHTO34BJRXWZIJJBHH`, source
17.0000000 XPi (issuer
`GDOFJEZ3FUWAC2EVHPRMJPSWPOD3KJF7FTXFZIERFFPB2VMTRQLZFUEF`), destination
5772.7239876 USDX (issuer
`GA5G7HKQBJ4PDKIVE53FOZPY3C7YZI5R4QTDQN3UKILQYME7KUL2CKKH`).

Note what the issuer display does here: USDX/USDZ/BTCZ are third-party
assets, not dollars or Bitcoin — the alert says exactly which issuer
minted them instead of letting the code imply value.

## Reproduce it yourself (mainnet, read-only)

1. Copy `config.example.json` to `config.json`.
2. Set `"network": "mainnet"` and replace the account address with any
   public Stellar account you want to watch (your own, a treasury, an
   issuer). No key is needed or accepted — the address is public data.
3. Run `python3 bot.py --once --config config.json --no-state`.
4. Alerts print with `stellar.expert/explorer/public/tx/<hash>` links;
   open one and compare amount/asset/issuer with the alert.

Testnet equivalent (shipped example config, Friendbot funder, capped at
5 alerts per pass): `python3 bot.py --once --no-state`.
