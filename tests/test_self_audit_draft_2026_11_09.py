"""Item 27 (Feature Wave 2026-11-09) — estate self-audit summary DRAFT.

Pins the draft-for-veto rails:
* the generator produces EN + ES drafts + a figures manifest;
* every headline figure in the draft matches the delivered records;
* the generator FAILS CLOSED (writes nothing) when a source figure is
  missing — figures are never invented;
* the draft is NOT a site surface: no route, no sitemap entry, no
  template in the served tree carries it;
* banned claim language (insurance/bonding/testimonial class) is absent.
"""
import json
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
GEN = SRC / "tools" / "self_audit" / "generate_summary.py"
RECORDS = Path.home() / "workspace" / "sentinel-live-deploy"


def _run(out: Path, records: Path = RECORDS):
    return subprocess.run(
        [sys.executable, str(GEN), "--out", str(out), "--records", str(records)],
        capture_output=True, text=True, timeout=60)


def test_generator_produces_sourced_drafts(tmp_path):
    r = _run(tmp_path)
    assert r.returncode == 0, r.stderr
    en = (tmp_path / "self-audit-summary.en.draft.html").read_text("utf-8")
    es = (tmp_path / "self-audit-summary.es.draft.html").read_text("utf-8")
    man = json.loads((tmp_path / "figures-manifest.json").read_text("utf-8"))
    for body in (en, es):
        assert "82.7" in body and "71.2" in body and "93.33" in body
        assert "124" in body and "95.5" in body
        assert "noindex" in body
    assert "DRAFT" in en and "BORRADOR" in es
    assert len(man["figures"]) >= 30
    assert all(f["source"].startswith("~/workspace/sentinel-live-deploy/")
               and f["line"] >= 1 for f in man["figures"])


def test_generator_fails_closed_without_records(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    out = tmp_path / "out"
    r = _run(out, records=empty)
    assert r.returncode != 0
    assert not out.exists() or not list(out.iterdir())


def test_banned_claim_language_absent(tmp_path):
    assert _run(tmp_path).returncode == 0
    for name in ("self-audit-summary.en.draft.html",
                 "self-audit-summary.es.draft.html"):
        low = (tmp_path / name).read_text("utf-8").lower()
        for word in ("insured", "bonded", "testimonial"):
            assert word not in low


def test_draft_is_not_a_site_surface():
    app_src = (SRC / "app.py").read_text("utf-8")
    assert "self-audit-summary" not in app_src
    assert "self_audit" not in app_src
    assert not (SRC / "templates" / "self_audit_summary.html").exists()
    assert not (SRC / "templates" / "self-audit-summary.en.draft.html").exists()
