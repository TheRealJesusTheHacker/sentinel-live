# Sentinel Weekly Digest — canonical source (ADDITIONS-2026-10-31, item 3)

Coordinator: integrate these files into the repo; the running copy on
the box was deployed from exactly these bytes (sha256 verified).

| File | Deployed to |
| --- | --- |
| `sentinel_digest.py` | `/opt/sentinel-live/tools/sentinel_digest.py` (svclive:svclive, 0755) |
| `sentinel-digest.service` | `/etc/systemd/system/sentinel-digest.service` |
| `sentinel-digest.timer` | `/etc/systemd/system/sentinel-digest.timer` (enabled + active) |

Modes: `--preview` (render only), `--to ADDR` (single copy — proof
gate), `--send [--force]` (full confirmed list; what the timer runs).
Evidence: `../03-digest.md`.
