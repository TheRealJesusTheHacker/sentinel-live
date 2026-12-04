#!/usr/bin/env python3
"""Publish Sentinel Command price-book figures to the site.

REMAINDERS-2026-11-01 (Lane Prices): the deliberate,
owner-triggered publish step between Sentinel Command and
Sentinel Live. It consumes a Command price-book export (the
exportpricebook action's payload: {schema: 1, generated_at,
items: [{name, description, rateCents, unit, active}]}) and
writes the site's data/prices.json in the shape app.py's
_load_published_prices() validates:

    {"schema": 1, "generated_at": ..., "items": [
        {"name": ..., "rateCents": ..., "unit": ...,
         "active": True}, ...]}

B3-2026-11-02 (lane h, #49): the canonical service set is
DERIVED from the Command export itself (the export's
name-keyed "lines" map when present, else its full items
list) -- there is no hardcoded service list in this tool any
more. The derived set is cross-checked against the site
page's own service list (app.py PRICES_SERVICES, parsed, not
imported): ANY disagreement fails LOUDLY (exit 2, nothing
written) instead of silently dropping or inventing a line.
Only derived services with an active item and rateCents > 0
carry a figure into the published file. rateCents 0 / missing
and inactive items are "no figure".

Usage:
    python3 tools/publish_prices.py <export.json> [--dry-run]

The destination defaults to <app dir>/data/prices.json, where
the app dir is this tool's parent directory's parent (the repo
/ box tree this file lives in). SL_PRICES_PATH overrides the
destination (tests use it to point at scratch). Before an
existing published file is replaced, it is copied to
prices.json.bak-<timestamp> beside it. The write itself is
atomic: a temp file in the same directory, then rename.
--dry-run prints the same summary and writes nothing (no new
file, no backup, no replacement).
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# B3-2026-11-02 (lane h, #49): NO hardcoded canonical list.
# The set is derived per-run from the Command export (see
# _derived_services) and cross-checked against the page list
# parsed from app.py (see _page_services). The historical
# hardcoded list this replaces is preserved in the lane-h
# evidence copy of the pristine tool.


def _page_services():
    """The /prices page's own service names, parsed from
    app.py's PRICES_SERVICES literal (ast only -- app.py is
    never imported by this tool)."""
    import ast
    app_py = Path(__file__).resolve().parent.parent / "app.py"
    tree = ast.parse(app_py.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "PRICES_SERVICES"
                for t in node.targets):
            return [str(elt.elts[0].value) for elt in node.value.elts]
    raise ValueError("PRICES_SERVICES not found in app.py")


def _derived_services(export):
    """The canonical set FROM THE EXPORT: the name-keyed
    'lines' map of a current Command export when present,
    else every name in the export's items list (all rows --
    active or not, figured or not: the book is the truth)."""
    lines = export.get("lines")
    if isinstance(lines, dict) and lines:
        return list(lines.keys())
    names = []
    for item in export.get("items") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            if item["name"] not in names:
                names.append(item["name"])
    return names


def _fail(message):
    print(f"error: {message}", file=sys.stderr)
    return 2


def _figures_by_name(items, canonical):
    """Validated export/publication items -> {name: (rateCents,
    unit)} for figured entries only, plus a list of warnings.
    Callers validate the envelope first; per-item shape errors
    in an EXPORT are fatal here only for canonical names — an
    unparseable unknown item is warned about and ignored like
    any other unknown name."""
    figures = {}
    warnings = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(
                item.get("name"), str):
            warnings.append("ignored an item with no valid name")
            continue
        name = item["name"]
        if name not in canonical:
            warnings.append(f"unknown service name ignored: {name!r}")
            continue
        if not item.get("active"):
            continue
        rate = item.get("rateCents")
        if rate is None:
            continue
        if isinstance(rate, bool) or not isinstance(rate, int) \
                or rate < 0:
            raise ValueError(
                f"item {name!r} has a malformed rateCents: {rate!r}")
        if rate > 0:
            unit = item.get("unit")
            figures[name] = (rate, unit if isinstance(unit, str)
                             else "")
    return figures, warnings


def _current_figures(path):
    """Figures in the currently published file, or {} when it
    is absent or malformed (the site treats a malformed file
    as absent too, so the summary mirrors the site)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict) or data.get("schema") != 1 \
            or not isinstance(data.get("items"), list):
        return {}
    try:
        figures, _ = _figures_by_name(data["items"],
                                      _page_services())
    except Exception:
        return {}
    return figures


def _fmt(rate, unit):
    dollars, cents = divmod(int(rate), 100)
    money = f"${dollars:,}.{cents:02d}" if cents else f"${dollars:,}"
    text = f"Starting at {money}"
    unit = str(unit or "").strip()
    if unit and unit != "flat":
        text += f" / {unit}"
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Publish Command price-book figures to "
                    "the site's data/prices.json.")
    parser.add_argument("export_json",
                        help="path to a Command exportpricebook "
                             "export JSON file")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the summary and write nothing")
    args = parser.parse_args(argv)

    export_path = Path(args.export_json)
    try:
        export = json.loads(export_path.read_text(encoding="utf-8"))
    except Exception as e:
        return _fail(f"cannot read export {export_path}: {e}")
    if not isinstance(export, dict):
        return _fail("export must be a JSON object")
    if export.get("schema") != 1:
        return _fail(
            f"export schema must be 1, got {export.get('schema')!r}")
    if not isinstance(export.get("items"), list):
        return _fail("export items must be a list")
    # B3-2026-11-02 (lane h, #49): derive the canonical set
    # from the export and cross-check it against the page.
    # Disagreement is LOUD and fatal -- never a silent drop.
    try:
        canonical = _derived_services(export)
        page = _page_services()
    except Exception as e:
        return _fail(f"cannot derive service sets: {e}")
    if set(canonical) != set(page):
        only_export = sorted(set(canonical) - set(page))
        only_page = sorted(set(page) - set(canonical))
        return _fail(
            "price-book export and /prices page DISAGREE on the "
            f"service set -- in export only: {only_export}; "
            f"on page only: {only_page}. Refusing to publish: "
            "reconcile the Command price book with the page "
            "instead of silently dropping a line.")
    try:
        new_figures, warnings = _figures_by_name(export["items"],
                                                 canonical)
    except ValueError as e:
        return _fail(str(e))
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)

    if os.environ.get("SL_PRICES_PATH"):
        dest = Path(os.environ["SL_PRICES_PATH"])
    else:
        dest = Path(__file__).resolve().parent.parent / "data" \
            / "prices.json"
    old_figures = _current_figures(dest) if dest.exists() else {}

    gained, changed, lost, kept = [], [], [], []
    for name in canonical:
        old, new = old_figures.get(name), new_figures.get(name)
        if new and not old:
            gained.append(name)
        elif new and old and new != old:
            changed.append(name)
        elif old and not new:
            lost.append(name)
        elif new and old:
            kept.append(name)

    print(f"Publish prices -> {dest}"
          + (" (dry run — nothing written)" if args.dry_run else ""))
    print(f"  figures in export: {len(new_figures)}; "
          f"currently published: {len(old_figures)}")
    for name in gained:
        print(f"  GAIN   {name}: {_fmt(*new_figures[name])}")
    for name in changed:
        print(f"  CHANGE {name}: {_fmt(*old_figures[name])} -> "
              f"{_fmt(*new_figures[name])}")
    for name in lost:
        print(f"  LOSE   {name}: {_fmt(*old_figures[name])} -> "
              f"By assessment")
    for name in kept:
        print(f"  KEEP   {name}: {_fmt(*new_figures[name])}")
    remaining = [n for n in canonical
                 if n not in new_figures]
    print(f"  By assessment after publish: {len(remaining)} of "
          f"{len(canonical)} services")
    for name in remaining:
        if name not in lost:
            print(f"    - {name}")

    if args.dry_run:
        return 0

    payload = {
        "schema": 1,
        "generated_at": export.get("generated_at"),
        "items": [
            {"name": name, "rateCents": new_figures[name][0],
             "unit": new_figures[name][1], "active": True}
            for name in canonical if name in new_figures
        ],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        backup = dest.with_name(dest.name + f".bak-{stamp}")
        shutil.copy2(dest, backup)
        print(f"  previous published file backed up to {backup}")
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dest.parent), prefix=dest.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, sort_keys=False)
            fh.write("\n")
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    print(f"  wrote {dest} ({len(payload['items'])} figured "
          f"item(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
