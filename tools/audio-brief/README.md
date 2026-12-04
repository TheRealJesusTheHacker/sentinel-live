# Sentinel Audio Cyber Brief — player plumbing (ADDITIONS ROUND 2, item 14)

Coordinator: this is a STAGED change. Nothing here is deployed.
Integrate the app.py + template changes below, run the new test
file (`tests/test_audio_brief_player.py`), then stage episode data
on the box only when an episode has been quality-approved and the
owner has said publish.

## What changed (in this clone)

| File | Change |
| --- | --- |
| `app.py` | `_AUDIO_DIR` (`data/audio-brief/`, env `SENTINEL_LIVE_AUDIO_DIR`), strict `_load_audio_episodes()` (published only), `GET /sentinel-news/audio/{name}` (index-allowlisted `FileResponse`, `audio/mpeg`), `/sentinel-news` context gains `audio_episodes`. |
| `templates/sentinel_news.html` | Player block at the top of the news list, rendered ONLY when at least one published episode exists (empty state = block omitted entirely, the KC-headlines precedent). Native `<audio controls preload="none">`, self-hosted file, download fallback link. Branding: existing `.ins-card` styles (black/white/green) — no new CSS, no inline style/script. |
| `tools/audio-brief/episodes.example.json` | The episodes data-file format (see below). The live file lives at `data/audio-brief/episodes.json` on the box — data, not a repo file, like `data/news/`. |

## ⚠ CSP FLAG — checked, NO change needed (read before deploying)

The task brief warned `media-src` might need a minimal `'self'`
extension. **It does not.** The site's enforcing CSP in app.py
(the `_MANAGED_HEADERS` block, CSP PASS 2026-10-27) already ends
with `media-src 'self'`, and episode audio is served same-origin
from `/sentinel-news/audio/<file>.mp3` — so the player works under
the policy exactly as shipped. **No CSP change is included in this
staged change, and none should be added.** The pin in
`tests/test_audio_brief_player.py` asserts `media-src 'self'` is
present so a future CSP edit cannot silently break the player.
(If episodes were ever hosted on another origin, THAT would need a
policy change — do not do it; self-hosting is the design.)

## Episodes data file

`data/audio-brief/episodes.json`:

```json
{"episodes": [
  {"slug": "episode-001", "title": "Sentinel Audio Cyber Brief — Episode 1: week of October 25, 2026",
   "date": "2026-10-31", "state": "draft", "audio_file": "episode-001.mp3",
   "duration_seconds": 213.4}
]}
```

Rules (enforced by `_load_audio_episodes`): an entry renders/serves
only when `state` is `"published"`, `date` is a real YYYY-MM-DD,
`title` is non-empty, `audio_file` matches `[a-z0-9][a-z0-9-]*.mp3`,
and the file exists in the same directory. The audio route serves
ONLY files named by published entries — a draft's mp3 staged early
still 404s. Publishing an episode = flip its entry to
`"published"` (the deliberate human step; the pipeline only ever
stages `state: "draft"` metadata).

## Pipeline

The generator is the automation lane's `audio_brief.py`
(workspace `additions-round2-work/automation/`): it builds the
narration script from the week's published desk items (read via
the intake ssh-sqlite machinery, never scraped), and — only with a
quality-approved local TTS engine — the mp3 that this player
serves. See the lane evidence for the current TTS quality blocker.
