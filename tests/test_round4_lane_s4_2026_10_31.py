"""Round 4 Lane S4 pins (ROUND4-2026-10-31): items 12 + 13.

  * Item 12 — DEFCON sector briefs: the stdlib job in
    tools/r4/defcon_sector_briefs.py consumes ONLY the Round 3
    detector's recorded queue (data/defcon_changes_queue.jsonl
    shape). A change fixture produces exactly three News Desk
    briefs (landlords / churches / small medical offices) with
    the event's real from/to levels and timestamp; each event is
    consumed exactly once (own state file, replay-safe); an
    empty queue is a clean no-op; an invalid queue line can
    never become a brief; briefs are valid site-store items.
    (Originally pinned as DRAFTS under the Round 4 draft-only
    rule; re-pinned 2026-11-08 — the automation-first order
    flipped the job to publish-on-file, going forward only.)
  * Item 13 — Ask a Hacker: the contact form's NEW minimal
    category concept (CONTACT_CATEGORIES) lands a submission in
    the same contacts store with the "Ask a Hacker" marker,
    through the same Turnstile seam (stubbed exactly as
    test_turnstile.py stubs it); the desk tool
    tools/r4/ask_a_hacker.py writes an Insights DRAFT into
    insights-drafts/ (outside the published insights/ dir) and
    nothing reaches the public /ask-a-hacker archive until the
    owner publish move (one mv) puts the file in insights/;
    the empty archive renders the honest empty state and the
    shared footer with its three social hrefs (item 19c).
"""
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker",
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the
    # GitHub footer icon is gone (account suspended; the estate
    # is leaving GitHub) — the shared footer row is the
    # Facebook + Instagram pair now.
)


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    if (SRC / "clinic_config.json").is_file():
        shutil.copy(SRC / "clinic_config.json", tmp / "clinic_config.json")
    (tmp / "config.yaml").write_text(config_text, encoding="utf-8")
    feeds_spec = importlib.util.spec_from_file_location(
        "feeds", tmp / "feeds.py")
    feeds_mod = importlib.util.module_from_spec(feeds_spec)
    sys.modules["feeds"] = feeds_mod
    feeds_spec.loader.exec_module(feeds_mod)
    spec = importlib.util.spec_from_file_location(name, tmp / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_tool(rel, name):
    spec = importlib.util.spec_from_file_location(name, SRC / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    """The site with Turnstile ENABLED and its one network seam
    stubbed to accept — the test_turnstile.py pattern."""
    tmp = tmp_path_factory.mktemp("sl-r4s4")
    mod = _load_app(tmp, "sl_app_r4s4",
                    "turnstile:\n  enabled: true\n"
                    "  secret_key: \"test-secret-not-real\"\n")

    async def accept(secret, token, remoteip):
        assert secret == "test-secret-not-real"
        return {"success": True}

    mod._turnstile_siteverify = accept
    return mod


def _client(mod, ip="10.4.0.1"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _flat(text):
    return " ".join(text.split())


# ============================================================ item 12
briefs = _load_tool("tools/r4/defcon_sector_briefs.py", "r4_briefs")

EVENT = {
    "id": "cyber-20261031T140500Z-4-3",
    "engine": "cyber",
    "engine_label": "Cyber DEFCON",
    "from_defcon": 4, "from_name": "GUARDED",
    "to_defcon": 3, "to_name": "ELEVATED",
    "changed_at": "2026-10-31T14:05:00+00:00",
    "changed_at_ct": "October 31, 2026, 9:05 AM CT",
    "expires_at": "2026-11-03T14:05:00+00:00",
}


def _queue(tmp_path, events):
    q = tmp_path / "defcon_changes_queue.jsonl"
    q.write_text("".join(json.dumps(e) + "\n" for e in events),
                 encoding="utf-8")
    return q


def _run(tmp_path, queue):
    return briefs.run(queue_path=queue,
                      news_dir=tmp_path / "news",
                      state_path=tmp_path / "r4" / "state.json")


def test_change_fixture_files_exactly_three_published_briefs(tmp_path):
    code, filed = _run(tmp_path, _queue(tmp_path, [EVENT]))
    assert code == 0 and len(filed) == 3
    files = sorted((tmp_path / "news").glob("*.json"))
    assert len(files) == 3
    by_sector = {}
    for f in files:
        item = json.loads(f.read_text(encoding="utf-8"))
        by_sector[item["collector_id"].rsplit(":", 1)[1]] = item
        # Publish-on-file discipline, both vocabularies, origin
        # marked. (Re-pinned 2026-11-08: the automation-first
        # order retired the Round 4 draft-only rule — briefs
        # publish on file, going forward only.)
        assert item["state"] == "published"
        assert item["status"] == "published"
        assert item["origin"] == "defcon-brief"
        # Closed desk tag set + KC scope.
        assert item["tag"] == "Threat Watch"
        assert item["scope"] == "Kansas City"
        assert item["date"] == "2026-10-31"
        # The real facts of the recorded change, in the body.
        body = item["body"]
        assert "from 4 (GUARDED) to 3 (ELEVATED)" in body
        assert "October 31, 2026, 9:05 AM CT" in body
        # Exactly three concrete actions.
        actions = [ln for ln in body.splitlines()
                   if ln.startswith("- ")]
        assert len(actions) == 3
    assert set(by_sector) == {"landlords", "churches", "medical"}
    assert by_sector["churches"]["title"] == (
        "Cyber DEFCON raised to 3 — what it means for churches")
    assert "landlords and property managers" in \
        by_sector["landlords"]["title"]
    assert "small medical offices" in by_sector["medical"]["title"]
    # Medical: HIPAA-aware at most — named, never promised.
    med = by_sector["medical"]["body"]
    assert "HIPAA" in med
    assert "not compliance advice" in med
    assert "does not by itself meet HIPAA" in med


def test_briefs_are_valid_store_items_and_render(tmp_path, app_mod):
    # Re-pinned 2026-11-08 alongside the publish-on-file flip:
    # briefs are published store items, so they DO reach the page
    # (pre-flip this test pinned that they never render).
    _run(tmp_path, _queue(tmp_path, [EVENT]))
    news_dir = tmp_path / "news"
    for f in news_dir.glob("*.json"):
        item = json.loads(f.read_text(encoding="utf-8"))
        assert app_mod._news_parse_item(item) is not None
    app_mod._NEWS_DIR = news_dir
    app_mod._news_cache = {"key": None, "items": []}
    try:
        loaded = app_mod._load_news()
        assert len(loaded) == 3  # published briefs reach the page
    finally:
        app_mod._news_cache = {"key": None, "items": []}


def test_event_consumed_exactly_once_replay_safe(tmp_path):
    queue = _queue(tmp_path, [EVENT])
    code, filed = _run(tmp_path, queue)
    assert len(filed) == 3
    before = {f.name: f.read_bytes()
              for f in (tmp_path / "news").glob("*.json")}
    code, filed = _run(tmp_path, queue)
    assert code == 0 and filed == []
    after = {f.name: f.read_bytes()
             for f in (tmp_path / "news").glob("*.json")}
    assert before == after and len(after) == 3
    state = json.loads((tmp_path / "r4" / "state.json")
                       .read_text(encoding="utf-8"))
    assert state["consumed"] == [EVENT["id"]]
    # The shared queue itself is never modified by this job.
    assert queue.read_text(encoding="utf-8") == \
        json.dumps(EVENT) + "\n"


def test_empty_queue_is_a_clean_noop(tmp_path, capsys):
    missing = tmp_path / "no-queue.jsonl"
    code, filed = briefs.run(
        queue_path=missing, news_dir=tmp_path / "news",
        state_path=tmp_path / "r4" / "state.json")
    assert code == 0 and filed == []
    assert not (tmp_path / "news").exists()
    assert not (tmp_path / "r4" / "state.json").exists()
    assert "no unconsumed DEFCON change events" in capsys.readouterr().out
    # An existing-but-empty queue behaves the same.
    code, filed = _run(tmp_path, _queue(tmp_path, []))
    assert code == 0 and filed == []


def test_invalid_queue_line_never_becomes_a_brief(tmp_path, capsys):
    bad = dict(EVENT, to_name="SEVERE")  # name/number mismatch
    code, filed = _run(tmp_path, _queue(tmp_path, [bad]))
    assert code == 0 and filed == []
    assert not (tmp_path / "news").exists()
    assert not (tmp_path / "r4" / "state.json").exists()
    assert "failed validation" in capsys.readouterr().out


def test_lowered_direction_and_geo_engine(tmp_path):
    ev = dict(EVENT, id="geo-20261031T150000Z-3-4", engine="geo",
              engine_label="Geopolitical DEFCON (estimate)",
              from_defcon=3, from_name="ELEVATED",
              to_defcon=4, to_name="GUARDED")
    code, filed = _run(tmp_path, _queue(tmp_path, [ev]))
    assert code == 0 and len(filed) == 3
    church = [json.loads(f.read_text(encoding="utf-8"))
              for f in (tmp_path / "news").glob("*churches*.json")]
    assert len(church) == 1
    assert church[0]["title"].startswith(
        "Geopolitical DEFCON (estimate) lowered to 4")


def test_briefs_job_dry_run_writes_nothing(tmp_path):
    code, filed = briefs.run(
        queue_path=_queue(tmp_path, [EVENT]),
        news_dir=tmp_path / "news",
        state_path=tmp_path / "r4" / "state.json", dry_run=True)
    assert code == 0 and len(filed) == 3
    assert not (tmp_path / "news").exists()
    assert not (tmp_path / "r4" / "state.json").exists()


def test_briefs_units_exist_and_point_at_the_job():
    svc = (SRC / "tools/r4/units/sentinel-r4-defcon-sector-briefs.service") \
        .read_text(encoding="utf-8")
    tmr = (SRC / "tools/r4/units/sentinel-r4-defcon-sector-briefs.timer") \
        .read_text(encoding="utf-8")
    assert "tools/r4/defcon_sector_briefs.py" in svc
    assert "User=svclive" in svc
    assert "OnCalendar=" in tmr and "WantedBy=timers.target" in tmr


# ============================================================ item 13
ask = _load_tool("tools/r4/ask_a_hacker.py", "r4_ask_a_hacker")

ASK = {"name": "Pat Reader", "email": "pat@example.co",
       "subject": "", "message": "Is public wifi safe for banking?",
       "category": "Ask a Hacker",
       "cf-turnstile-response": "test-token"}


def _contacts(mod):
    conn = sqlite3.connect(mod.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in
                conn.execute("SELECT * FROM contacts ORDER BY id")]
    finally:
        conn.close()


def test_ask_category_lands_in_contact_store(app_mod):
    client = _client(app_mod, "10.4.1.1")
    with client:
        r = client.post("/api/contact", json=ASK)
    assert r.status_code == 200 and r.json()["ok"] is True
    rows = [row for row in _contacts(app_mod)
            if row["message"] == ASK["message"]]
    assert len(rows) == 1
    assert rows[0]["category"] == "Ask a Hacker"


def test_category_is_optional_and_validated(app_mod):
    client = _client(app_mod, "10.4.1.2")
    with client:
        plain = {k: v for k, v in ASK.items() if k != "category"}
        plain["message"] = "A plain contact message."
        r = client.post("/api/contact", json=plain)
        assert r.status_code == 200
        bad = dict(ASK, category="Not a real category",
                   message="A message with an invented category.")
        r = client.post("/api/contact", json=bad)
        assert r.status_code == 400
    rows = _contacts(app_mod)
    plain_rows = [row for row in rows
                  if row["message"] == "A plain contact message."]
    assert len(plain_rows) == 1 and plain_rows[0]["category"] == ""
    assert not [row for row in rows
                if row["message"] ==
                "A message with an invented category."]


def test_ask_page_form_carries_the_category_and_footer(app_mod):
    client = _client(app_mod, "10.4.1.3")
    with client:
        page = client.get("/ask-a-hacker")
    assert page.status_code == 200
    assert 'id="cf-category"' in page.text
    assert 'value="Ask a Hacker"' in page.text
    assert "/static/js/contact.js" in page.text
    for href in SOCIAL_HREFS:  # item 19(c): shared footer socials
        assert href in page.text


def test_empty_archive_renders_the_honest_state(app_mod):
    client = _client(app_mod, "10.4.1.4")
    with client:
        page = client.get("/ask-a-hacker")
    assert page.status_code == 200
    assert "No answered questions yet — ask the first one" in \
        _flat(page.text)
    # No published Insights post is an Ask a Hacker post yet, so
    # none of the notebook's titles may leak onto this archive.
    assert "Having backups is not the same as having a restore" \
        not in page.text


def test_draft_tool_writes_drafts_only_then_publish_move_lists(
        app_mod, tmp_path):
    insights_dir = Path(app_mod._INSIGHTS_DIR)
    drafts_dir = tmp_path / "insights-drafts"
    path = ask.write_draft(
        "  Is public   wifi safe\nfor banking?  ", "2026-10-31",
        drafts_dir=drafts_dir, published_dir=insights_dir,
        asked_by="Pat Reader")
    assert path.parent == drafts_dir
    text = path.read_text(encoding="utf-8")
    assert "category: ask-a-hacker" in text
    assert "Is public wifi safe for banking?" in text  # as asked, trimmed
    assert ask.ANSWER_PLACEHOLDER in text
    assert "not compliance or legal advice" in text
    assert not (insights_dir / path.name).exists()
    # Nothing on the archive while the post is only a draft.
    client = _client(app_mod, "10.4.1.5")
    with client:
        page = client.get("/ask-a-hacker")
    assert "Is public wifi safe for banking?" not in page.text
    assert "No answered questions yet" in _flat(page.text)
    # The one-step owner publish move.
    shutil.move(str(path), str(insights_dir / path.name))
    app_mod._insights_cache = {"key": None, "posts": []}
    try:
        with client:
            page = client.get("/ask-a-hacker")
            post_page = client.get("/insights/" + path.stem)
    finally:
        (insights_dir / path.name).unlink()
        app_mod._insights_cache = {"key": None, "posts": []}
    assert "Is public wifi safe for banking?" in page.text
    assert "No answered questions yet" not in _flat(page.text)
    assert post_page.status_code == 200


def test_tool_by_contact_id_and_marker_refusal(app_mod, tmp_path):
    rows = _contacts(app_mod)
    ask_row = [r for r in rows if r["category"] == "Ask a Hacker"][0]
    plain_row = [r for r in rows if r["category"] == ""][0]
    drafts_dir = tmp_path / "drafts-by-id"
    rc = ask.main(["--contact-id", str(ask_row["id"]),
                   "--db", str(app_mod.DB_PATH),
                   "--drafts-dir", str(drafts_dir),
                   "--published-dir", str(app_mod._INSIGHTS_DIR),
                   "--date", "2026-10-31"])
    assert rc == 0
    made = list(drafts_dir.glob("*.md"))
    assert len(made) == 1
    assert "Is public wifi safe for banking?" in \
        made[0].read_text(encoding="utf-8")
    # A general contact message is NOT a Q&A submission.
    rc = ask.main(["--contact-id", str(plain_row["id"]),
                   "--db", str(app_mod.DB_PATH),
                   "--drafts-dir", str(drafts_dir),
                   "--published-dir", str(app_mod._INSIGHTS_DIR),
                   "--date", "2026-10-31"])
    assert rc == 1
    assert len(list(drafts_dir.glob("*.md"))) == 1


def test_tool_cli_pasted_question(tmp_path):
    out = subprocess.run(
        [sys.executable, str(SRC / "tools/r4/ask_a_hacker.py"),
         "--question", "Should I reuse one password everywhere?",
         "--drafts-dir", str(tmp_path / "d"),
         "--published-dir", str(tmp_path / "p"),
         "--date", "2026-10-31"],
        capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    made = list((tmp_path / "d").glob("ask-a-hacker-*.md"))
    assert len(made) == 1
    assert "NOT published" in out.stdout
    assert not list((tmp_path / "p").glob("*.md"))


def test_drafts_location_is_documented_and_outside_insights():
    readme = (SRC / "insights-drafts" / "README.md") \
        .read_text(encoding="utf-8")
    assert "mv insights-drafts/<slug>.md insights/<slug>.md" in readme
    assert "never publishes" in readme or "NEVER" in readme.upper()
