# KC Cyber Alerts Weekly Digest — compiler + sender (FEATURE-WAVE-2026-11-09, item 11)

Weekly email for the **KC Cyber Alerts** list — a double-opt-in list
distinct from the general Sentinel News newsletter, with its own
sibling store following the newsletter store's contract
(`data/newsletter/kc-cyber-subscribers.json`: `{email, state,
token_hash, created_at, confirmed_at, lang}`). Signup, confirm, and
unsubscribe live in `app.py` (`/api/kc-cyber-alerts/signup`,
`/kc-cyber-alerts/confirm`, `/kc-cyber-alerts/unsubscribe`); signup
surfaces are the KC Cyber Week pages (EN + ES) and the Sentinel News
page.

How the send works (the `tools/newsletter-digest/newsletter_digest.py`
rails, followed exactly):

- Compile + stage a draft (`data/newsletter/kc-cyber-drafts/<issue-key>.json`,
  one per ISO week; no recipient data is ever written into it).
- Send that issue, per-recipient, to **confirmed** subscribers only,
  each in the language their store row carries. Transport: SMTP to
  127.0.0.1:25 first, the local sendmail binary as fallback.
- **Send rule:** an issue is sent ONLY when KC-scoped published items
  exist in the trailing 7 Chicago days — published Sentinel News items
  with scope "Kansas City" (which includes the KC scam alerts:
  scope Kansas City + tag "Threat Watch") plus published Scam of the
  Week columns (title prefix "Scam of the Week:"), deduplicated by
  slug. Zero KC items = zero sends, logged.
- An idempotent send ledger (`data/newsletter/kc-cyber-send-ledger.json`,
  keyed by issue + SHA-256 of the address) makes a re-run unable to
  mail the same subscriber the same issue twice; the ledger is saved
  after each successful send.
- The send **refuses (exit 2, zero sends)** while
  `SENTINEL_KC_CYBER_ALERTS_UNSUB_URL` is unset. This is a KC-specific
  env by design, not `SENTINEL_NEWSLETTER_UNSUB_URL`: that env points
  at `/newsletter/unsubscribe`, which operates on the general list's
  store only and could not unsubscribe a KC Cyber Alerts reader from
  this list. The unit below sets the KC env to the live
  `/kc-cyber-alerts/unsubscribe` page.
- A zero-audience week (no store, or no confirmed rows) is a quiet
  no-op — the current live state (zero subscribers), so the wired
  `--send` run sends mail to nobody until the first subscriber
  confirms.

| File | Deployed to |
| --- | --- |
| `kc_cyber_alerts_digest.py` | `/opt/sentinel-live/tools/kc-cyber-alerts-digest/kc_cyber_alerts_digest.py` (svclive:svclive, 0755) |
| `sentinel-kc-cyber-alerts-digest.service` | `/etc/systemd/system/sentinel-kc-cyber-alerts-digest.service` |
| `sentinel-kc-cyber-alerts-digest.timer` | `/etc/systemd/system/sentinel-kc-cyber-alerts-digest.timer` (enabled + active; Sundays 19:00 America/Chicago — after the general newsletter digest at 17:00 and the KC Scam Alerts digest at 18:00, no shared state with either) |

This is deliberately separate from both existing digests:
`tools/newsletter-digest/` serves the general newsletter audience
(`newsletter/subscribers.json`), and `tools/digest/sentinel_digest.py`
serves the KC Scam Alerts list (`kc_subscribers` table, immediate
per-alert sends plus its own weekly digest). KC Cyber Alerts is a
third, distinct list identity — a subscriber to one list is not a
subscriber to any other.
