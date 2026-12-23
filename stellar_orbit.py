"""Stellar Orbit Watch — read-only Stellar account tracker with Telegram alerts.

Watches Stellar accounts via the public Horizon REST API (testnet or
mainnet) and alerts on: large payments in/out, dev/treasury outflows of
any size, path payments, claimable-balance creation/claims, account
creation funding, and trustline changes. Every credited-asset alert shows
the asset issuer, because on Stellar code+issuer is the asset identity —
a fake "USDC" must never look like real USDC.

Read-only by design: no secret keys, no signing, no transaction
submission, ever. Python stdlib only.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

HORIZON = {
    "testnet": "https://horizon-testnet.stellar.org",
    "mainnet": "https://horizon.stellar.org",
}
EXPLORER = {
    "testnet": "https://stellar.expert/explorer/testnet/tx/",
    "mainnet": "https://stellar.expert/explorer/public/tx/",
}
# Stellar public key: 'G' + 55 base32 chars = 56 total.
ACCOUNT_RE = re.compile(r"^G[A-Z2-7]{55}$")
ROLES = ("whale", "dev", "treasury", "watch")
ANY_SIZE_ROLES = ("dev", "treasury")  # outflows alert at any size
MAX_SEEN = 5000  # dedupe memory/state cap; oldest IDs evicted first


def valid_account(addr):
    return isinstance(addr, str) and bool(ACCOUNT_RE.match(addr.strip()))


def short(addr):
    return addr[:6] + "…" + addr[-4:] if addr and len(addr) > 12 else (addr or "?")


def parse_amount(value):
    """Decimal or None. Stellar amounts have 7 decimals; float loses them."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return amount if amount.is_finite() else None


def fmt_amount(amount):
    return f"{amount:,.2f}"


def asset_parts(rec, prefix=""):
    """(code, issuer) for a Horizon asset field set; issuer '' for native."""
    if rec.get(prefix + "asset_type") == "native":
        return "XLM", ""
    return rec.get(prefix + "asset_code") or "?", rec.get(prefix + "asset_issuer") or ""


def asset_label(rec, prefix=""):
    """'XLM' or 'USDC (issuer GA5ZSE…KZVN)' — issuer always shown if credited."""
    code, issuer = asset_parts(rec, prefix)
    return f"{code} (issuer {short(issuer)})" if issuer else code


def parse_asset_string(asset):
    """Claimable-balance asset field: 'native' or 'CODE:ISSUER' -> (code, issuer)."""
    if not asset or asset == "native":
        return "XLM", ""
    code, _, issuer = str(asset).partition(":")
    return code or "?", issuer


def asset_string_label(asset):
    code, issuer = parse_asset_string(asset)
    return f"{code} (issuer {short(issuer)})" if issuer else code


class Config:
    def __init__(self, data):
        self.network = data.get("network", "testnet")
        if self.network not in HORIZON:
            raise ValueError("network must be testnet or mainnet")
        self.large_threshold = parse_amount(data.get("large_payment_threshold", 1000))
        if self.large_threshold is None or self.large_threshold <= 0:
            raise ValueError("large_payment_threshold must be > 0")
        # Per-asset overrides: {"USDC": 100, "USDC:G...ISSUER": 50, "XLM": 5000}
        self.asset_thresholds = {}
        for key, value in (data.get("asset_thresholds") or {}).items():
            amount = parse_amount(value)
            if amount is None or amount <= 0:
                raise ValueError(f"asset_thresholds[{key!r}] must be > 0")
            self.asset_thresholds[str(key)] = amount
        # Anti-spam cap per account per poll pass (0 = unlimited).
        self.max_alerts_per_account = int(data.get("max_alerts_per_account", 10))
        if self.max_alerts_per_account < 0:
            raise ValueError("max_alerts_per_account must be >= 0")
        self.state_file = data.get("state_file", ".stellar-orbit-state.json")
        self.accounts = []
        for a in data.get("accounts", []):
            addr = (a.get("address") or "").strip()
            if not valid_account(addr):
                raise ValueError(f"invalid Stellar account: {addr!r}")
            role = a.get("role", "watch")
            if role not in ROLES:
                raise ValueError(f"role must be one of {ROLES}: {role!r}")
            self.accounts.append({"address": addr, "label": a.get("label", short(addr)),
                                  "role": role})
        if not self.accounts:
            raise ValueError("config needs at least one account")

    def threshold_for(self, code, issuer=""):
        """Most specific wins: CODE:ISSUER, then CODE, then global."""
        if issuer and f"{code}:{issuer}" in self.asset_thresholds:
            return self.asset_thresholds[f"{code}:{issuer}"]
        return self.asset_thresholds.get(code, self.large_threshold)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls(json.load(f))


class StateStore:
    """Persistent dedupe state: JSON file, atomic replace, capped size."""

    def __init__(self, path, max_seen=MAX_SEEN):
        self.path = path
        self.max_seen = max_seen

    def load(self):
        """Ordered dict id->True. Corrupt/missing file = empty, never crash."""
        try:
            with open(self.path) as f:
                ids = json.load(f).get("seen", [])
            return {str(i): True for i in ids[-self.max_seen:]}
        except (OSError, ValueError, AttributeError):
            return {}

    def save(self, seen):
        ids = list(seen)[-self.max_seen:]
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"seen": ids}, f)
        os.replace(tmp, self.path)


class AlertEngine:
    """Turns Horizon payment records into alerts, with dedupe by record id.

    Pass state_path for persistent dedupe across restarts; without it,
    dedupe is in-memory only (demo/tests).
    """

    def __init__(self, config, state_path=None):
        self.cfg = config
        self.by_addr = {a["address"]: a for a in config.accounts}
        self.store = StateStore(state_path) if state_path else None
        self.seen = self.store.load() if self.store else {}

    def save_state(self):
        if self.store:
            try:
                self.store.save(self.seen)
            except OSError:
                pass  # state is best-effort; alerting must not crash on disk

    def _mark_seen(self, rid):
        self.seen[rid] = True
        while len(self.seen) > MAX_SEEN:
            self.seen.pop(next(iter(self.seen)))

    def _watched(self, *addrs):
        for addr in addrs:
            if addr in self.by_addr:
                return addr
        return None

    def _passes(self, acct, direction, amount, code, issuer=""):
        """Threshold gate. Dev/treasury OUT alerts at any size; inbound
        dust to a dev wallet does not (it is not a sell)."""
        if direction == "OUT" and acct["role"] in ANY_SIZE_ROLES:
            return True
        return amount >= self.cfg.threshold_for(code, issuer)

    @staticmethod
    def _icon(acct, direction):
        return "🚨" if acct["role"] in ANY_SIZE_ROLES and direction == "OUT" else "🐋"

    def process(self, rec):
        """Return alert dict or None. rec = one Horizon payment record."""
        rid = rec.get("id")
        if not rid or rid in self.seen:
            return None
        self._mark_seen(rid)
        self.save_state()
        rtype = rec.get("type")
        tx = rec.get("transaction_hash", "")
        link = EXPLORER[self.cfg.network] + tx if tx else ""
        handler = {
            "payment": self._payment,
            "path_payment_strict_receive": self._path_payment,
            "path_payment_strict_send": self._path_payment,
            "create_account": self._create_account,
            "change_trust": self._change_trust,
            "create_claimable_balance": self._create_claimable,
            "claim_claimable_balance": self._claim_claimable,
        }.get(rtype)
        if handler is None:
            return None  # invoke_host_function etc. — not alerted
        return handler(rec, link)

    def _payment(self, rec, link):
        frm, to = rec.get("from"), rec.get("to")
        watched = self._watched(frm, to)
        amount = parse_amount(rec.get("amount"))
        if not watched or amount is None:
            return None
        acct = self.by_addr[watched]
        direction = "OUT" if frm == watched else "IN"
        code, issuer = asset_parts(rec)
        if not self._passes(acct, direction, amount, code, issuer):
            return None
        text = (f"{self._icon(acct, direction)} {acct['label']} ({acct['role']}) {direction}: "
                f"{fmt_amount(amount)} {asset_label(rec)}\n"
                f"{short(frm)} → {short(to)}\n{link}")
        return {"kind": "payment", "amount": amount, "direction": direction,
                "account": watched, "text": text}

    def _path_payment(self, rec, link):
        """Stellar-native: sender pays one asset, recipient receives another."""
        frm, to = rec.get("from"), rec.get("to")
        watched = self._watched(frm, to)
        dest_amount = parse_amount(rec.get("amount"))
        src_amount = parse_amount(rec.get("source_amount"))
        if not watched or dest_amount is None:
            return None
        acct = self.by_addr[watched]
        direction = "OUT" if frm == watched else "IN"
        code, issuer = asset_parts(rec)
        if not self._passes(acct, direction, dest_amount, code, issuer):
            return None
        src = (f"{fmt_amount(src_amount)} {asset_label(rec, 'source_')}"
               if src_amount is not None else "?")
        text = (f"{self._icon(acct, direction)} {acct['label']} ({acct['role']}) {direction} "
                f"path payment: {src} → {fmt_amount(dest_amount)} {asset_label(rec)}\n"
                f"{short(frm)} → {short(to)}\n{link}")
        return {"kind": "path_payment", "amount": dest_amount, "direction": direction,
                "account": watched, "text": text}

    def _create_account(self, rec, link):
        acct_addr, funder = rec.get("account"), rec.get("funder")
        watched = self._watched(funder, acct_addr)
        bal = parse_amount(rec.get("starting_balance")) or Decimal(0)
        if not watched:
            return None
        acct = self.by_addr[watched]
        direction = "OUT" if funder == watched else "IN"
        if not self._passes(acct, direction, bal, "XLM"):
            return None
        text = (f"🌱 New account funded: {short(acct_addr)} with {fmt_amount(bal)} XLM\n"
                f"Watched: {acct['label']} ({acct['role']}) {direction}\n{link}")
        return {"kind": "create_account", "amount": bal, "direction": direction,
                "account": watched, "text": text}

    def _change_trust(self, rec, link):
        trustor = rec.get("trustor")
        if trustor not in self.by_addr:
            return None
        acct = self.by_addr[trustor]
        code = rec.get("asset_code") or "?"
        issuer = rec.get("asset_issuer", "")
        limit = parse_amount(rec.get("limit"))
        removed = limit is not None and limit == 0
        verb = "trustline removed" if removed else "new trustline"
        icon = "🔻" if removed else "🔗"
        label = f"{code} (issuer {short(issuer)})" if issuer else code
        text = (f"{icon} {acct['label']} ({acct['role']}) {verb}: {label}\n{link}")
        return {"kind": "change_trust_removed" if removed else "change_trust",
                "amount": Decimal(0), "account": trustor, "text": text}

    def _create_claimable(self, rec, link):
        """Stellar-native: funds locked for claimants to claim later."""
        sponsor = rec.get("sponsor") or rec.get("source_account")
        claimants = [c.get("destination") for c in rec.get("claimants") or []]
        watched = self._watched(sponsor, *claimants)
        amount = parse_amount(rec.get("amount"))
        if not watched or amount is None:
            return None
        acct = self.by_addr[watched]
        direction = "OUT" if sponsor == watched else "IN"
        code, issuer = parse_asset_string(rec.get("asset"))
        if not self._passes(acct, direction, amount, code, issuer):
            return None
        text = (f"🎁 {acct['label']} ({acct['role']}) {direction} claimable balance created: "
                f"{fmt_amount(amount)} {asset_string_label(rec.get('asset'))}\n"
                f"Sponsor {short(sponsor)} → {len(claimants)} claimant(s)\n{link}")
        return {"kind": "create_claimable_balance", "amount": amount,
                "direction": direction, "account": watched, "text": text}

    def _claim_claimable(self, rec, link):
        claimant = rec.get("claimant") or rec.get("source_account")
        if claimant not in self.by_addr:
            return None
        acct = self.by_addr[claimant]
        balance_id = rec.get("balance_id", "")
        text = (f"🎁 {acct['label']} ({acct['role']}) claimed a claimable balance\n"
                f"Balance {short(balance_id)}\n{link}")
        return {"kind": "claim_claimable_balance", "amount": Decimal(0),
                "direction": "IN", "account": claimant, "text": text}


def fetch_payments(network, account, limit=20, cursor=None, timeout=15,
                   retries=2, backoff=0.5):
    """GET /accounts/{id}/payments from Horizon, with small retry/backoff."""
    url = f"{HORIZON[network]}/accounts/{account}/payments?order=desc&limit={limit}"
    if cursor:
        url += f"&cursor={cursor}"
    last_error = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                    "User-Agent": "stellar-orbit-watch/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.load(resp)
            return data.get("_embedded", {}).get("records", [])
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last_error = e
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
    raise last_error


def send_telegram(text, token=None, chat_id=None, timeout=15):
    """Send via Bot API only if token+chat provided. Never raises:
    a Telegram outage must not crash the poller."""
    if not token or not chat_id:
        return False
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False
