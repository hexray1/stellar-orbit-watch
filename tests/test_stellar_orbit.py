import os
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bot
import stellar_orbit
from stellar_orbit import AlertEngine, Config, StateStore, valid_account, send_telegram

WHALE = ("G" + "WHALE7" * 20)[:56]
DEV = ("G" + "DEV7XLM" * 20)[:56]
OTHER = ("G" + "OTHER7" * 20)[:56]
ISSUER = ("G" + "ISSUER7" * 20)[:56]
FAKE_ISSUER = ("G" + "FAKE7X" * 20)[:56]


def engine():
    return AlertEngine(Config({
        "network": "testnet", "large_payment_threshold": 1000,
        "accounts": [{"address": WHALE, "label": "Whale", "role": "whale"},
                     {"address": DEV, "label": "Dev", "role": "dev"}]}))


def pay(rid, frm, to, amount, asset_type="native", code=None, issuer=None):
    return {"id": rid, "type": "payment", "from": frm, "to": to,
            "amount": str(amount), "asset_type": asset_type, "asset_code": code,
            "asset_issuer": issuer, "transaction_hash": "f" * 64}


class TestValidation(unittest.TestCase):
    def test_valid_account(self):
        self.assertTrue(valid_account(WHALE))
        self.assertTrue(valid_account("GAIH3ULLFQ4DGSECF2AR555KZ4KNDGEKN4AFI4SU2M7B43MGK3QJZNSR"))

    def test_invalid_accounts(self):
        for bad in ["", "G123", "S" + "A" * 55, WHALE.lower(), WHALE + "A", None, 42]:
            self.assertFalse(valid_account(bad))

    def test_config_rejects_bad_network(self):
        with self.assertRaises(ValueError):
            Config({"network": "devnet", "accounts": [{"address": WHALE}]})

    def test_config_rejects_bad_account_and_empty(self):
        with self.assertRaises(ValueError):
            Config({"accounts": [{"address": "nope"}]})
        with self.assertRaises(ValueError):
            Config({"accounts": []})

    def test_config_rejects_bad_threshold(self):
        with self.assertRaises(ValueError):
            Config({"large_payment_threshold": 0, "accounts": [{"address": WHALE}]})


class TestPayments(unittest.TestCase):
    def test_large_whale_out_alerts(self):
        a = engine().process(pay("1", WHALE, OTHER, 250000))
        self.assertEqual(a["direction"], "OUT")
        self.assertIn("250,000.00 XLM", a["text"])

    def test_large_in_alerts(self):
        a = engine().process(pay("1", OTHER, WHALE, 5000))
        self.assertEqual(a["direction"], "IN")

    def test_small_whale_move_ignored(self):
        self.assertIsNone(engine().process(pay("1", WHALE, OTHER, 999.99)))

    def test_exact_threshold_alerts(self):
        self.assertIsNotNone(engine().process(pay("1", WHALE, OTHER, 1000)))

    def test_dev_small_sell_alerts_any_size(self):
        a = engine().process(pay("1", DEV, OTHER, 1, "credit_alphanum4", "USDC"))
        self.assertIn("USDC", a["text"])
        self.assertIn("🚨", a["text"])

    def test_unwatched_payment_ignored(self):
        self.assertIsNone(engine().process(pay("1", OTHER, OTHER, 999999)))

    def test_duplicate_suppressed(self):
        e = engine()
        self.assertIsNotNone(e.process(pay("1", WHALE, OTHER, 5000)))
        self.assertIsNone(e.process(pay("1", WHALE, OTHER, 5000)))

    def test_bad_amount_ignored(self):
        self.assertIsNone(engine().process(pay("1", WHALE, OTHER, "abc")))


class TestOtherOps(unittest.TestCase):
    def test_create_account_by_watched_funder(self):
        rec = {"id": "1", "type": "create_account", "account": OTHER, "funder": DEV,
               "starting_balance": "10000.0000000", "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["kind"], "create_account")
        self.assertIn("10,000.00 XLM", a["text"])

    def test_create_account_unwatched_ignored(self):
        rec = {"id": "1", "type": "create_account", "account": OTHER, "funder": OTHER,
               "starting_balance": "10", "transaction_hash": "f" * 64}
        self.assertIsNone(engine().process(rec))

    def test_change_trust_alerts(self):
        rec = {"id": "1", "type": "change_trust", "trustor": DEV, "asset_code": "EURC",
               "asset_issuer": OTHER, "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["kind"], "change_trust")
        self.assertIn("EURC", a["text"])

    def test_change_trust_unwatched_ignored(self):
        rec = {"id": "1", "type": "change_trust", "trustor": OTHER, "asset_code": "EURC",
               "asset_issuer": OTHER, "transaction_hash": "f" * 64}
        self.assertIsNone(engine().process(rec))

    def test_invoke_host_function_ignored(self):
        rec = {"id": "1", "type": "invoke_host_function", "transaction_hash": "f" * 64}
        self.assertIsNone(engine().process(rec))

    def test_missing_id_ignored(self):
        self.assertIsNone(engine().process({"type": "payment", "from": WHALE,
                                            "to": OTHER, "amount": "5000"}))

    def test_telegram_no_token_no_send(self):
        self.assertFalse(send_telegram("hi"))
        self.assertFalse(send_telegram("hi", token="x", chat_id=None))


class TestCorrectnessFixes(unittest.TestCase):
    def test_issuer_shown_so_fake_usdc_differs(self):
        real = engine().process(pay("1", DEV, OTHER, 10, "credit_alphanum4", "USDC", ISSUER))
        fake = engine().process(pay("1", DEV, OTHER, 10, "credit_alphanum4", "USDC", FAKE_ISSUER))
        self.assertIn("issuer " + ISSUER[:6], real["text"])
        self.assertIn("issuer " + FAKE_ISSUER[:6], fake["text"])
        self.assertNotEqual(real["text"], fake["text"])

    def test_dev_inbound_dust_ignored(self):
        self.assertIsNone(engine().process(pay("1", OTHER, DEV, "0.5000000")))

    def test_dev_inbound_large_alerts_without_siren(self):
        a = engine().process(pay("1", OTHER, DEV, 5000))
        self.assertEqual(a["direction"], "IN")
        self.assertNotIn("🚨", a["text"])

    def test_trustline_removal_labelled_removed(self):
        rec = {"id": "1", "type": "change_trust", "trustor": DEV, "asset_code": "EURC",
               "asset_issuer": ISSUER, "limit": "0.0000000", "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["kind"], "change_trust_removed")
        self.assertIn("trustline removed", a["text"])
        self.assertNotIn("new trustline", a["text"])

    def test_per_asset_threshold_by_code(self):
        cfg = Config({"large_payment_threshold": 1000, "asset_thresholds": {"USDC": 100},
                      "accounts": [{"address": WHALE, "role": "whale"}]})
        e = AlertEngine(cfg)
        self.assertIsNotNone(e.process(pay("1", WHALE, OTHER, 150,
                                           "credit_alphanum4", "USDC", ISSUER)))
        self.assertIsNone(e.process(pay("2", WHALE, OTHER, 150)))  # XLM still 1000

    def test_per_asset_threshold_by_code_and_issuer_wins(self):
        cfg = Config({"large_payment_threshold": 1000,
                      "asset_thresholds": {"USDC": 100, f"USDC:{ISSUER}": 5000},
                      "accounts": [{"address": WHALE, "role": "whale"}]})
        e = AlertEngine(cfg)
        self.assertIsNone(e.process(pay("1", WHALE, OTHER, 150,
                                        "credit_alphanum4", "USDC", ISSUER)))
        self.assertIsNotNone(e.process(pay("2", WHALE, OTHER, 150,
                                           "credit_alphanum4", "USDC", FAKE_ISSUER)))

    def test_decimal_amount_precision(self):
        self.assertIsNone(engine().process(pay("1", WHALE, OTHER, "999.9999999")))
        a = engine().process(pay("1", WHALE, OTHER, "1000.0000001"))
        self.assertIsInstance(a["amount"], Decimal)
        self.assertEqual(a["amount"], Decimal("1000.0000001"))

    def test_bad_role_rejected(self):
        with self.assertRaises(ValueError):
            Config({"accounts": [{"address": WHALE, "role": "admin"}]})

    def test_create_account_below_threshold_watch_ignored(self):
        cfg = Config({"large_payment_threshold": 1000,
                      "accounts": [{"address": WHALE, "role": "watch"}]})
        rec = {"id": "1", "type": "create_account", "account": OTHER, "funder": WHALE,
               "starting_balance": "10.0000000", "transaction_hash": "f" * 64}
        self.assertIsNone(AlertEngine(cfg).process(rec))

    def test_telegram_exception_never_raises(self):
        with mock.patch.object(stellar_orbit.urllib.request, "urlopen",
                               side_effect=OSError("down")):
            self.assertFalse(send_telegram("hi", token="t", chat_id="1"))


class TestStellarNativeOps(unittest.TestCase):
    def test_path_payment_strict_receive(self):
        rec = {"id": "1", "type": "path_payment_strict_receive", "from": DEV, "to": OTHER,
               "amount": "2000.0000000", "asset_type": "credit_alphanum4",
               "asset_code": "USDC", "asset_issuer": ISSUER,
               "source_amount": "21000.0000000", "source_asset_type": "native",
               "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["kind"], "path_payment")
        self.assertIn("21,000.00 XLM → 2,000.00 USDC (issuer", a["text"])

    def test_path_payment_small_whale_ignored(self):
        rec = {"id": "1", "type": "path_payment_strict_send", "from": WHALE, "to": OTHER,
               "amount": "5.0000000", "asset_type": "native",
               "source_amount": "5.0000000", "source_asset_type": "native",
               "transaction_hash": "f" * 64}
        self.assertIsNone(engine().process(rec))

    def test_create_claimable_balance_sponsor_out(self):
        rec = {"id": "1", "type": "create_claimable_balance", "sponsor": DEV,
               "asset": f"USDC:{ISSUER}", "amount": "25.0000000",
               "claimants": [{"destination": OTHER}], "transaction_hash": "f" * 64}
        a = engine().process(rec)  # dev OUT: any size
        self.assertEqual(a["kind"], "create_claimable_balance")
        self.assertIn("USDC (issuer", a["text"])

    def test_create_claimable_balance_claimant_in(self):
        rec = {"id": "1", "type": "create_claimable_balance", "sponsor": OTHER,
               "asset": "native", "amount": "5000.0000000",
               "claimants": [{"destination": WHALE}], "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["direction"], "IN")
        self.assertIn("5,000.00 XLM", a["text"])

    def test_claim_claimable_balance(self):
        rec = {"id": "1", "type": "claim_claimable_balance", "claimant": WHALE,
               "balance_id": "ab" * 32, "transaction_hash": "f" * 64}
        a = engine().process(rec)
        self.assertEqual(a["kind"], "claim_claimable_balance")

    def test_claim_claimable_unwatched_ignored(self):
        rec = {"id": "1", "type": "claim_claimable_balance", "claimant": OTHER,
               "balance_id": "ab" * 32, "transaction_hash": "f" * 64}
        self.assertIsNone(engine().process(rec))


class TestPersistenceAndIsolation(unittest.TestCase):
    def test_state_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            cfg = engine().cfg
            e1 = AlertEngine(cfg, state_path=path)
            self.assertIsNotNone(e1.process(pay("1", WHALE, OTHER, 5000)))
            e2 = AlertEngine(cfg, state_path=path)  # simulated restart
            self.assertIsNone(e2.process(pay("1", WHALE, OTHER, 5000)))
            self.assertIsNotNone(e2.process(pay("2", WHALE, OTHER, 5000)))

    def test_corrupt_state_file_starts_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            with open(path, "w") as f:
                f.write("not json")
            self.assertEqual(StateStore(path).load(), {})

    def test_state_cap_evicts_oldest(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            store = StateStore(path, max_seen=3)
            store.save({"a": True, "b": True, "c": True, "d": True})
            self.assertEqual(list(store.load()), ["b", "c", "d"])

    def test_bot_isolates_account_and_telegram_failures(self):
        cfg = Config({"large_payment_threshold": 1000, "max_alerts_per_account": 5,
                      "accounts": [{"address": WHALE, "label": "Bad", "role": "whale"},
                                   {"address": DEV, "label": "Dev", "role": "dev"}]})
        eng = AlertEngine(cfg)

        def fake_fetch(network, account, limit=20):
            if account == WHALE:
                raise OSError("horizon down")
            return [pay("1", DEV, OTHER, 10)]

        # First account's Horizon fetch dies AND Telegram raises: the
        # healthy second account must still alert, poller must not crash.
        with mock.patch.object(bot, "fetch_payments", side_effect=fake_fetch), \
             mock.patch.object(bot, "send_telegram", side_effect=RuntimeError("tg down")), \
             mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t",
                                          "TELEGRAM_CHAT_ID": "1"}):
            self.assertEqual(bot.run_once(cfg, eng), 1)

    def test_bot_alert_cap_per_account(self):
        cfg = Config({"large_payment_threshold": 1000, "max_alerts_per_account": 2,
                      "accounts": [{"address": WHALE, "label": "W", "role": "whale"}]})
        records = [pay(str(i), WHALE, OTHER, 5000) for i in range(5)]
        with mock.patch.object(bot, "fetch_payments", return_value=records):
            self.assertEqual(bot.run_once(cfg, AlertEngine(cfg)), 2)


if __name__ == "__main__":
    unittest.main()
