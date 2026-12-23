"""Live poller — real Horizon data, read-only.
Usage:
  python3 bot.py --once                 # one pass, print alerts
  python3 bot.py --once --no-state      # fresh pass, ignore saved dedupe state
  python3 bot.py --config my.json       # poll every 30s with your config
Telegram delivery only if TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID env vars set.
Dedupe state persists in the config's state_file (default
.stellar-orbit-state.json) so restarts do not re-alert. No secret keys are
read or needed. This never signs or submits transactions.
"""
import argparse
import os
import time

from stellar_orbit import AlertEngine, Config, fetch_payments, send_telegram


def run_once(cfg, engine):
    """One pass over all accounts. Failures are isolated per account and
    per record: one bad account, record, or Telegram outage never stops
    the rest."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    total = 0
    for acct in cfg.accounts:
        try:
            records = fetch_payments(cfg.network, acct["address"], limit=20)
        except Exception as e:  # network/account-not-found: report, keep going
            print(f"[{acct['label']}] Horizon fetch failed: {e}")
            continue
        fired = 0
        for rec in reversed(records):  # oldest first
            try:
                alert = engine.process(rec)
            except Exception as e:  # one malformed record must not kill the pass
                print(f"[{acct['label']}] record skipped: {e}")
                continue
            if not alert:
                continue
            if cfg.max_alerts_per_account and fired >= cfg.max_alerts_per_account:
                continue  # anti-spam cap; record already marked seen
            fired += 1
            total += 1
            print(alert["text"], "\n")
            if token and chat:
                try:
                    delivered = send_telegram(alert["text"], token, chat)
                except Exception:  # send_telegram already swallows; belt + braces
                    delivered = False
                if not delivered:
                    print(f"[{acct['label']}] Telegram delivery failed "
                          f"(alert printed above)")
        engine.save_state()
    return total


def main(argv=None):
    parser = argparse.ArgumentParser(description="Stellar Orbit Watch (read-only)")
    parser.add_argument("--once", action="store_true", help="one pass, then exit")
    parser.add_argument("--config", default="config.example.json")
    parser.add_argument("--state", default=None,
                        help="dedupe state file (default: config state_file)")
    parser.add_argument("--no-state", action="store_true",
                        help="ignore saved dedupe state (fresh proof run)")
    parser.add_argument("--interval", type=int, default=30, help="poll seconds")
    args = parser.parse_args(argv)

    cfg = Config.load(args.config)
    state_path = None if args.no_state else (args.state or cfg.state_file)
    engine = AlertEngine(cfg, state_path=state_path)
    print(f"Stellar Orbit Watch — {cfg.network}, {len(cfg.accounts)} accounts, "
          f"threshold {cfg.large_threshold:,.0f}, "
          f"state {'off' if not state_path else state_path}")
    if args.once:
        n = run_once(cfg, engine)
        print(f"Done — {n} alerts from latest Horizon records.")
        return n
    try:
        while True:
            run_once(cfg, engine)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("Stopped.")
        return 0


if __name__ == "__main__":
    main()
