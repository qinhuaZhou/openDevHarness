"""Parse the supported Markdown registration brief without executing embedded markup."""
from hashlib import sha256
import json
import re

CRITERIA = {
    "未验证或规范化后为空的号码不得开户。": "Register.test_reject",
    "两个不同的有效号码各创建一个账号和一条开户事件。": "Register.test_two_users",
    "忽略空格和连字符后相同的号码并发注册时仅成功一次，最终只有一个账号和一条开户事件。":
        "Register.test_concurrent",
}


def read_spec(path):
    kind = {".md":"markdown", ".html":"html", ".htm":"html"}.get(path.suffix.lower())
    if not kind:
        return json.loads(path.read_bytes())
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("Input exceeds 64 KiB")
    return {kind: data.decode("utf8")}


def parse_html(text):
    from .form_contract import Form
    if not isinstance(text, str) or len(text.encode()) > 65536 or "\0" in text:
        raise ValueError("Invalid HTML input")
    form = Form()
    try:
        form.feed(text)
        form.close()
        fields = form.extract()
    except (AssertionError, RecursionError) as exc:
        raise ValueError("Invalid HTML input") from exc
    return fields, dict(sha256=sha256(text.encode()).hexdigest(),
                        background="只提取标题、字段与按钮文案。布局、样式和脚本不导入，业务规则沿用注册模板。",
                        acceptance=[dict(criterion=c, test=t) for c,t in CRITERIA.items()])


def parse(text):
    if not isinstance(text, str) or len(text.encode()) > 65536 or "\0" in text:
        raise ValueError("Invalid Markdown input")
    lines = text.removeprefix("\ufeff").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError("Expected a Markdown title")
    sections = {}
    current = None
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line not in ("## 背景", "## 表单", "## 验收标准") or line in sections:
                raise ValueError("Unknown or repeated Markdown section")
            current = sections[line] = []
        elif current is None:
            raise ValueError("Expected a section")
        else:
            current.append(line)
    if len(sections) != 3 or not all(sections.values()):
        raise ValueError("Expected background, form and acceptance criteria")
    labels = {}
    for line in sections["## 表单"]:
        match = re.fullmatch(r"- (phone|verified|submit)\s*=\s*(.+)", line)
        if not match or match[1] in labels:
            raise ValueError("Unknown or repeated field")
        labels[match[1]] = match[2].strip()
    if len(labels) != 3:
        raise ValueError("Missing field")
    criteria = sections["## 验收标准"]
    if len(criteria) != len(CRITERIA) or set(criteria) != {"- " + c for c in CRITERIA}:
        raise ValueError("Unsupported, duplicated or missing acceptance criteria")
    form = dict(title=lines[0][2:].strip(), path="/register", submit=labels["submit"],
                fields=[dict(name=name, type=kind, label=labels[name])
                        for name, kind in (("phone", "tel"), ("verified", "checkbox"))])
    trace = dict(sha256=sha256(text.encode()).hexdigest(), background="\n".join(sections["## 背景"]),
                 acceptance=[dict(criterion=c, test=t) for c, t in CRITERIA.items()])
    return form, trace
