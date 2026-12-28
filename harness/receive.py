"""Local T05 prototype. The receiver reads grants only from a trusted directory."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from .quality import TTL, Verifier
from .scanners import LocalScanners


def openssl(*args, data=b""):
    exe = shutil.which("openssl")
    if not exe and os.name == "nt":
        exe = str(Path(os.environ["ProgramFiles"]) / "Git/mingw64/bin/openssl.exe")
    return subprocess.run([exe or "openssl", *args], input=data, capture_output=True,
                          check=True, timeout=10).stdout


def issue(worktree, ref, base, repository, private_key, grants, *, target_ref=None, expected=None):
    """Trusted signer only. Never accept a client-supplied report."""
    if not re.fullmatch(r"refs/heads/candidate/[a-zA-Z0-9_-]+", ref):
        raise ValueError("Forbidden branch")
    receipt = Verifier(LocalScanners()).verify(worktree, ref, base, project=target_ref is not None)
    target = receipt.target
    if expected is not None and (target.commit, target.candidate) != expected:
        raise ValueError("Verified candidate changed")
    claim = dict(version=1, repository=repository, ref=ref, old=base, new=target.commit,
                 tree=target.tree, suite=target.suite, policy=target.policy,
                 issued=receipt.issued, expires=receipt.expires, nonce=receipt.identifier)
    if target_ref is not None:
        claim.update(version=2, old="0"*len(base), base=base, target_ref=target_ref)
    return sign_claim(claim, private_key, grants)


def sign_claim(claim, private_key, grants):
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", claim["new"]):
        raise ValueError("Invalid commit")
    body = json.dumps(claim, sort_keys=True, allow_nan=False).encode()
    signature = openssl("dgst", "-sha256", "-sign", private_key, data=body)
    path = grants / claim["new"]
    path.with_suffix(".sig").write_bytes(signature)
    path.with_suffix(".json").write_bytes(body)
    return claim


def reconcile(repo, claim):
    """Read the trusted bare repository after an ambiguous transport failure."""
    result = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)",
                             claim["ref"]], cwd=repo, capture_output=True, check=True, timeout=10)
    refs = dict(line.split() for line in result.stdout.decode().splitlines())
    current = refs.get(claim["ref"], "0" * len(claim["new"]))
    if current == claim["new"]:
        return "DELIVERED"
    if current == claim["old"]:
        return "UNCONFIRMED"
    return "CONFLICT"


def signed_grant(directory, new, *, archive=None):
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", new):
        raise ValueError("Invalid commit")
    path = directory / "grants" / new
    body = path.with_suffix(".json").read_bytes()
    signature = path.with_suffix(".sig").read_bytes()
    openssl("dgst", "-sha256", "-verify", directory / "public.pem",
            "-signature", path.with_suffix(".sig"), data=body)
    if path.with_suffix(".sig").read_bytes() != signature:
        raise ValueError("Grant signature changed")
    if archive is not None:
        archive[new] = (body, signature)
    return json.loads(body)


def consumed_grant(directory, revision):
    """Audit the grant used at receive time, even if a newer grant now exists."""
    uri = (directory / "used.sqlite").resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=3)
    try:
        row = db.execute("""SELECT u.nonce, r.accepted, r.body, r.signature
                            FROM used AS u JOIN receipts AS r ON u.nonce=r.nonce
                            WHERE u.revision=? ORDER BY r.accepted DESC, r.rowid DESC LIMIT 1""",
                         (revision,)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError("No matching receiver consumption record")
    nonce, accepted, body, signature = row
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(signature)
        openssl("dgst", "-sha256", "-verify", directory / "public.pem", "-signature", tmp, data=body)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    claim = json.loads(body)
    if (claim["new"] != revision or claim["nonce"] != nonce or claim["version"] != 3
            or not claim["issued"] <= accepted < claim["expires"]):
        raise ValueError("Invalid consumption record")
    return claim


def check_update(repo, directory, config, line, archive=None):
    old, new, ref = line.split()
    if (not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", new)
            or not re.fullmatch(r"[0-9a-f]+", old) or len(old) != len(new)
            or int(new, 16) == 0 or old == new
            or not re.fullmatch(r"refs/heads/candidate/[a-zA-Z0-9_-]+", ref)):
        raise ValueError("Forbidden update")
    claim = signed_grant(directory, new, archive=archive)
    # Keep receive-pack's quarantine environment so incoming objects are visible.
    def git(*args):
        return subprocess.run(["git", "--no-replace-objects", *args], cwd=repo,
                              capture_output=True, check=True, timeout=10).stdout

    if git("cat-file", "-t", new) != b"commit\n":
        raise ValueError("Expected commit")
    headers = git("cat-file", "commit", new).split(b"\n\n", 1)[0].splitlines()
    parents = [h[7:].decode() for h in headers if h.startswith(b"parent ")]
    tree = git("rev-parse", new + "^{tree}").decode().strip()
    expected = dict(version=1, ref=ref, old=old, new=new, tree=tree,
                    **{k: config[k] for k in ("repository", "suite", "policy")})
    if "target_ref" in config:
        target_ref = config["target_ref"]
        if int(old, 16) or not target_ref.startswith("refs/heads/"):
            raise ValueError("Expected new candidate branch")
        base = git("show-ref", "--verify", "--hash", target_ref).decode().strip()
        expected.update(version=2, target_ref=target_ref, base=base)
        if "review" in config:
            expected.update(version=3, review=config["review"], prefix=config["prefix"],
                            tree=config["tree"], base=config["base"])
            if (tree != config["tree"] or base != config["base"]
                    or ref != "refs/heads/candidate/" + config["review"][:24]):
                raise ValueError("Unexpected reviewed project")
        if parents != [base]:
            raise ValueError("Stale project base")
    elif parents != ([] if int(old, 16) == 0 else [old]):
        raise ValueError("Unexpected history")
    if any(claim[k] != v for k, v in expected.items()) or not re.fullmatch("[a-f0-9]{32}", claim["nonce"]):
        raise ValueError("Grant mismatch")
    return claim


def receive(repo, directory, lines, clock=time.time):
    config = json.loads((directory / "config.json").read_bytes())
    public_key = (directory / "public.pem").read_bytes()
    archive = {}
    claims = [check_update(repo, directory, config, line, archive) for line in lines]
    if not claims or len({c["ref"] for c in claims}) != len(claims):
        raise ValueError("Empty or duplicate update")
    db = sqlite3.connect(directory / "used.sqlite", timeout=5)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS used(nonce TEXT PRIMARY KEY, revision TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS receipts(
                nonce TEXT PRIMARY KEY, accepted REAL NOT NULL, body BLOB NOT NULL, signature BLOB NOT NULL)""")
            now = clock()
            for claim in claims:
                start, end = claim["issued"], claim["expires"]
                if not (math.isfinite(start) and math.isfinite(end) and start <= now < end <= start + TTL):
                    raise ValueError("Invalid grant lifetime")
                db.execute("INSERT INTO used VALUES (?,?)", (claim["nonce"], claim["new"]))
                if claim["version"] == 3:
                    body, signature = archive[claim["new"]]
                    db.execute("INSERT INTO receipts VALUES (?,?,?,?)",
                               (claim["nonce"], now, body, signature))
            if (json.loads((directory / "config.json").read_bytes()) != config
                    or (directory / "public.pem").read_bytes() != public_key):
                raise ValueError("Receive configuration changed")
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        receive(Path.cwd(), args.directory.resolve(), sys.stdin)
    except (OSError, sqlite3.Error, subprocess.SubprocessError, KeyError, ValueError, TypeError, OverflowError):
        print("OpenDevHarness rejected ref transaction", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
