"""Native mail rendering with optional source-file metadata."""

import base64
import copy

from insurance_web.engine import Workbench
from insurance_web.mail_exchange import MailExchange
from test_engine import act, scenario


def test_native_mail_preserves_ordinary_metadata_and_resolves_missing_source_metadata(tmp_path):
    s = scenario()
    s["documents"][0].update(filename="customer-copy.pdf", mime="application/pdf")
    # Match the affected source record's ID and path without depending on private assets.
    s["documents"][1].update(id="SB-ALLOC", file="output/pdf/sb-alloc-sale-components.pdf")
    s["events"][0]["documents"] = ["SB-ALLOC"]
    ordinary = b"%PDF-ordinary"
    allocation = b"%PDF-allocation"
    (tmp_path / "one.pdf").write_bytes(ordinary)
    source = tmp_path / "output/pdf/sb-alloc-sale-components.pdf"
    source.parent.mkdir(parents=True)
    source.write_bytes(allocation)
    w = Workbench(s)
    act(w, "message", channel="email", to="vendor@example.test", subject="JOB-17",
        body="Please provide the repair service record for JOB-17.", refs=[], kind="Evidence request")
    act(w, "check_updates")
    message = next(m for m in w.state["messages"] if "SB-ALLOC" in m.get("attachments", []))
    bridge = MailExchange(None, None, "http://127.0.0.1")
    record = {"assets": str(tmp_path)}
    before = copy.deepcopy(w.state)

    missing = bridge.native(record, w, message)["attachments"][0]
    assert missing["name"] == "sb-alloc-sale-components.pdf"
    assert missing["type"] == "application/pdf"
    assert base64.b64decode(missing["url"].split(",", 1)[1]) == allocation

    named_message = {**message, "attachments": ["D1"]}
    named = bridge.native(record, w, named_message)["attachments"][0]
    assert named["name"] == "customer-copy.pdf" and named["type"] == "application/pdf"
    assert base64.b64decode(named["url"].split(",", 1)[1]) == ordinary
    assert w.state == before
