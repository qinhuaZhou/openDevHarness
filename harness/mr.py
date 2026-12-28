"""Prepare a candidate on an existing project and optionally request GitLab review."""
import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import quote, urlencode, urlsplit

from .__main__ import candidate_inputs, EXAMPLE
from .gate import check
from .quality import digest, snapshot
from .receive import issue
from .scratch import demo_directory


def git(repo, *args, data=None, dates=None, raw=False):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")
           and k not in ("SONAR_TOKEN", "GITLAB_TOKEN")}
    if dates:
        env.update(GIT_AUTHOR_DATE=dates, GIT_COMMITTER_DATE=dates)
    output = subprocess.run(["git", "--no-replace-objects", "-c", "user.name=OpenDevHarness",
                           "-c", "user.email=harness@example.invalid", *args], cwd=repo,
                            input=data, capture_output=True, check=True, timeout=60, env=env).stdout
    return output if raw else output.strip()


@contextmanager
def prepare(repo, target, data):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]*", target) or target.startswith("candidate/"):
        raise ValueError("Invalid target branch")
    target_ref = "refs/heads/" + target
    git(repo, "check-ref-format", target_ref)
    base = git(repo, "show-ref", "--verify", "--hash", target_ref).decode()
    branch = "candidate/" + digest(base.encode() + data)[:24]
    ref = "refs/heads/" + branch
    with demo_directory() as tmp:
        path = Path(tmp).resolve() / "work"
        git(repo, "worktree", "add", "--no-checkout", "-b", branch, str(path), base)
        owned = base
        try:
            # Populate only the index. Never follow a project symlink or run checkout filters.
            git(path, "read-tree", base)
            blob = git(path, "hash-object", "-w", "--stdin", data=data).decode()
            git(path, "update-index", "--add", "--cacheinfo", "100644", blob, "solution.py")
            tree = git(path, "write-tree").decode()
            stamp = git(path, "show", "-s", "--format=%cI", base).decode()
            commit = git(path, "commit-tree", tree, "-p", base, "-m", "Validate " + branch,
                         dates=stamp).decode()
            git(path, "update-ref", ref, commit, base)
            owned = commit
            revision, stored = snapshot(path, ref, base, project=True)
            if stored != data or revision.commit != commit:
                raise ValueError("Candidate changed")
            yield path, revision
        finally:
            git(repo, "worktree", "remove", "--force", str(path))
            git(repo, "update-ref", "-d", ref, owned)


def validate_server(server):
    url = urlsplit(server)
    if (url.scheme != "https" or not url.hostname or url.username is not None or url.fragment
            or url.query or url.port == 0 or re.search(r"[\s\\\x00-\x1f]", server)):
        raise ValueError("Expected GitLab HTTPS URL")
    return url


def origin(repo):
    remote = git(repo, "remote", "get-url", "--push", "--all", "origin").decode()
    if re.search(r"[\s\\\x00-\x1f]", remote):
        raise ValueError("Expected a single SSH remote")
    if remote.startswith("ssh://"):
        url = urlsplit(remote)
        if (not url.hostname or url.password is not None or url.port == 0 or url.fragment
                or url.query or not url.path.strip("/")):
            raise ValueError("Invalid SSH remote")
    elif not re.fullmatch(r"git@[^/:]+:.+", remote):
        raise ValueError("Expected SSH remote")
    return remote


class GitLab:
    def __init__(self, server, project, token):
        if not token or not token.isprintable() or type(project) is not int or project <= 0:
            raise ValueError("Expected GitLab project ID and token")
        self.url = validate_server(server)
        self.project = project
        self.token = token

    def request(self, endpoint, payload=None, missing=False):
        conn = http.client.HTTPSConnection(self.url.hostname, self.url.port, timeout=20)
        path = self.url.path.rstrip("/") + f"/api/v4/projects/{self.project}" + endpoint
        try:
            conn.request("GET" if payload is None else "POST", path,
                         None if payload is None else json.dumps(payload).encode(),
                         {"PRIVATE-TOKEN": self.token, "Content-Type": "application/json"})
            response = conn.getresponse()
            if missing and response.status == 404:
                return None
            if response.status not in (200, 201):
                raise ValueError(f"GitLab HTTP {response.status}")
            data = response.read(2**20 + 1)
            if len(data) > 2**20:
                raise ValueError("Oversized GitLab response")
            return json.loads(data)
        finally:
            conn.close()

    def head(self, name):
        row = self.request("/repository/branches/" + quote(name, safe=""), missing=True)
        if row is None:
            return None
        if (row["name"] != name or not isinstance(row["commit"]["id"], str)
                or not re.fullmatch("[a-f0-9]+", row["commit"]["id"])):
            raise ValueError("GitLab returned wrong branch")
        return row["commit"]["id"]

    def review(self, source, target, commit, before_create=None):
        pair = dict(source_branch=source, target_branch=target)
        def find():
            rows = self.request("/merge_requests?" + urlencode(dict(pair, state="opened", scope="all")))
            if not isinstance(rows, list) or len(rows) > 1:
                raise ValueError("Ambiguous merge requests")
            return rows[0] if rows else None

        row = find()
        if row is None:
            if before_create:
                before_create()
            try:
                row = self.request("/merge_requests", dict(pair, title="Review " + source))
            except (OSError, http.client.HTTPException, ValueError):
                row = find()
                if row is None:
                    raise
        expected = dict(pair, source_project_id=self.project, target_project_id=self.project,
                        state="opened", sha=commit)
        if (any(row[k] != v for k, v in expected.items())
                or type(row["iid"]) is not int or row["iid"] <= 0):
            raise ValueError("Unexpected merge request")
        return row["iid"]


def submit(repo, path, revision, target, api, key, grants, suite, data):
    def authorize():
        if check(data.decode(), suite)[0] != "PASS":
            raise ValueError("Candidate failed Docker acceptance")
        return issue(path, revision.ref, revision.base, str(api.project), key, grants,
                     target_ref="refs/heads/" + target, expected=(revision.commit, digest(data)))
    return publish_review(repo, revision, target, api, authorize)


def publish_review(repo, revision, target, api, authorize, *, expected_remote=None):
    project = api.request("")
    remote = origin(repo)
    if (project["id"] != api.project or remote != project["ssh_url_to_repo"]
            or not remote.startswith(("git@", "ssh://"))
            or (expected_remote is not None and remote != expected_remote)):
        raise ValueError("Expected a single GitLab project SSH push URL")
    if api.head(target) != revision.base:
        raise ValueError("Local target is stale")
    source = revision.ref.removeprefix("refs/heads/")
    current = api.head(source)
    if current not in (None, revision.commit):
        raise ValueError("Feature branch already differs")
    claim = authorize()
    if not claim["issued"] <= time.time() < claim["expires"]:
        raise ValueError("Expired grant")
    if current is None:
        try:
            git(repo, "push", "--atomic", "--no-follow-tags", "--recurse-submodules=no",
                "--force-with-lease=" + revision.ref + ":", "--", remote,
                revision.commit + ":" + revision.ref)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            if api.head(source) != revision.commit:
                raise
    if api.head(source) != revision.commit or api.head(target) != revision.base:
        raise ValueError("Branch changed before review")
    if time.time() >= claim["expires"]:
        raise ValueError("Expired grant before review")
    def before_create():
        if api.head(source) != revision.commit or api.head(target) != revision.base or authorize() != claim:
            raise ValueError("Authorization or branch changed before MR")
    options = {"before_create": before_create} if expected_remote is not None else {}
    iid = api.review(source, target, revision.commit, **options)
    if api.head(source) != revision.commit or api.head(target) != revision.base:
        raise ValueError("Branch changed during review creation. Check the existing MR.")
    if expected_remote is not None and authorize() != claim:
        raise ValueError("Authorization changed. Check the existing MR.")
    return iid


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--target", default="main")
    p.add_argument("--case", type=Path, default=EXAMPLE)
    p.add_argument("--submit", action="store_true")
    p.add_argument("--server")
    p.add_argument("--project", type=int)
    for name in ("token-file", "key", "grants"):
        p.add_argument("--" + name, type=Path)
    args = p.parse_args()
    if args.submit and not all((args.server, args.project, args.token_file, args.key, args.grants)):
        p.error("--submit requires --server --project --token-file --key --grants")
    try:
        data, suite, _ = candidate_inputs(args.folder, args.case)
        with prepare(args.repo, args.target, data) as (path, revision):
            result = dict(status="PREVIEW", target=args.target, **vars(revision))
            if args.submit:
                api = GitLab(args.server, args.project, args.token_file.read_text().strip())
                iid = submit(args.repo, path, revision, args.target, api, args.key.resolve(),
                             args.grants.resolve(), suite, data)
                result.update(status="OPENED", iid=iid)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError,
            http.client.HTTPException) as error:
        print("MR failed:", str(error) if type(error) is ValueError else type(error).__name__,
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
