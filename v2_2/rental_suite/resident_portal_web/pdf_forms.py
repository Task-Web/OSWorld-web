"""Fill a pinned official form without dropping its interactive field tree.

Execution/authority belongs to the workflow, not to a name painted into a PDF.
This module never invents or fills signature fields.
"""

from io import BytesIO
import hashlib
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject


def inspect_values(raw, expected):
    reader = PdfReader(BytesIO(raw))
    fields = reader.get_fields() or {}
    missing = set(expected) - set(fields)
    if missing:
        raise ValueError("Missing canonical fields: " + ", ".join(sorted(missing)))
    updated_widgets = 0
    for name, value in expected.items():
        if str(fields[name].get("/V", "")) != str(value):
            raise ValueError("Canonical value differs: " + name)
    for page in reader.pages:
        for ref in page.get("/Annots", []):
            widget = ref.get_object()
            if widget.get("/Subtype") != "/Widget":
                continue
            node = widget
            parts = []
            effective = None
            seen = set()
            while node is not None:
                if node.get("/T") is not None:
                    parts.append(str(node["/T"]))
                if effective is None and "/V" in node:
                    effective = node["/V"]
                parent = node.get("/Parent")
                if not parent:
                    break
                if parent.idnum in seen:
                    raise ValueError("Field parent cycle")
                seen.add(parent.idnum)
                node = parent.get_object()
            name = ".".join(reversed(parts))
            if name not in expected:
                continue
            if str(effective) != str(expected[name]):
                raise ValueError("Widget inherited value differs: " + name)
            appearance = widget.get("/AP", {}).get("/N")
            if appearance is None:
                raise ValueError("Updated widget has no appearance: " + name)
            appearance = appearance.get_object()
            if fields[name].get("/FT") == "/Btn":
                target = (
                    str(expected[name]) if str(expected[name]) in appearance else "/Off"
                )
                if str(widget.get("/AS")) != target:
                    raise ValueError("Button appearance state differs: " + name)
            elif not hasattr(appearance, "get_data") or not appearance.get_data():
                raise ValueError("Text appearance is empty: " + name)
            updated_widgets += 1
    return {
        "pages": len(reader.pages),
        "canonical_fields": len(fields),
        "expected_values": len(expected),
        "updated_widgets": updated_widgets,
        "interactive": True,
        "signature_fields_filled": False,
    }


def fill_template(template, expected, *, source_sha256, title, multiline_fields=()):
    if hashlib.sha256(template).hexdigest() != source_sha256:
        raise ValueError("Official template version changed")
    reader = PdfReader(BytesIO(template))
    fields = reader.get_fields() or {}
    if set(expected) - set(fields):
        raise ValueError("Unknown official form fields")
    for name, value in expected.items():
        field = fields[name]
        if field.get("/FT") == "/Sig":
            raise ValueError(
                "Signature fields require a separate authenticated execution workflow"
            )
        if field.get("/FT") == "/Btn":
            choices = set(field.get("/_States_", []))
            for item in field.get("/Kids", []) or [field]:
                choices.update(item.get_object().get("/AP", {}).get("/N", {}))
            if str(value) not in choices:
                raise ValueError("Unknown button choice: " + name)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    if not set(multiline_fields) <= set(expected):
        raise ValueError("Multiline fields need explicit values")
    for page in writer.pages:
        for ref in page.get("/Annots", []):
            widget = ref.get_object()
            if widget.get("/T") in multiline_fields:
                if widget.get("/FT") != "/Tx":
                    raise ValueError("Only text fields may be multiline")
                widget[NameObject("/Ff")] = NumberObject(
                    int(widget.get("/Ff", 0)) | 4096
                )
    writer.update_page_form_field_values(None, expected, auto_regenerate=False)
    # Some official radio Kids carry stale local /V values. They inherit the
    # canonical group value; remove only that redundant override, never reattach
    # the Kids or create a second field with the same name.
    for page in writer.pages:
        for ref in page.get("/Annots", []):
            widget = ref.get_object()
            parent = widget.get("/Parent")
            if parent:
                group = parent.get_object()
                node = group
                parts = []
                while node is not None:
                    if node.get("/T") is not None:
                        parts.append(str(node["/T"]))
                    upper = node.get("/Parent")
                    node = upper.get_object() if upper else None
                name = ".".join(reversed(parts))
                if name in expected and group.get("/FT") == "/Btn":
                    widget.pop(NameObject("/V"), None)
    writer.add_metadata(
        {
            "/Title": title,
            "/Subject": "NSW Residential Tenancy Draft Packet",
            "/Author": "Property Management Desk",
        }
    )
    stream = BytesIO()
    writer.write(stream)
    raw = stream.getvalue()
    proof = inspect_values(raw, expected)
    proof.update(
        source_sha256=source_sha256, output_sha256=hashlib.sha256(raw).hexdigest()
    )
    return raw, proof
