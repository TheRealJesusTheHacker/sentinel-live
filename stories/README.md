# What We Found — story records (the seeding interface)

One Markdown file per story lives in this directory:
`stories/<slug>.md`. This README is the only non-story `.md` here
(the loader skips it by name). The full design record is the
Growth Program lane record (LANE-3-story-machinery.md).

## Publish model — NOTHING auto-publishes

A story renders publicly ONLY when its record carries
`state: published`. Absent `state` means **draft**. A draft renders
nowhere: not on /insights, not on either series index, not at its
story URLs (plain 404), not in the sitemap. Flipping
`state: draft` → `state: published` plus the normal repo→server
deploy is the entire publish act.

## Front matter (YAML between the two `---` lines)

| Field | Required | Rule |
|---|---|---|
| `slug` | yes | `[a-z0-9][a-z0-9-]*`, max 80; MUST equal the filename without `.md` |
| `date` | yes | `YYYY-MM-DD` — the publication date |
| `state` | no | `draft` or `published`; absent = draft; any other value = file skipped |
| `service` | yes | EXACTLY one price-book name (list below), character-for-character |
| `title_en` / `title_es` | yes | Headline, English / Spanish |
| `dek_en` / `dek_es` | yes | 1–2 sentence summary (cards, lede, meta description) |
| `cost_en` / `cost_es` | no | The cost line written in full, e.g. `Cost at the standard rate: $125` / `Costo a la tarifa estándar: $125`. Both or neither. Rendered verbatim — include ONLY where the standard rate is documented |
| `weight` | no | Integer; same-day ordering tiebreak, higher first |

A record missing a required field, with a bad slug/date, an
off-list `service`, or an unpaired cost field is skipped whole
(logged) — it never half-renders. A file placed here should be
field-complete even while `state: draft`.

**YAML quoting rule:** front matter is real YAML. Any value
containing `: ` (a colon followed by a space) MUST be wrapped
in double quotes, or the file is unparseable and skipped whole
— this bit the founding seed (a dek reading "…a clean start:
everything deleted…" failed to parse until quoted). Safest:
always quote `dek_*` and `cost_*` values, as the examples do.

## `service` vocabulary (price-book names, verbatim)

Penetration Testing · Cybersecurity Consulting · IT Services ·
Computer & Network Installation · Security Camera Installation ·
Access Control Installation · Data Analysis · Digital Forensics ·
Incident Response · Cybersecurity Education · Account Recovery ·
OS Reinstall (Delete & Reinstall) · Virus & Malware Removal ·
Computer Tune-Up & Cleanup · New Computer Setup & Data Transfer ·
Home Network & Wi-Fi Setup

## Body

Two marked sections, in this order, both required and non-empty:

```
<!-- en -->
<English body>
<!-- es -->
<Spanish body>
```

Bodies use the Insights Markdown subset (rendered by
`_insight_body_html`, everything escaped first): `## ` / `### `
headings, `- ` list items, `**bold**`, `[text](/path)` or
`[text](https://…)` links, blank-line-separated paragraphs.
No raw HTML, no images.

Recommended beat headings — EN: `## What was wrong` ·
`## What we did` · `## What it cost` (only with a cost line) ·
`## The lesson`. ES: `## Qué estaba mal` · `## Qué hicimos` ·
`## Cuánto costó` (solo con línea de costo) · `## La lección`.

## Routes a published story lands on

- `/insights#what-we-found` (card in the series section)
- `/what-we-found` and `/es/lo-que-encontramos` (series indexes)
- `/what-we-found/<slug>` and `/es/lo-que-encontramos/<slug>`
- the sitemap (both language URLs, story date as lastmod)
