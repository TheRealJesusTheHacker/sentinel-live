# Plain-Language Security Library — explainer records

One Markdown file per explainer: `library/<slug>.md`. This README
is the only non-explainer `.md` here (the loader skips it by name).

## Front matter (YAML between the two `---` lines)

| Field | Rule |
|---|---|
| `slug` | `[a-z0-9][a-z0-9-]*`, max 80; MUST equal the filename |
| `title_en` / `title_es` | Explainer headline, English / Spanish |
| `dek_en` / `dek_es` | 1–2 sentence summary (cards, meta description) |
| `service` | EXACTLY one price-book name (same vocabulary as stories/README.md) |
| `service_path` | The service's own page path, e.g. `/services/it-services` |
| `weight` | Integer; index ordering, higher first |

A record missing a required field, with a bad slug, or with an
off-book `service` is skipped whole (logged) — it never
half-renders. Quote any value containing `: ` (the stories
quoting rule applies unchanged).

## Body

Two marked sections, in this order, both required and non-empty:

```
<!-- en -->
<English body>
<!-- es -->
<Spanish body>
```

Bodies use the Insights Markdown subset (rendered by
`_insight_body_html`): `## ` / `### ` headings, `- ` list
items, `**bold**`, `[text](/path)` links, blank-line-separated
paragraphs. No raw HTML, no images, no invented statistics.

## Routes a record lands on

- `/library` and `/es/biblioteca` (the library indexes)
- `/library/<slug>` and `/es/biblioteca/<slug>`
- the sitemap (both language URLs)

Each explainer page cross-links its service page and the
Security Scorecard in its own language, and lists the published
What We Found stories filed under the same service — resolved
live from `_load_stories()` at request time, so a story that
publishes later appears here with no edit to this record.
