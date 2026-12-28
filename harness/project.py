"""Review a registration module against an existing committed Git tree."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import uuid

from .mr import git
from . import pair
from .prd import read_spec
from .prototype import DEFAULT, EXAMPLE, encode, generate
from .scratch import demo_directory


def import_solution(folder):
    report = json.loads((folder / "report.json").read_bytes())
    if report.get("format") not in (None, pair.FORMAT):
        raise ValueError("Unknown candidate format")
    paired = report.get("format") == pair.FORMAT
    data = (folder / ("pair.json" if paired else "solution.py")).read_bytes()
    if (report.get("schema_version") != 1 or report.get("agent") not in ("codex", "claude")
            or report.get("task_id") != folder.name or report.get("phase") != "DONE"
            or report.get("status") != "PASS" or not report.get("rounds")
            or report["rounds"][-1]["status"] != "PASS"
            or report["rounds"][-1]["sha256"] != sha256(data).hexdigest()
            or report.get("suite") != sha256((EXAMPLE / "acceptance.py").read_bytes()).hexdigest()
            or report.get("requirement") != sha256((EXAMPLE / "requirement.md").read_bytes()).hexdigest()):
        raise ValueError("Expected a passing model run for the bundled registration case")
    if paired:
        files = pair.parse(data)
        return dict(task=folder.name, agent=report["agent"], source=files["solution.py"],
                    page=files["index.html"], brief=report["brief"])
    return dict(task=folder.name, agent=report["agent"], source=data.decode("utf8"))


def branch(repo, target):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]*", target):
        raise ValueError("Invalid branch")
    ref = "refs/heads/" + target
    git(repo, "check-ref-format", ref)
    return git(repo, "show-ref", "--verify", "--hash", ref).decode()


def validate_paths(repo, base, prefix, files):
    parts = prefix.split("/")
    for part in parts:
        if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,63}", part)
                or part.endswith(".") or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0])):
            raise ValueError("Unsafe module directory")
    tree = base
    for component in [*parts, None]:
        entries = {}
        for item in git(repo, "ls-tree", "-z", tree, raw=True).split(b"\0"):
            if item:
                meta, name = item.split(b"\t", 1)
                entries[name.decode()] = meta.split()
        required = [component] if component else files
        for name in required:
            if any(n != name and n.casefold() == name.casefold() for n in entries):
                raise ValueError("Case collision")
            if name not in entries:
                if component:
                    return
                continue
            mode, kind, oid = entries[name]
            if component:
                if kind != b"tree":
                    raise ValueError("Parent is not a directory")
                tree = oid.decode()
            elif mode != b"100644" or kind != b"blob":
                raise ValueError("Only regular, non-executable files may be replaced")


def prepare(repo, target, prefix, spec, *, merged_base=None, implementation=None):
    plan, files = generate(spec)
    if implementation is not None:
        fields = {"task", "agent", "source"}
        if (not isinstance(implementation, dict) or set(implementation) not in (fields, fields | {"brief","page"})
                or implementation["agent"] not in ("codex", "claude")
                or not re.fullmatch("[a-f0-9]{12}", implementation["task"])
                or not isinstance(implementation["source"], str)):
            raise ValueError("Invalid implementation")
        source = implementation["source"]
        if not source.strip() or "\0" in source or len(source.encode()) > 256 * 1024:
            raise ValueError("Invalid candidate source")
        try:
            compile(source.encode(), "solution.py", "exec", dont_inherit=True)
        except (SyntaxError, RecursionError) as exc:
            raise ValueError("Invalid candidate syntax") from exc
        files["solution.py"] = source
        if "page" in implementation:
            page = implementation["page"]
            if (implementation["brief"] != plan["sha256"] or not isinstance(page, str)
                    or not page.strip() or "\0" in page or len(page.encode()) > 256 * 1024):
                raise ValueError("Generated form or brief mismatch")
            files["index.html"] = page
            plan["files"]["index.html"] = sha256(page.encode()).hexdigest()
        plan["implementation"] = implementation
        plan["files"]["solution.py"] = sha256(source.encode()).hexdigest()
    tip = branch(repo, target)
    base = tip if merged_base is None else merged_base
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", base):
        raise ValueError("Invalid base")
    validate_paths(repo, base, prefix, files)
    with demo_directory() as tmp:
        work = Path(tmp).resolve() / "preview"
        git(repo, "worktree", "add", "--detach", "--no-checkout", str(work), base)
        try:
            git(work, "read-tree", base)
            allowed = {}
            for name, content in files.items():
                path = prefix + "/" + name
                oid = git(work, "hash-object", "-w", "--stdin", data=content.encode()).decode()
                git(work, "update-index", "--add", "--cacheinfo", "100644", oid, path)
                allowed[path] = oid
            tree = git(work, "write-tree").decode()
            diff = ("diff", "--no-renames", "--no-ext-diff", "--no-textconv")
            rows = git(work, *diff, "--name-status", "-z", base, tree, "--", raw=True).split(b"\0")[:-1]
            changes = {path.decode(): status.decode() for status, path in zip(rows[::2], rows[1::2])}
            if not changes or not changes.keys() <= allowed.keys() or set(changes.values()) - {"A", "M"}:
                raise ValueError("Empty or unexpected change set")
            patch = git(work, *diff,
                        "--binary", "--full-index", "--no-color", "--src-prefix=a/", "--dst-prefix=b/",
                        base, tree, "--", raw=True)
            for path, oid in allowed.items():
                if git(work, "rev-parse", tree + ":" + path).decode() != oid:
                    raise ValueError("Unexpected module blob")
            # Apply the exact exported bytes to a fresh index and verify the entire tree.
            git(work, "read-tree", base)
            git(work, "apply", "--cached", "--whitespace=nowarn", "-", data=patch)
            if git(work, "write-tree").decode() != tree or branch(repo, target) != tip:
                raise ValueError("Patch or target changed")
        finally:
            git(repo, "worktree", "remove", "--force", str(work))
    plan.update(mode="project", target=target, base=base, prefix=prefix, tree=tree, changes=changes,
                patch_sha256=sha256(patch).hexdigest())
    plan["sha256"] = sha256(encode(plan).encode()).hexdigest()
    return plan, files, patch


def export(repo, target, prefix, spec, root, confirm=None, *, candidate=None):
    implementation = import_solution(candidate) if candidate is not None else None
    plan, files, patch = prepare(repo, target, prefix, spec, implementation=implementation)
    if confirm is not None and confirm != plan["sha256"]:
        raise ValueError("Review the changed project before confirming")
    out = root / uuid.uuid4().hex
    out.mkdir(parents=True)
    plan["status"] = "CONFIRMED" if confirm else "REVIEW"
    (out / "review.json").write_bytes(encode(plan).encode())
    (out / "openapi.json").write_bytes(files["openapi.json"].encode())
    if confirm:
        (out / "project.patch").write_bytes(patch)
    else:
        # Review lines are data only. Do not emit an applicable patch before confirmation.
        preview = patch.decode("utf8", errors="replace").splitlines()
        (out / "preview.json").write_bytes(encode(preview).encode())
    return out


def checked_project(folder, repo, *, merged_base=None, allow_generated=False):
    review = json.loads((folder / "review.json").read_bytes())
    if review.get("status") != "CONFIRMED" or review.get("mode") != "project":
        raise ValueError("Expected a confirmed project")
    if "implementation" in review and not allow_generated:
        raise ValueError("Generated code requires isolated verification")
    plan, files, patch = prepare(repo, review["target"], review["prefix"], review["prototype"],
                                 merged_base=merged_base, implementation=review.get("implementation"))
    if (review != dict(plan, status="CONFIRMED") or (folder / "project.patch").read_bytes() != patch
            or (folder / "openapi.json").read_bytes() != files["openapi.json"].encode()):
        raise ValueError("Project changed after confirmation")
    return plan, files


def checked_files(folder, repo):
    return checked_project(folder, repo)[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--target", default="main")
    parser.add_argument("--prefix", default="apps/registration")
    parser.add_argument("--prototype", type=Path, default=DEFAULT)
    parser.add_argument("--confirm")
    parser.add_argument("--candidate", type=Path, help="Passing Codex or Claude registration run directory")
    args = parser.parse_args()
    try:
        out = export(args.repo, args.target, args.prefix, read_spec(args.prototype),
                     Path("runs"), args.confirm, candidate=args.candidate)
        report = json.loads((out / "review.json").read_bytes())
        print(report["status"], out, report["sha256"])
        for path, status in report["changes"].items():
            print(status, path)
    except (ValueError, OSError, TypeError, IndexError, KeyError, AttributeError, SyntaxError,
            subprocess.SubprocessError) as exc:
        parser.error(str(exc))
