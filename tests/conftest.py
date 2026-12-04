"""Suite-wide sandbox guard: the app's ``static`` tree is never
byte-copied into per-test sandboxes (DISK-HYGIENE-2026-11-28).

Why: nearly every battery in this suite loads the app from a scratch
copy of the repo (the ``_load_app`` patterns copy ``templates`` and
``static`` into a ``tmp_path_factory`` sandbox, and those sandboxes
live for the whole pytest session). The repo's own ``static`` is
~2 MB, but on-box runs execute against production-bytes trees whose
``static`` carries the ~10 GB downloads shelf. On 2026-11-25 a single
on-box suite run filled the server disk to 100% by byte-copying that
shelf into dozens of simultaneous sandboxes (the sl-adminhash*
trees alone peaked at ~35 GB).

What: ``shutil.copytree`` is wrapped so that copying THIS repo's
``static`` directory hardlinks its files instead of copying bytes
(``os.link`` per file, falling back to a real copy when linking is
impossible, e.g. cross-device). The sandbox sees identical contents
-- every read behaves exactly as before -- but consumes no
additional disk blocks, and pytest's retained basetemps stop being
a disk risk. The app treats ``static`` as read-only bundled
resources; a file a test creates fresh inside its sandbox static is
an ordinary new file and stays sandbox-local. Only an in-place
rewrite of an existing static file would write through a hardlink;
no battery does that, and the full suite proves it.

Escape hatch: SENTINEL_TEST_STATIC_COPY=real restores plain byte
copies (slow and disk-hungry -- for debugging this guard only).
"""
import os
import shutil
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_STATIC_DIR = _REPO_ROOT / "static"
_MODE = os.environ.get("SENTINEL_TEST_STATIC_COPY", "link").lower()

_real_copytree = shutil.copytree


def _link_or_copy(src, dst, *, follow_symlinks=True):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst, follow_symlinks=follow_symlinks)


def _guarded_copytree(src, dst, *args, **kwargs):
    if _MODE != "real" and len(args) < 3 and "copy_function" not in kwargs:
        try:
            is_static = Path(src).resolve() == _STATIC_DIR.resolve()
        except OSError:
            is_static = False
        if is_static:
            kwargs["copy_function"] = _link_or_copy
    return _real_copytree(src, dst, *args, **kwargs)


shutil.copytree = _guarded_copytree
