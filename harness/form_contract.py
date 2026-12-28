"""Static checks for the small registration form. No script or resource execution."""
from html.parser import HTMLParser
import json


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inputs = {}
        self.labels = []
        self.buttons = []
        self.headings = []
        self.active = {}
        self.forms = self.statuses = self.scripts = 0
        self.in_form = False
        self.ignore_text = False
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if len(attrs) != len(values):
            raise ValueError("Duplicate HTML attributes")
        if "id" in values:
            if not values["id"] or values["id"] in self.ids:
                raise ValueError("Expected unique HTML ids")
            self.ids.add(values["id"])
        if tag in ("select","textarea"):
            raise ValueError("Unsupported form field")
        if tag in ("style","script"):
            self.ignore_text = True
        if (tag in ("iframe", "object", "embed", "base", "link", "frame")
                or any(key in values for key in ("src", "srcset", "formaction"))
                or (tag == "meta" and "http-equiv" in values)):
            raise ValueError("Use a self-contained form with inline styles and scripts")
        if tag == "script":
            self.scripts += 1
        if tag == "form":
            if "novalidate" in values or values.get("action","") not in ("", "/register"):
                raise ValueError("Keep native form validation and use /register")
            self.forms += 1
            self.in_form = True
        if tag in ("h1", "label", "button"):
            if tag in self.active:
                raise ValueError("Invalid nested form markup")
            if tag == "button" and (not self.in_form or values.get("type","submit") != "submit"
                                    or "disabled" in values or "formnovalidate" in values):
                raise ValueError("Expected an enabled submit button inside the form")
            item = dict(text=[], attrs=values, fields=[])
            self.active[tag] = item
            {"h1":self.headings, "label":self.labels, "button":self.buttons}[tag].append(item)
        if tag == "output" and values.get("role") == "status":
            self.statuses += 1
        if tag == "input":
            name = values.get("name")
            if (not self.in_form or name not in ("phone", "verified") or name in self.inputs
                    or "disabled" in values):
                raise ValueError("Expected one phone and one verified input in the form")
            self.inputs[name] = values
            if "label" in self.active:
                self.active["label"]["fields"].append(name)

    def handle_data(self, data):
        if self.ignore_text:
            return
        for item in self.active.values():
            item["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("style","script"):
            self.ignore_text = False
        if tag == "form":
            self.in_form = False
        self.active.pop(tag, None)

    def extract(self):
        if (self.active or self.in_form or self.forms != 1 or self.ignore_text
                or len(self.headings) != 1 or len(self.buttons) != 1):
            raise ValueError("Expected one complete form with one h1 and one submit button")
        if set(self.inputs) != {"phone","verified"}:
            raise ValueError("Input names must match the OpenAPI registration contract")
        phone, verified = self.inputs["phone"], self.inputs["verified"]
        if phone.get("type") != "tel" or phone.get("maxlength") != "64" or "required" not in phone:
            raise ValueError("Use a required tel input with maxlength=64")
        if verified.get("type") != "checkbox" or {"checked", "required"} & verified.keys():
            raise ValueError("Use an unchecked optional checkbox for verified")
        fields = []
        for name in ("phone","verified"):
            attributes = self.inputs[name]
            labels = [label for label in self.labels if (
                "for" not in label["attrs"] and label["fields"] == [name]) or (
                attributes.get("id") and label["attrs"].get("for") == attributes["id"])]
            if len(labels) != 1:
                raise ValueError("Use the approved accessible label for " + name)
            fields.append(dict(name=name, type=attributes["type"], label="".join(labels[0]["text"]).strip()))
        return dict(title="".join(self.headings[0]["text"]).strip(), path="/register",
                    submit="".join(self.buttons[0]["text"]).strip(), fields=fields)

    def validate(self, doc):
        operation = doc["paths"]["/register"]["post"]
        fields = operation["requestBody"]["content"]["application/json"]["schema"]["properties"]
        form = self.extract()
        if self.statuses != 1 or not self.scripts:
            raise ValueError("Expected output role=status and inline JS")
        if form["title"] != doc["info"]["title"].strip() or form["submit"] != operation["summary"].strip():
            raise ValueError("Use the approved heading and submit text")
        for field in form["fields"]:
            if field["label"] != fields[field["name"]]["title"].strip():
                raise ValueError("Incorrect label for " + field["name"])


def validate(files):
    parser = Form()
    try:
        parser.feed(files["index.html"])
        parser.close()
        parser.validate(json.loads(files["openapi.json"]))
    except (AssertionError, RecursionError) as exc:
        raise ValueError("Invalid registration markup") from exc
