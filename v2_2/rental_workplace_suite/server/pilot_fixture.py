"""HTML document and file record helpers with realistic Australian commercial styling."""

import base64
import hashlib
import html


def file(s, name, text, owner="alex", shared=(), mime="text/html"):
    content = text.encode()
    return s.put(
        "file",
        {
            "owner": owner,
            "name": name,
            "mime": mime,
            "size": len(content),
            "data": base64.b64encode(content).decode(),
            "shared_with": list(shared),
            "public": False,
            "sha256": hashlib.sha256(content).hexdigest(),
        },
    )


def _theme_for_title(title: str, paragraphs=()) -> tuple[str, str, str]:
    low = title.lower()
    joined = " ".join(str(p) for p in paragraphs).lower()
    if "payment" in low or "receipt" in low:
        if "pending" in joined or "not confirmed" in joined:
            return ("#b45309", "PAYMENT STATUS RECORD", "PENDING")
        return ("#065f46", "TRUST & REMITTANCE RECEIPT", "SETTLED")
    if "execution" in low or "adoption" in low:
        return ("#1e3a8a", "TENANCY EXECUTION SCHEDULE", "CONFIRMED")
    if "offer" in low or "quote" in low or "quotation" in low or "variation" in low:
        return ("#0f2942", "COMMERCIAL OFFER & TERMS SCHEDULE", "ISSUED")
    if "statement" in low or "service" in low or "ledger" in low:
        return ("#0f766e", "ACCOUNT & BILLING STATEMENT", "STATEMENT")
    if "departure" in low or "inspection" in low or "charge" in low:
        return ("#7c2d12", "PROPERTY MANAGEMENT INSPECTION RECORD", "REVIEWED")
    return ("#1e293b", "PROPERTY & TENANCY RECORD", "RECORD")


def document(title, paragraphs):
    accent, category, badge = _theme_for_title(title, paragraphs)
    rows_html = []
    notes_html = []
    for raw_p in paragraphs:
        text = str(raw_p)
        if ":" in text and len(text.split(":", 1)[0]) <= 38 and "\n" not in text:
            k, v = text.split(":", 1)
            rows_html.append(
                "<tr><td class='k'>"
                + html.escape(k)
                + ":</td><td class='v'>"
                + html.escape(v)
                + "</td></tr>"
            )
        else:
            notes_html.append("<p class='note'>" + html.escape(text) + "</p>")
    table_block = (
        "<table class='kv'><tbody>" + "".join(rows_html) + "</tbody></table>"
        if rows_html
        else ""
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>'
        + html.escape(title)
        + "</title><style>"
        "*{box-sizing:border-box}"
        "body{margin:0;padding:28px 18px;background:#f1f5f9;color:#0f172a;font:14.5px/1.58 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif}"
        ".sheet{max-width:780px;margin:0 auto;background:#fff;border:1px solid #cbd5e1;border-top:6px solid "
        + accent
        + ";border-radius:6px;box-shadow:0 6px 20px rgba(15,23,42,.06);overflow:hidden}"
        ".hd{padding:22px 28px 18px;border-bottom:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:flex-start;gap:16px;background:#f8fafc}"
        ".eyebrow{font-size:11px;font-weight:700;letter-spacing:1.1px;color:"
        + accent
        + ";margin:0 0 6px}"
        "h1{font-size:21px;line-height:1.25;margin:0;color:#0f172a}"
        ".stamp{font-size:11px;font-weight:700;letter-spacing:.8px;padding:4px 10px;border-radius:4px;border:1.5px solid "
        + accent
        + ";color:"
        + accent
        + ";white-space:nowrap}"
        ".bd{padding:20px 28px 24px}"
        "table.kv{width:100%;border-collapse:collapse;margin-bottom:14px}"
        "table.kv td{padding:9px 10px;border-bottom:1px solid #e2e8f0;vertical-align:top}"
        "table.kv td.k{width:36%;font-weight:600;color:#334155;background:#f8fafc}"
        "table.kv td.v{color:#0f172a;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13.5px}"
        "p.note{margin:10px 0;padding:10px 14px;background:#f8fafc;border-left:3px solid #94a3b8;border-radius:0 4px 4px 0;white-space:pre-wrap;color:#1e293b}"
        ".ft{padding:12px 28px;background:#f8fafc;border-top:1px solid #e2e8f0;font-size:11.5px;color:#64748b;display:flex;justify-content:space-between}"
        "</style></head><body><article class='sheet'><div class='hd'><div><div class='eyebrow'>"
        + html.escape(category)
        + "</div><h1>"
        + html.escape(title)
        + "</h1></div><span class='stamp'>"
        + html.escape(badge)
        + "</span></div><div class='bd'>"
        + table_block
        + "".join(notes_html)
        + "</div><div class='ft'><span>Sydney NSW · Property &amp; Utility Services</span><span>Retain copy for tenancy &amp; settlement records</span></div></article></body></html>"
    )
