"""One v3 signing request per process. The operator owns argv, cwd and environment."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time

from . import project, project_gate
from .project_mr import validate_claim
from .receive import signed_grant


def request(stream):
    raw = stream.read(513)
    if len(raw) > 512:
        raise ValueError("Oversize request")
    match = re.fullmatch(rb'\s*\{\s*"review"\s*:\s*"([a-f0-9]{64})"\s*\}\s*', raw)
    if not match:
        raise ValueError("Expected one review")
    return match[1].decode("ascii")


def issue(repo, folder, protected, key, review, renew_expired=False):
    config = protected / "config.json"
    grants = protected / "grants"
    public = protected / "public.pem"
    settings = json.loads(config.read_bytes())
    if settings["review"] != review or not re.fullmatch("[1-9][0-9]*", settings["repository"]):
        raise ValueError("Invalid request")
    if not grants.is_dir() or grants.is_symlink():
        raise ValueError("Invalid grant store")
    with closing(sqlite3.connect(protected / "signer.sqlite", timeout=1)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS issued(review TEXT PRIMARY KEY, revision TEXT, expires REAL)")
        plan, _ = project.checked_project(folder, repo, allow_generated=True)
        rev = project_gate.revision(repo, plan)
        if plan["target"].startswith("candidate/"):
            raise ValueError("Forbidden target")

        def check(root, *, expired_ok=False):
            if (json.loads(config.read_bytes()) != settings
                    or project_gate.policy(plan, settings["repository"]) != settings
                    or project.branch(repo, plan["target"]) != rev.base
                    or (root / "public.pem").read_bytes() != public.read_bytes()):
                raise ValueError("Approval changed")
            claim = validate_claim(signed_grant(root, rev.commit), settings, rev)
            now = time.time()
            if now < claim["issued"] or (not expired_ok and now >= claim["expires"]):
                raise ValueError("Expired grant")
            return claim

        target = grants / rev.commit
        previous = db.execute("SELECT revision FROM issued WHERE review=?", (review,)).fetchone()
        renew = False
        existing = previous or any(target.with_suffix(ext).exists() for ext in (".sig", ".json"))
        if existing:
            if previous and previous[0] != rev.commit:
                raise ValueError("Revision changed")
            claim = check(protected, expired_ok=renew_expired)
            renew = renew_expired and time.time() >= claim["expires"]
            status = "EXISTING"
        if renew or not existing:
            with tempfile.TemporaryDirectory(dir=protected) as tmp:
                root = Path(tmp)
                staging = root / "grants"
                staging.mkdir()
                (root / "public.pem").write_bytes(public.read_bytes())
                project_gate.verify(repo, folder, (config, key, staging))
                claim = check(root)
                for ext in (".sig", ".json"):
                    publish = os.replace if renew else os.link
                    publish((staging / rev.commit).with_suffix(ext), target.with_suffix(ext))
                claim = check(protected)
            status = "RENEWED" if renew else "AUTHORIZED"
        db.execute("INSERT OR REPLACE INTO issued VALUES(?,?,?)", (review, rev.commit, claim["expires"]))
        db.commit()
        return dict(status=status, review=review, revision=rev.commit, expires=claim["expires"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "folder", "protected", "key"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument('--renew-expired', action='store_true')
    args = parser.parse_args()
    try:
        result = issue(**vars(args), review=request(sys.stdin.buffer))
    except Exception:
        print('{"status":"BLOCKED"}')
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
