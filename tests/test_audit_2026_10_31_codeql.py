"""AUDIT-2026-10-31 CodeQL dispositions (alerts #4, #5, #6, #7).

#4/#5 py/path-injection (app.py): the news slug -> filesystem path
seam. _news_item_path now enforces the slug charset ITSELF
([a-z0-9][a-z0-9-]*, <=80) before building any path, in addition to
the caller gates and the resolve+containment proof. These tests call
the seam directly with traversal-shaped slugs — the rehearsal of the
alert's data flow — and prove no path outside the news store can be
produced.

#6 js/xss-through-dom (static/js/admin.js): the admin table is built
with DOM APIs/textContent and the export URL with encodeURIComponent;
the file must contain no innerHTML sink at all.

#7 is pinned by the existing weather tests in
test_new_features_2026_10_27.py, whose fake transport now dispatches
on the parsed URL (exact hostname / final path segment).
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    shutil.copytree(SRC / "templates", tmp / "templates")
    shutil.copytree(SRC / "static", tmp / "static")
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n",
                                     encoding="utf-8")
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


BAD_SLUGS = ["../secret", "..\\secret", "a/b", "a\\b", ".hidden",
             "a.b", "a_b", "Abc", "-lead", "", "x" * 81,
             "..%2fsecret", "a//b", "a b", "éclair"]


def test_news_item_path_rejects_traversal_slugs_directly(tmp_path):
    mod = _load_app(tmp_path, "app_audit31_path")
    for slug in BAD_SLUGS:
        with pytest.raises(HTTPException) as ei:
            mod._news_item_path(slug)
        assert ei.value.status_code == 400, slug


def test_news_item_path_good_slug_stays_inside_store(tmp_path):
    mod = _load_app(tmp_path, "app_audit31_path_ok")
    p = mod._news_item_path("kc-alert-2026-10-31")
    assert p.name == "kc-alert-2026-10-31.json"
    assert p.parent == mod._NEWS_DIR.resolve()


def test_admin_js_has_no_innerhtml_sink():
    js = (SRC / "static" / "js" / "admin.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js
    assert "textContent" in js
    assert "encodeURIComponent" in js
    assert "esc(" not in js
