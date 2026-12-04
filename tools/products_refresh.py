#!/usr/bin/env python3
"""Products auto-refresh — R3-11 (ESTATE ADDITIONS ROUND 3, 2026-10-31).

Nightly job (sentinel-r3-products-refresh.timer, 02:50
America/Chicago) that refreshes the two GitHub-derived headline
figures on the /products page — the PUBLIC repository count and
the total PUBLISHED releases across the public repositories —
and writes them, together with the as-of date, as one atomic
snapshot JSON in the app's data directory:

    data/products_snapshot.json

The /products handler reads the snapshot when present and valid
and falls back to the baked PRODUCTS_* literals when it is
absent or corrupt, so the page never breaks and never shows a
half-updated pair: figures and date move together or not at all
(the snapshot is written with write-temp + os.replace, and the
loader validates the whole shape before using any of it).

Definitions — EXACTLY the ones PRODUCTS-PAGE-2026-10-30 used for
the baked snapshot, so refreshed numbers mean the same thing the
page has always meant:

  * public_repos: every public repository on the account
    (the profile-README repo and the winget-pkgs fork included —
    they are public repositories; the API's user.public_repos
    field must agree with the enumerated list or the run fails).
  * total_releases: published (non-draft) releases summed over
    the per-repo /releases payloads of the public repositories,
    EXCLUDING the winget-pkgs fork — a fork of Microsoft's
    repository, not the owner's product (its releases are not
    his). The profile repo rides the sum and contributes 0.
    (On 2026-10-30 this method produced the baked 108; the
    per-repo counts are recorded in the snapshot's provenance.)

What this job deliberately does NOT refresh: the private-system
count (invisible to an unauthenticated caller — it stays the
baked aggregate, never guessed), the winget PR/package counts
(a different API surface), the curated shelf, descriptions, and
per-repo release counts on the cards (curation, not telemetry).
The snapshot carries ONLY the two figures it can prove.

Authentication: NONE by default. The job works unauthenticated
(~21 requests per run against the 60/hour anonymous budget —
one run a night). A token is used ONLY if one already exists in
the app config under a github_token / github_api_token /
gh_token key; the value is read in-process, sent as a header,
and never printed, logged, or written anywhere. No other config
value is read.

Failure discipline: any error (network, HTTP, shape, count
mismatch) leaves the previous snapshot byte-untouched, writes a
failure marker (data/products_refresh_failure.json — timestamp
+ exception class only) for the stale sweeper, prints a loud
PRODUCTS-REFRESH FAILED line to stderr (the journal), and exits
non-zero. Success removes the marker.

Stdlib only, so the system python3 runs it with no venv
(the sentinel-digest pattern).

    python3 products_refresh.py              # refresh + write
    python3 products_refresh.py --dry-run    # query + print only
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - py<3.9 fallback, mirrors app.py
    ZoneInfo = None

OWNER = "TheRealJesusTheHacker"
DEFAULT_API_BASE = "https://api.github.com"
# The winget-pkgs fork is Microsoft's repository, not the owner's
# product: counted in public_repos (it IS a public repo on the
# account) but excluded from the release sum — the exact
# treatment PRODUCTS-PAGE-2026-10-30 gave it.
RELEASE_SUM_EXCLUDE = ("winget-pkgs",)

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = APP_DIR / "data"
DEFAULT_OUT = Path(os.environ.get(
    "SENTINEL_LIVE_PRODUCTS_SNAPSHOT",
    str(DATA_DIR / "products_snapshot.json")))
FAILURE_MARKER_NAME = "products_refresh_failure.json"

CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc


def _config_token(config_path):
    """A GitHub token ONLY if one already exists in the app
    config under a github-specific key. The scan is a plain text
    match (no YAML dependency); the value is returned in-process
    and never printed or logged. Any other key — including every
    other *_token in the file — is ignored by construction."""
    try:
        text = Path(config_path).read_text(encoding="utf-8")
    except Exception:
        return ""
    m = re.search(
        r"(?m)^\s*(?:github_token|github_api_token|gh_token)"
        r"\s*:\s*\"?([^\"\s#]+)\"?\s*$", text)
    return m.group(1) if m else ""


def fetch_json(url, token="", timeout=30):
    """One GitHub API GET -> parsed JSON. Raises on any HTTP or
    transport error; the caller treats every raise as a failed
    run (old snapshot stays, marker is written)."""
    headers = {"User-Agent": "SentinelLive-ProductsRefresh/1.0 "
                             "(Sentinel Safeguard LLC)",
               "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _paged(fetch, first_url):
    """Yield every item of a ?per_page=100&page=N sequence."""
    page = 1
    while True:
        batch = fetch(first_url + ("&" if "?" in first_url else "?")
                      + "per_page=100&page=%d" % page)
        if not isinstance(batch, list):
            raise ValueError("paged endpoint returned a non-list")
        for item in batch:
            yield item
        if len(batch) < 100:
            return
        page += 1


def build_snapshot(fetch, owner=OWNER, now_utc=None):
    """Query the API (via the injected `fetch`, so tests never
    touch the network) and return the snapshot dict. Raises on
    any inconsistency — a partial or disagreeing pull must never
    become a published figure."""
    user = fetch("/users/" + owner)
    if not isinstance(user, dict) or not isinstance(
            user.get("public_repos"), int):
        raise ValueError("user payload lacks an integer public_repos")
    repos = list(_paged(fetch, "/users/" + owner + "/repos?type=public"))
    names = [str(r.get("name") or "") for r in repos
             if isinstance(r, dict)]
    if len(names) != user["public_repos"]:
        raise ValueError(
            "public repo count mismatch: user field %d, enumerated %d"
            % (user["public_repos"], len(names)))
    per_repo = {}
    total = 0
    for name in names:
        if name in RELEASE_SUM_EXCLUDE:
            per_repo[name] = None  # excluded from the sum, on record
            continue
        releases = list(_paged(
            fetch, "/repos/" + owner + "/" + name + "/releases"))
        count = sum(1 for r in releases
                    if isinstance(r, dict) and not r.get("draft"))
        per_repo[name] = count
        total += count
    now_utc = now_utc or datetime.now(timezone.utc)
    local = now_utc.astimezone(CHICAGO_TZ)
    as_of = "%s %d, %d" % (local.strftime("%B"), local.day, local.year)
    return {
        "schema": 1,
        "owner": owner,
        "as_of": as_of,
        "as_of_iso": local.date().isoformat(),
        "generated_at": now_utc.isoformat(timespec="seconds"),
        "public_repos": len(names),
        "total_releases": total,
        "provenance": {
            "method": "GitHub API: GET /users/{owner} + "
                      "/users/{owner}/repos?type=public (paginated) + "
                      "per-repo /releases (paginated), non-draft only",
            "user_public_repos_field": user["public_repos"],
            "repos_enumerated": len(names),
            "per_repo_releases": per_repo,
            "release_sum_excluded": list(RELEASE_SUM_EXCLUDE),
            "authenticated": False,  # set by main() from the real run
        },
    }


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, path)


def write_snapshot(path, snapshot):
    _atomic_write_json(path, snapshot)


def write_failure_marker(out_path, exc):
    """The stale sweeper's signal: a small JSON beside the
    snapshot naming WHEN the refresh last failed and the error's
    class (never a message that could carry a URL or a token)."""
    marker = Path(out_path).with_name(FAILURE_MARKER_NAME)
    try:
        _atomic_write_json(marker, {
            "failed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "error_class": type(exc).__name__,
            "job": "products_refresh",
        })
    except Exception:
        pass  # the loud stderr line + exit code are the primary signal
    return marker


def clear_failure_marker(out_path):
    try:
        Path(out_path).with_name(FAILURE_MARKER_NAME).unlink()
    except FileNotFoundError:
        pass
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Refresh the /products GitHub figures snapshot.")
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help="snapshot JSON path (default: %(default)s)")
    ap.add_argument("--config",
                    default=str(APP_DIR / "config.yaml"),
                    help="app config to check for an existing "
                         "github token (default: %(default)s)")
    ap.add_argument("--api-base", default=DEFAULT_API_BASE,
                    help="GitHub API base (default: %(default)s)")
    ap.add_argument("--owner", default=OWNER)
    ap.add_argument("--dry-run", action="store_true",
                    help="query and print the snapshot; write nothing")
    args = ap.parse_args(argv)

    token = _config_token(args.config)
    base = args.api_base.rstrip("/")

    def fetch(path):
        return fetch_json(base + path, token=token)

    try:
        snapshot = build_snapshot(fetch, owner=args.owner)
    except Exception as exc:
        print("PRODUCTS-REFRESH FAILED: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        if not args.dry_run:
            write_failure_marker(args.out, exc)
        return 1
    snapshot["provenance"]["authenticated"] = bool(token)
    if args.dry_run:
        print(json.dumps(snapshot, indent=1, sort_keys=True))
        print("products-refresh: dry-run — nothing written "
              "(auth=%s)" % ("config-token" if token else "none"),
              file=sys.stderr)
        return 0
    write_snapshot(args.out, snapshot)
    clear_failure_marker(args.out)
    print("products-refresh: ok public_repos=%d total_releases=%d "
          "as_of=%s auth=%s -> %s"
          % (snapshot["public_repos"], snapshot["total_releases"],
             snapshot["as_of"], "config-token" if token else "none",
             args.out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
