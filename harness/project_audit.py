"""Read-only evidence check for a completed, unsquashed GitLab merge."""
import argparse
import http.client
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from . import mr, project, project_gate
from .project_mr import validate_claim
from .receive import consumed_grant


def positive(n):
    return type(n) is int and n > 0


def approvals(state, policy, author):
    pool = policy["approvers"]
    minimum = policy["minimum"]
    if (not isinstance(pool, list) or not all(positive(i) for i in pool)
            or not positive(minimum) or minimum > len(set(pool))
            or not positive(author) or not isinstance(policy["rule"], str) or not policy["rule"].strip()
            or state["approval_rules_overwritten"] is not False or not isinstance(state["rules"], list)):
        raise ValueError("Invalid approval policy")
    matches = []
    for rule in state["rules"]:
        required = rule["approvals_required"]
        if (type(required) is not int or required < 0 or rule["overridden"] is not False
                or (required and rule["approved"] is not True)):
            raise ValueError("Unsatisfied or overridden rule")
        if rule["name"] == policy["rule"]:
            matches.append(rule)
    if len(matches) != 1:
        raise ValueError("Expected one designated approval rule")
    rule = matches[0]
    if (rule["rule_type"] != "regular" or rule["approvals_required"] < minimum
            or not isinstance(rule["approved_by"], list)):
        raise ValueError("Unexpected rule requirements")
    ids = {row["id"] for row in rule["approved_by"] if row["state"] == "active"
           and positive(row["id"]) and row["id"] != author and row["id"] in pool}
    if len(ids) < rule["approvals_required"]:
        raise ValueError("Insufficient independent approvals")
    return sorted(ids)


def evidence(api, iid, rev, target, merged, rules):
    endpoint = f"/merge_requests/{iid}"
    row = api.request(endpoint)
    expected = dict(iid=iid, source_branch=rev.ref[11:], target_branch=target, state="merged",
                    source_project_id=api.project, target_project_id=api.project,
                    sha=rev.commit, merge_commit_sha=merged, squash_commit_sha=None)
    if any(row[k] != v for k, v in expected.items()):
        raise ValueError("Merge request mismatch")
    pipeline = row["head_pipeline"]
    if (pipeline["project_id"] != api.project or pipeline["sha"] != rev.commit
            or pipeline["status"] != "success" or not positive(pipeline["id"])):
        raise ValueError("Expected successful candidate pipeline")
    voters = approvals(api.request(endpoint + "/approval_state"), rules, row["author"]["id"])
    if api.head(target) != merged:
        raise ValueError("Remote target changed")
    return pipeline["id"], voters


def audit(repo, folder, protected, token_file, iid, merged):
    if not positive(iid) or not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", merged):
        raise ValueError("Expected MR IID and full merge SHA")
    paths = [protected / name for name in ("destination.json", "config.json", "approval.json")]
    raw = [p.read_bytes() for p in paths]
    destination, config, rules = map(json.loads, raw)
    project_id = destination["project"]
    if not positive(project_id):
        raise ValueError("Invalid project ID")
    parents = mr.git(repo, "show", "-s", "--format=%P", merged).decode().split()
    if len(parents) != 2:
        raise ValueError("Expected a merge commit")
    plan, _ = project.checked_project(folder, repo, merged_base=parents[0], allow_generated=True)
    rev = project_gate.revision(repo, plan)
    target = plan["target"]
    if (target.startswith("candidate/") or project.branch(repo, target) != merged
            or parents != [rev.base, rev.commit] or config != project_gate.policy(plan, str(project_id))
            or mr.git(repo, "rev-parse", merged+"^{tree}").decode() != rev.tree):
        raise ValueError("Unapproved local merge")
    claim = validate_claim(consumed_grant(protected, rev.commit), config, rev)
    remote = mr.origin(repo)
    if remote != destination["ssh_url_to_repo"] or not remote.startswith(("git@", "ssh://")):
        raise ValueError("Incorrect origin")
    api = mr.GitLab(destination["server"], project_id, token_file.read_text().strip())
    identity = api.request("")
    if identity["id"] != project_id or identity["ssh_url_to_repo"] != remote:
        raise ValueError("Incorrect GitLab project")
    pipeline, voters = evidence(api, iid, rev, target, merged, rules)
    if ([p.read_bytes() for p in paths] != raw or project.branch(repo, target) != merged
            or consumed_grant(protected, rev.commit) != claim):
        raise ValueError("Audit inputs changed")
    return dict(status="AUDITED", project=project_id, iid=iid, approvals=len(voters),
                pipeline=pipeline, candidate=rev.commit, tree=rev.tree, merge_commit=merged,
                review=rev.candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("merge_sha")
    parser.add_argument("--iid", type=int, required=True)
    parser.add_argument("--protected", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit(args.repo, args.folder, args.protected, args.token_file, args.iid, args.merge_sha)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, sqlite3.Error,
            subprocess.SubprocessError, http.client.HTTPException, OverflowError, RecursionError) as error:
        print("Audit blocked", type(error).__name__, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
