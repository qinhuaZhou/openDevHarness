"""Generate a private, inert HTML review sheet. Never confirm or apply the patch."""
import argparse
from html import escape
import json
from pathlib import Path
import secrets
import subprocess
import unicodedata

from . import prd, project, prototype
from .quality import digest, resource
from .state import atomic_write


def verified(folder, repo):
    review = json.loads((folder / "review.json").read_bytes())
    if review["status"] not in ("REVIEW", "CONFIRMED"):
        raise ValueError("Expected a draft or confirmed review")
    confirmed = review["status"] == "CONFIRMED"
    spec = review["prototype"]
    if review.get("mode") == "project":
        if repo is None:
            raise ValueError("Project review requires --repo")
        plan, files, patch = project.prepare(repo, review["target"], review["prefix"], spec,
                                             implementation=review.get("implementation"))
        if not confirmed:
            preview = json.loads((folder / "preview.json").read_bytes())
            if preview != patch.decode(errors="replace").splitlines():
                raise ValueError("Preview changed")
    else:
        if repo is not None:
            raise ValueError("Unexpected repository for a standalone review")
        plan, files = prototype.generate(spec)
        patch = prototype.project_patch(files)
        if confirmed:
            plan["patch_sha256"] = digest(patch)
    if (review != dict(plan, status=review["status"])
            or (folder / "openapi.json").read_bytes() != files["openapi.json"].encode()
            or (confirmed and (folder / "project.patch").read_bytes() != patch)):
        raise ValueError("Review inputs changed")
    if len(patch) > 2**21 or b"GIT binary patch" in patch.splitlines():
        raise ValueError("Expected a text patch under 2 MiB")
    return review, patch.decode("utf8")


def diff_sections(review, patch):
    sections = []
    changes = review.get("changes", {name:"A" for name in review["files"]})
    in_hunk = False
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
            path = line.split(" b/", 1)[1]
            sections.append((path, []))
        elif line == "--- /dev/null" and "changes" not in review:
            in_hunk = False
        elif not in_hunk and line.startswith("+++ b/") and "changes" not in review:
            sections.append((line[6:], []))
        elif sections and (in_hunk or line.startswith("@@ ")):
            in_hunk = True
            if line:
                sections[-1][1].append(line)
    if sorted(name for name,_ in sections) != sorted(changes):
        raise ValueError("Incomplete file preview")
    result = []
    for name, lines in sections:
        adds = sum(line.startswith("+") for line in lines)
        removes = sum(line.startswith("-") for line in lines)
        op = "新增" if changes[name] == "A" else "修改"
        result.append(f'<details><summary>{op}　<code>{escape(name)}</code>'
                      f'<b class="plus">+{adds}</b><b class="minus">−{removes}</b></summary><pre>')
        for line in lines:
            kind = {"+":"plus","-":"minus","@":"hunk"}.get(line[0],"context")
            visible = "".join(f"[U+{ord(c):04X}]" if c != "\t" and unicodedata.category(c) in
                              ("Cc", "Cf", "Zl", "Zp") else c for c in line)
            result.append(f'<span class="{kind}">{escape(visible)}\n</span>')
        result.append("</pre></details>")
    return "".join(result)


def render(review, patch):
    form = review.get("form", review["prototype"])
    state = "待人工确认" if review["status"] == "REVIEW" else "已确认的导出"
    route = "独立原型"
    if "changes" in review:
        route = f'{review["target"]}　/　{review["prefix"]}'
    background = review.get("prd",{}).get("background", "此原型使用内置手机号注册业务规则。")
    author = review.get("implementation",{}).get("agent","内置模板")
    if "page" in review.get("implementation",{}):
        author += " · 前后端联合生成"
    facts = [("来源",author),("目标",route),("审核摘要",review["sha256"])]
    for key,label in (("base","基准提交"),("tree","项目文件树"),("patch_sha256","补丁摘要")):
        if key in review:
            facts.append((label,review[key]))
    dl = "".join(f"<dt>{label}</dt><dd>{escape(value)}</dd>" for label,value in facts)
    checks = "".join(f"<li>{escape(rule)}<code>{test}</code></li>" for rule,test in prd.CRITERIA.items())
    inputs = "".join(f'<tr><td>{escape(f["label"])}</td><td>{f["name"]}</td><td>{f["type"]}</td></tr>'
                     for f in form["fields"])
    original = review["prototype"]
    data = dict(title=escape(form["title"]), state=state, facts=dl, background=escape(background),
                original=escape(original.get("markdown") or original.get("html") or prototype.encode(original)),
                inputs=inputs, button=escape(form["submit"]), checks=checks,
                requirement=escape(review["requirement"]), diff=diff_sections(review,patch),
                contract=escape(prototype.encode(review["openapi"])),
                count=len(review.get("changes",review["files"])), nonce=secrets.token_hex(16))
    from string import Template
    return Template(resource("review.html").decode()).substitute(data)


def build(folder, repo=None):
    review, patch = verified(folder, repo)
    page = render(review, patch)
    output = folder / "review.html"
    if output.is_symlink() or (folder / "review.html.tmp").is_symlink():
        raise ValueError("Unexpected output path")
    atomic_write(output, page.encode())
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--repo",type=Path)
    args = parser.parse_args()
    try:
        print(build(args.folder,args.repo).resolve())
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError,
            subprocess.SubprocessError) as exc:
        parser.error("Review unavailable (" + type(exc).__name__ + ")")
