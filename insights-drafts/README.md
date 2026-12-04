# Insights drafts — NOT published

Everything in this directory is a **draft**. The site's Insights
system publishes by file presence: `_load_insights()` in app.py
parses every `*.md` in `insights/` and only there, so a file in
this directory renders nowhere — not on /insights, not in the
feed, and not on /ask-a-hacker.

## Ask a Hacker workflow (Round 4, item 13)

1. A reader submits a question through the public contact form
   with the **Ask a Hacker** category (the form on /ask-a-hacker
   carries it automatically). It lands in the site contacts store
   like any other contact submission — same Turnstile check, same
   storage, no new store.
2. The desk drafts the Q&A post:

   ```
   python3 tools/r4/ask_a_hacker.py --contact-id <id>
   # or, for a question that arrived by phone/email:
   python3 tools/r4/ask_a_hacker.py --question "the question as asked"
   ```

   The draft lands here, stamped `category: ask-a-hacker`, with
   the question as asked and a marked placeholder for the answer.
3. The owner writes the answer in the draft, in plain language.
4. **Publish move — exactly one step:**

   ```
   mv insights-drafts/<slug>.md insights/<slug>.md
   ```

   then deploy as usual. Only a published post (in `insights/`,
   carrying the `ask-a-hacker` category) is listed on the public
   /ask-a-hacker archive.

The draft tool never publishes: it writes only into this
directory and refuses a slug that is already published.
