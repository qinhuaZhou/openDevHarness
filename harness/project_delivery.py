"""Recheck a two-parent merge. Generated implementations require isolated execution."""
import argparse
import json
from pathlib import Path
import re

from . import delivery, project, project_gate
from .gate import check
from .mr import git


def run(repo, folder, merged, output, *, isolated=False, test_environment=None):
    def scenario(root, report):
        step = report["steps"].append
        step("merge")
        if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", merged):
            raise ValueError("Expected full merge commit ID")
        parents = git(repo, "show", "-s", "--format=%P", merged).decode().split()
        if len(parents) != 2 or git(repo, "rev-parse", merged + "^{commit}").decode() != merged:
            raise ValueError("Expected a two-parent merge commit")
        step("review")
        plan, files = project.checked_project(folder, repo, merged_base=parents[0],
                                              allow_generated=isolated)
        rev = project_gate.revision(repo, plan)
        report.update(merge_commit=merged, candidate=rev.commit, review=rev.candidate,
                      base=rev.base, tree=rev.tree, prefix=plan["prefix"], target=plan["target"])
        step("recheck")
        if (plan["target"].startswith("candidate/") or parents != [rev.base, rev.commit]
                or project.branch(repo, plan["target"]) != merged
                or git(repo, "rev-parse", merged + "^{tree}").decode() != rev.tree):
            raise ValueError("Unexpected merge")
        contents = {}
        for name, text in files.items():
            data = git(repo, "cat-file", "blob", merged + ":" + plan["prefix"] + "/" + name, raw=True)
            if data != text.encode():
                raise ValueError("Module changed")
            contents[name] = data
        suite = contents.pop("acceptance.py")
        report["suite"] = delivery.digest(suite)
        if isolated:
            report["ui_image"] = project_gate.ui_image()
        if check(files["solution.py"], suite, docker=isolated)[0] != "PASS":
            raise ValueError("Module failed")
        step("build")
        artifact, checksum = delivery.package_files(root, contents)
        if isolated:
            data = artifact.read_bytes()
            if delivery.digest(data) != checksum:
                raise ValueError("Artifact changed")
            if test_environment is None:
                step("browser")
                project_gate.isolated_ui(files, script_only=False, archive=data)
            else:
                test_environment(files, data, report)
            report.update(artifact=checksum, running_artifact=checksum)
            report["steps"].extend(("health", "assets", "e2e"))
        else:
            delivery.verify_running(root, report, artifact, checksum, contents)
        step("target")
        if project.branch(repo, plan["target"]) != merged:
            raise ValueError("Target moved")

    if test_environment is not None and not isolated:
        raise ValueError("Test environments require isolated checks")
    mode = "isolated-merge-check" if isolated else "local-merge-check"
    return delivery.run(output, scenario=scenario, mode=mode, approval="not-verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("merge_sha")
    parser.add_argument("--isolated", action="store_true")
    args = parser.parse_args()
    result = run(args.repo, args.folder, args.merge_sha, Path("runs"), isolated=args.isolated)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
