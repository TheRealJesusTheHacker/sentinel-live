# Sentinel News Weekly Digest — compiler + sender (EXPANSION-2026-11-03, item 7; send half 2026-11-08, census F-02)

Week-in-review email for the Sentinel News **newsletter** subscribers
(the double opt-in store behind `/sentinel-news`). From 2026-11-03 to
2026-11-08 this was machinery only: the compiler staged a draft and
stopped, and the first send was a parked owner flip. The
automation-first operating order (2026-11-08) retired that flip: the
tool now carries the send half, and the wired Sunday unit runs it
with `--send`.

How the send works (the `tools/sentinel_digest.py` pattern — the KC
Scam Alerts digest whose send path is live):

- Compile + stage the draft exactly as before
  (`data/newsletter/drafts/<issue-key>.json`, one per ISO week).
- Then send that staged issue, per-recipient, to the store's
  **confirmed** subscribers only (double opt-in completed; pending
  rows are never addressed). Transport: SMTP to 127.0.0.1:25 first,
  the local sendmail binary as fallback.
- An idempotent send ledger (`data/newsletter/send-ledger.json`,
  keyed by issue + SHA-256 of the address) makes a re-run unable to
  mail the same subscriber the same issue twice; the ledger is saved
  after each successful send.
- The send **refuses** while `SENTINEL_NEWSLETTER_UNSUB_URL` is
  unset — no bulk edition without a working unsubscribe mechanism.
  The unit sets it to the live `/newsletter/unsubscribe` page.
- A zero-audience week (no store, or no confirmed rows) is a quiet
  no-op: compile, stage, log counts, send nothing. That is the
  current live state — the audience is zero today, so the wired
  `--send` run sends mail to nobody until the first subscriber
  confirms.

| File | Deployed to |
| --- | --- |
| `newsletter_digest.py` | `/opt/sentinel-live/tools/newsletter-digest/newsletter_digest.py` (svclive:svclive, 0755) |
| `sentinel-newsletter-digest.service` | `/etc/systemd/system/sentinel-newsletter-digest.service` |
| `sentinel-newsletter-digest.timer` | `/etc/systemd/system/sentinel-newsletter-digest.timer` (enabled + active; Sundays 17:00 America/Chicago — one hour before the KC-list digest, no shared state) |

Each run writes `data/newsletter/drafts/<issue-key>.json` on the
box (one draft per ISO week; a same-week re-run refreshes it) with
the rendered text + HTML parts, the featured items with their
corroboration scores, and audience metadata stating the real
confirmed-subscriber count at compile time (zero while the store
does not exist — the honest state, recorded in the draft).

Ranking: corroboration first (distinct other outlets in the window
sharing a CVE with the item, +1 for an authoritative source —
CISA/IC3), then recency (date, updatedAt, slug — the site's order).

This is deliberately separate from `tools/digest/sentinel_digest.py`:
that tool serves the KC Scam Alerts list (`kc_subscribers` table)
and its send path is live by the owner's earlier order. The
newsletter audience, store, and draft staging are this tool's alone.
