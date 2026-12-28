"""Offline PRD-to-delivery rehearsal in a disposable repository using only bundled fixtures."""
import json
from pathlib import Path
import subprocess
import uuid

from . import project, project_delivery, project_gate, project_mr
from .mr import git
from .prd import read_spec
from .prototype import EXAMPLE
from .scratch import demo_directory
from .state import atomic_write


def exercise(root, report):
    repo = root / "sample"
    repo.mkdir()
    report["steps"].append("fixture")
    git(repo, "init", "-qb", "main")
    (repo / "README.md").write_bytes(b"Registration example\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-qm", "Example baseline")
    report["steps"].append("review")
    args = repo, "main", "apps/register", read_spec(EXAMPLE / "registration.md"), root
    draft = project.export(*args)
    plan = json.loads((draft / "review.json").read_bytes())
    if plan["status"] != "REVIEW" or (draft / "project.patch").exists():
        raise ValueError("Invalid review")
    report.update(review=plan["sha256"], base=plan["base"], tree=plan["tree"],
                  criteria=len(plan["prd"]["acceptance"]), files=len(plan["changes"]))
    # Only the synthetic fixture above participates in this simulated approval.
    confirmed = project.export(*args, plan["sha256"])
    report["steps"].append("gate")
    gate = project_gate.verify(repo, confirmed)
    if gate["status"] != "LOCAL_PASS" or gate["review"] != plan["sha256"] or "grant" in gate:
        raise ValueError("Unexpected local gate result")
    report["steps"].extend(gate["steps"][1:])
    report["steps"].append("preview")
    preview = project_mr.run(repo, confirmed)
    if (preview["status"] != "PREVIEW" or preview["tree"] != gate["tree"]
            or preview["candidate"] != gate["review"] or preview["base"] != gate["base"]):
        raise ValueError("Candidate changed after review")
    report.update(candidate=preview["commit"], ref=preview["ref"])
    report["steps"].append("merge")
    git(repo, "merge", "--no-ff", "--no-edit", preview["commit"])
    merged = project.branch(repo, "main")
    report["merge_commit"] = merged
    report["steps"].append("delivery")
    result = project_delivery.run(repo, confirmed, merged, root)
    report["steps"].extend(result["steps"][2:])
    if result["status"] != "PASS" or not result["cleaned"]:
        report["failed_step"] = result.get("failed_step", "delivery")
        raise ValueError("Delivery failed")
    if any(result[key] != report[key] for key in ("base", "tree", "candidate", "merge_commit", "review")):
        raise ValueError("Delivery identity mismatch")
    for key in ("artifact", "running_artifact", "observations", "results", "suite"):
        report[key] = result[key]


def run(output):
    report = dict(id=uuid.uuid4().hex, mode="offline-project", approval="simulated",
                  published=False, status="ERROR", cleaned=False, steps=[])
    folder = output / report["id"]
    folder.mkdir(parents=True)
    root = None
    try:
        with demo_directory() as tmp:
            root = Path(tmp).resolve()
            exercise(root, report)
        report["status"] = "PASS"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        report["error"] = type(exc).__name__
        report.setdefault("failed_step", report["steps"][-1] if report["steps"] else "setup")
    report["cleaned"] = root is not None and not root.exists()
    atomic_write(folder / "delivery.json", json.dumps(report, indent=2).encode())
    return report


if __name__ == "__main__":
    result = run(Path("runs"))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
