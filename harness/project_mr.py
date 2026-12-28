"""Preview a confirmed project or submit its signed v3 revision to an isolated GitLab."""
import argparse
import http.client
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from . import mr, project, project_gate
from .quality import TTL
from .receive import signed_grant


def validate_claim(claim, expected, rev):
    """Check a verified identity. Only submission checks current validity."""
    required = dict(expected, version=3, ref=rev.ref, old="0"*len(rev.commit), new=rev.commit)
    if (any(claim[k] != value for k, value in required.items())
            or not re.fullmatch("[0-9a-f]{32}", claim["nonce"])
            or not re.fullmatch("sha256:[0-9a-f]{64}", claim["image"])):
        raise ValueError("Invalid v3 grant")
    if not 0 < claim["issued"] < claim["expires"] <= claim["issued"] + TTL:
        raise ValueError("Invalid grant lifetime")
    return claim


def run(repo, folder, protected=None, token_file=None):
    plan, _ = project.checked_project(folder, repo, allow_generated=True)
    target = plan["target"]
    if target.startswith("candidate/"):
        raise ValueError("Forbidden target")
    rev = project_gate.revision(repo, plan)
    result = dict(status="PREVIEW", target=target, changes=plan["changes"], **vars(rev))
    if protected is None:
        return result

    destination = json.loads((protected / "destination.json").read_bytes())
    project_id = destination["project"]
    remote = destination["ssh_url_to_repo"]
    if type(project_id) is not int or project_id <= 0 or not isinstance(remote, str) or not remote:
        raise ValueError("Invalid protected destination")
    mr.validate_server(destination["server"])
    if mr.origin(repo) != remote:
        raise ValueError("Unexpected protected SSH destination")
    expected = project_gate.policy(plan, str(project_id))

    def authorize():
        if (json.loads((protected / "config.json").read_bytes()) != expected
                or json.loads((protected / "destination.json").read_bytes()) != destination
                or project.branch(repo, target) != rev.base):
            raise ValueError("Approval, destination or target changed")
        claim = validate_claim(signed_grant(protected, rev.commit), expected, rev)
        if not claim["issued"] <= time.time() < claim["expires"]:
            raise ValueError("Expired or invalid grant")
        return claim

    claim = authorize()
    if token_file is None:
        return dict(result, status="GRANT_VALID", project=project_id, expires=claim["expires"])
    api = mr.GitLab(destination["server"], project_id, token_file.read_text().strip())
    iid = mr.publish_review(repo, rev, target, api, authorize, expected_remote=remote)
    return dict(result, status="OPENED", project=project_id, iid=iid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true")
    mode.add_argument("--check-grant", action="store_true")
    parser.add_argument("--protected", type=Path)
    parser.add_argument("--token-file", type=Path)
    args = parser.parse_args()
    if (args.submit or args.check_grant) != bool(args.protected) or args.submit != bool(args.token_file):
        parser.error("Use --check-grant --protected DIR or --submit --protected DIR --token-file FILE")
    try:
        print(json.dumps(run(args.repo, args.folder, args.protected, args.token_file), indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError,
            subprocess.SubprocessError, http.client.HTTPException) as error:
        print("Project MR blocked:", str(error) if type(error) is ValueError else type(error).__name__,
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
