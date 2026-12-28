"""Review and export the trusted registration example as a local project patch."""
import argparse
import difflib
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys
import uuid

from . import prd

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "example"
DEFAULT = EXAMPLE / "prototype.json"


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def validate(spec):
    if not isinstance(spec, dict) or set(spec) != {"title", "fields", "path", "submit"}:
        raise ValueError("Expected title, fields, path and submit")
    fields = spec["fields"]
    if spec["path"] != "/register" or not isinstance(fields, list) or len(fields) != 2:
        raise ValueError("Expected POST /register and two fields")
    for field, name, kind in zip(fields, ("phone", "verified"), ("tel", "checkbox")):
        if (not isinstance(field, dict) or set(field) != {"name", "type", "label"}
                or field["name"] != name or field["type"] != kind):
            raise ValueError("Expected phone/tel and verified/checkbox")
    for label in (spec["title"], spec["submit"], *(f["label"] for f in fields)):
        if not isinstance(label, str) or not label.strip() or len(label) > 100 or not label.isprintable():
            raise ValueError("Expected nonempty single-line labels")


def contract(spec):
    def content(schema):
        return {"application/json": {"schema": schema}}
    fields = spec["fields"]
    properties = {"phone": dict(type="string", maxLength=64, title=fields[0]["label"]),
                  "verified": dict(type="boolean", title=fields[1]["label"])}
    schema = dict(type="object", properties=properties, required=list(properties), additionalProperties=False)
    error = dict(type="object", required=["error"], properties={"error": {"type": "string"}})
    operation = dict(operationId="register", summary=spec["submit"],
                     requestBody=dict(required=True, content=content(schema)),
                     responses={"200": dict(description="True only for a new verified registration",
                                            content=content({"type": "boolean"})),
                                "400": dict(description="Invalid request or body over 4096 bytes",
                                            content=content(error))})
    return dict(openapi="3.0.3", info=dict(title=spec["title"], version="1.0.0"),
                paths={spec["path"]: {"post": operation}})


def render(spec):
    title, submit, phone, verified = (escape(v) for v in
        (spec["title"], spec["submit"], *(f["label"] for f in spec["fields"])))
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{margin:0;background:#eef5f2;color:#173c37;font:16px/1.6 system-ui}}
main {{max-width:25rem;margin:10vh auto;background:white;padding:2rem;border-radius:20px}}
input,button {{font:inherit;accent-color:#08695d}}
input[type=tel],button {{box-sizing:border-box;width:100%;padding:.7rem;border:1px solid #839b95;border-radius:8px;margin:.4rem 0 1rem}}
button {{background:#08695d;color:white;cursor:pointer;margin-top:1.4rem}}
</style>
<main><small>本地演示 · 请使用虚构号码</small><h1>{title}</h1>
<form><label>{phone}<input name="phone" type="tel" maxlength="64" required></label>
<label><input name="verified" type="checkbox"> {verified}</label>
<button>{submit}</button><output role="status"></output></form></main>
<script>
const form=document.querySelector('form'), statusBox=document.querySelector('output');
form.onsubmit=async event=>{{
  event.preventDefault();
  const button=form.querySelector('button');
  button.disabled=true;
  try {{
    const r=await fetch('/register',{{method:'POST',headers:{{'Content-Type':'application/json'}},
      body:JSON.stringify({{phone:form.elements.phone.value,verified:form.elements.verified.checked}})}});
    if(!r.ok) throw Error();
    statusBox.textContent=(await r.json())===true?'注册成功':'未注册，请检查验证状态或是否重复注册';
  }} catch {{ statusBox.textContent='请求失败，请重试'; }}
  finally {{ button.disabled=false; }}
}};
</script></html>
"""


def generate(spec):
    source = spec
    trace = None
    if isinstance(spec, dict) and set(spec) == {"markdown"}:
        spec, trace = prd.parse(spec["markdown"])
    elif isinstance(spec, dict) and set(spec) == {"html"}:
        spec, trace = prd.parse_html(spec["html"])
    validate(spec)
    doc = contract(spec)
    files = {"openapi.json": encode(doc), "index.html": render(spec),
             "__main__.py": (HERE / "demo_service.py").read_text(encoding="utf8"),
             "solution.py": (EXAMPLE / "fixed.py").read_text(encoding="utf8"),
             "acceptance.py": (EXAMPLE / "acceptance.py").read_text(encoding="utf8")}
    files = {k: v.rstrip("\n")+"\n" for k, v in files.items()}
    plan = dict(prototype=source, requirement=(EXAMPLE / "requirement.md").read_text(encoding="utf8"),
                openapi=doc, files={k: sha256(v.encode()).hexdigest() for k, v in files.items()})
    if trace:
        plan.update(prd=trace, form=spec)
    plan["sha256"] = sha256(encode(plan).encode()).hexdigest()
    return plan, files


def review(spec):
    return generate(spec)[0]


def project_patch(files):
    return "".join(line for name, body in files.items() for line in
                   difflib.unified_diff([], body.splitlines(keepends=True), "/dev/null", "b/"+name)).encode()


def export(spec, root, confirmation=None):
    plan, files = generate(spec)
    if confirmation is not None and confirmation != plan["sha256"]:
        raise ValueError("Review changed. Review the new digest before confirming.")
    out = root / uuid.uuid4().hex
    out.mkdir(parents=True)
    if confirmation is not None:
        patch = project_patch(files)
        (out / "project.patch").write_bytes(patch)
        plan["patch_sha256"] = sha256(patch).hexdigest()
    plan["status"] = "CONFIRMED" if confirmation else "REVIEW"
    (out / "review.json").write_bytes(encode(plan).encode())
    (out / "openapi.json").write_bytes(files["openapi.json"].encode())
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prototype", type=Path, nargs="?", default=DEFAULT)
    parser.add_argument("--confirm", help="Full SHA-256 from a reviewed draft")
    args = parser.parse_args()
    try:
        out = export(prd.read_spec(args.prototype), Path("runs"), args.confirm)
        plan = json.loads((out / "review.json").read_bytes())
        print(plan["status"], out / "review.json", plan["sha256"])
        if args.confirm:
            print(out / "project.patch")
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
