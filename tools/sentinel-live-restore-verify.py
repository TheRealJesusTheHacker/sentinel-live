#!/usr/bin/env python3
"""Sentinel Live (site) — monthly backup RESTORE VERIFICATION.

Expansion item 17 (2026-11-03): replicates the Sentinel Command
pattern (tools/b4b_restore_verify.py + sentinel-command-restore-
verify.timer) for the site chain (/var/backups/sentinel-live).

Proves the REAL site backup chain restorable from the chain's own
pre-encryption stage artifact — never from the encrypted archive
(the age private key is owner-held; this job never touches it and
never decrypts anything).

Inputs
------
The nightly backup (sentinel-live-backup.sh) shreds its plaintext,
so a RETAIN-STAGE step (added 2026-11-03, mirroring Command's B4
step) snapshots the verified pre-encryption archive — the exact
bytes about to be age-encrypted, MANIFEST.json already embedded —
to:

    /var/backups/sentinel-live/stage-retained/sl-stage-latest.tar.gz
    (+ sl-stage-latest.json sidecar naming the source .age archive)

That directory is 0700 root:root inside the 0700 backups dir and
the snapshot is 0600: the same protected class as the backups
themselves, because the snapshot is PLAINTEXT site data. Only the
latest snapshot is kept (fixed name, atomic replace).

What a run does
---------------
1. Verifies the newest .age archive's sha256 against its .sha256
   sidecar (line 1), and that the sidecar's line 2 (the plaintext
   hash recorded before encryption) equals the retained stage's
   recorded plain_sha256 when the sidecar names the same archive
   the stage sidecar names — tying the retained stage to the real
   encrypted chain.
2. Extracts the stage snapshot into a fresh scratch dir (under the
   backups dir, shredded + removed on exit).
3. Content census: archive entries counted; config.yaml present;
   data/sentinel-live.db present; site/ tree present and non-empty
   (file count recorded).
4. Verifies the extracted DB's sha256 equals the MANIFEST.json
   db_sha256 embedded by the chain itself.
5. PRAGMA integrity_check on the extracted DB copy == "ok".
6. Row-count census: every table in the manifest exists in the
   extracted DB with exactly the manifest's count.
7. Writes the verdict JSON on EVERY run, pass or fail
   (/var/lib/sentinel-status/live-restore-verification.json).

Exit code: 0 on pass, 1 on any failure (verdict still written).
Stdlib only.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time

CHAIN_DIR = "/var/backups/sentinel-live"
DEFAULT_STAGE = os.path.join(CHAIN_DIR, "stage-retained",
                             "sl-stage-latest.tar.gz")
DEFAULT_VERDICT = "/var/lib/sentinel-status/live-restore-verification.json"
DB_REL = "data/sentinel-live.db"


def _atomic_write_json(path, doc, mode=0o640):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".rv-", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, sort_keys=True)
            f.write("\n")
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_chain(verdict):
    """Verify newest .age vs its sidecar; tie stage to chain."""
    ages = sorted(glob.glob(os.path.join(CHAIN_DIR, "sl-*.tar.gz.age")))
    if not ages:
        verdict["reason"] = "no .age archive found in %s" % CHAIN_DIR
        return False
    newest = ages[-1]
    verdict["chain_archive"] = os.path.basename(newest)
    side = newest + ".sha256"
    if not os.path.isfile(side):
        verdict["reason"] = "sidecar missing for %s" % newest
        return False
    lines = open(side, encoding="utf-8").read().splitlines()
    cipher_want = lines[0].split()[0] if lines else ""
    verdict["cipher_sha256_ok"] = (_sha256_file(newest) == cipher_want)
    if not verdict["cipher_sha256_ok"]:
        verdict["reason"] = "newest .age sha256 does not match sidecar"
        return False
    if len(lines) > 1:
        plain_recorded = lines[1].split()[0]
        # Tie only when the stage was retained from this same archive.
        if verdict.get("archive") == os.path.basename(newest):
            verdict["stage_ties_to_chain"] = (
                verdict.get("stage_plain_sha256") == plain_recorded)
            if not verdict["stage_ties_to_chain"]:
                verdict["reason"] = (
                    "retained stage plain_sha256 does not match the "
                    "chain sidecar's recorded plaintext hash")
                return False
    return True


def run_verification(stage, verdict_out):
    verdict = {"status": "fail", "at": int(time.time()),
               "job": "sentinel-live-restore-verify",
               "stage_file": stage, "archive": None,
               "chain_archive": None, "cipher_sha256_ok": None,
               "stage_ties_to_chain": None, "db_sha256_ok": None,
               "integrity_check": None, "census": None,
               "content": None, "reason": None}
    scratch = None
    try:
        if not os.path.isfile(stage):
            verdict["reason"] = (
                "stage snapshot %s is missing — the backup chain's "
                "RETAIN-STAGE step has not produced one" % stage)
            return verdict
        sidecar = os.path.join(os.path.dirname(stage),
                               "sl-stage-latest.json")
        if os.path.isfile(sidecar):
            try:
                meta = json.load(open(sidecar, encoding="utf-8"))
                verdict["archive"] = meta.get("source_archive")
                verdict["stage_retained_at"] = meta.get("retained_at")
                verdict["stage_plain_sha256"] = meta.get("plain_sha256")
            except Exception:
                pass
        if not _check_chain(verdict):
            return verdict
        scratch = tempfile.mkdtemp(prefix=".restore-verify-",
                                   dir=CHAIN_DIR)
        try:
            with tarfile.open(stage, "r:gz") as tf:
                names = tf.getnames()
                tf.extractall(scratch, filter="data")
        except Exception as e:
            verdict["reason"] = "stage snapshot could not be opened: " \
                                "%s: %s" % (type(e).__name__, e)
            return verdict
        files = [n for n in names if not n.endswith("/")]
        site_files = [n for n in files if n.startswith("site/")]
        verdict["content"] = {
            "entries": len(names), "files": len(files),
            "site_files": len(site_files),
            "has_config_yaml": "config.yaml" in names,
            "has_db": DB_REL in names,
            "has_manifest": "MANIFEST.json" in names}
        for want, label in (("config.yaml", "config.yaml"),
                            (DB_REL, "site database"),
                            ("MANIFEST.json", "MANIFEST.json")):
            if want not in names:
                verdict["reason"] = "stage snapshot is missing %s" % label
                return verdict
        if not site_files:
            verdict["reason"] = "stage snapshot has an empty site/ tree"
            return verdict
        db_path = os.path.join(scratch, DB_REL)
        manifest = json.load(open(os.path.join(scratch, "MANIFEST.json"),
                                  encoding="utf-8"))
        actual_sha = _sha256_file(db_path)
        verdict["db_sha256_ok"] = (actual_sha == manifest.get("db_sha256"))
        if not verdict["db_sha256_ok"]:
            verdict["reason"] = (
                "extracted DB sha256 %s does not match the manifest's "
                "db_sha256 %s" % (actual_sha, manifest.get("db_sha256")))
            return verdict
        con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
        try:
            ic = con.execute("PRAGMA integrity_check").fetchone()
            verdict["integrity_check"] = ic[0] if ic else None
            if verdict["integrity_check"] != "ok":
                verdict["reason"] = (
                    "integrity_check answered %r, not 'ok'"
                    % verdict["integrity_check"])
                return verdict
            tables = manifest.get("tables") or {}
            mismatches = {}
            for t, want in sorted(tables.items()):
                try:
                    got = con.execute(
                        'SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
                except sqlite3.Error as e:
                    mismatches[t] = {"manifest": want,
                                     "restored": "error: %s" % e}
                    continue
                if int(got) != int(want):
                    mismatches[t] = {"manifest": int(want),
                                     "restored": int(got)}
            verdict["census"] = {"tables_compared": len(tables),
                                 "mismatches": mismatches}
            if mismatches:
                verdict["reason"] = (
                    "row-count census mismatch on %d table(s): %s"
                    % (len(mismatches), ", ".join(sorted(mismatches))))
                return verdict
        finally:
            con.close()
        verdict["status"] = "pass"
        verdict["reason"] = None
        return verdict
    except Exception as e:
        verdict["reason"] = "verification job error: %s: %s" \
                            % (type(e).__name__, e)
        return verdict
    finally:
        if scratch and os.path.isdir(scratch):
            for base, _dirs, fnames in os.walk(scratch):
                for name in fnames:
                    p = os.path.join(base, name)
                    try:
                        subprocess.run(["shred", "-u", p],
                                       capture_output=True, timeout=30)
                    except Exception:
                        try:
                            os.unlink(p)
                        except OSError:
                            pass
            shutil.rmtree(scratch, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stage", default=os.environ.get(
        "RESTORE_VERIFY_STAGE", DEFAULT_STAGE))
    ap.add_argument("--verdict-out", default=os.environ.get(
        "RESTORE_VERIFY_VERDICT_OUT", DEFAULT_VERDICT))
    args = ap.parse_args(argv)
    verdict = run_verification(args.stage, args.verdict_out)
    verdict["verdict_version"] = 1
    _atomic_write_json(args.verdict_out, verdict)
    if verdict["status"] == "pass":
        print("live-restore-verify: PASS — %s chain-verified, stage "
              "extracted (%s files, %s site files), DB integrity ok, "
              "census matched (%s tables); verdict %s"
              % (verdict.get("chain_archive"),
                 (verdict.get("content") or {}).get("files"),
                 (verdict.get("content") or {}).get("site_files"),
                 (verdict.get("census") or {}).get("tables_compared"),
                 args.verdict_out))
        return 0
    print("live-restore-verify: FAIL — %s (verdict written to %s)"
          % (verdict.get("reason"), args.verdict_out))
    return 1


if __name__ == "__main__":
    sys.exit(main())
