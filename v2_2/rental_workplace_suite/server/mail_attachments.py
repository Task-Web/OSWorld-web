"""Decode attached messages without dropping their files or trusting their headers.

An attached message is transport content, never an authenticated sender. Extracted
files inherit the outer message's audience. No filenames or quoted body text are
used as evidence of a document's identity.
"""

import base64
import binascii
import hashlib
import quopri
import re
from email import policy
from email.errors import (
    InvalidBase64CharactersDefect,
    InvalidBase64LengthDefect,
    InvalidBase64PaddingDefect,
    MissingHeaderBodySeparatorDefect,
)
from email.parser import BytesParser
from pathlib import PurePosixPath

MAX_DEPTH = 8
MAX_FILES = 100
MAX_FILE_BYTES = 10_000_000
MAX_TOTAL_BYTES = 20_000_000
PRESERVE_HEADERS = policy.default.clone(refold_source="none", max_line_length=0)
_SHIELDED_RFC822_MIME = "application/x-osworld-rfc822"
UNINSPECTABLE_MIME = "application/x-uninspectable-mime"
_BASE64_DEFECTS = (
    InvalidBase64PaddingDefect,
    InvalidBase64CharactersDefect,
    InvalidBase64LengthDefect,
)


def _has_malformed_base64(part) -> bool:
    if part is None:
        return False
    if any(isinstance(d, _BASE64_DEFECTS) for d in getattr(part, "defects", ())):
        return True
    cte = str(part.get("Content-Transfer-Encoding", "")).strip().lower()
    if cte != "base64":
        return False
    raw_payload = part.get_payload(decode=False)
    try:
        if isinstance(raw_payload, str):
            raw_bytes = raw_payload.encode("ascii")
        elif isinstance(raw_payload, bytes):
            raw_bytes = raw_payload
        else:
            return True
        base64.b64decode(re.sub(rb"\s+", b"", raw_bytes), validate=True)
        return False
    except (binascii.Error, ValueError):
        return True


class AttachmentLimitError(ValueError):
    pass


def _shield_encoded_rfc822_parts(raw: bytes) -> bytes:
    lines = raw.splitlines(keepends=True)
    if not lines:
        return raw
    boundaries: set[bytes] = set()
    in_headers = True
    hdr_lines: list[bytes] = []
    out: list[bytes] = []

    def _flush_headers(sep_line: bytes) -> None:
        block = b"".join(hdr_lines)
        try:
            hmsg = BytesParser(policy=policy.default).parsebytes(
                block + (sep_line or b"\r\n")
            )
            bval = hmsg.get_boundary()
            if bval:
                boundaries.add(b"--" + bval.encode("utf-8", errors="surrogateescape"))
            ctype = (hmsg.get_content_type() or "").lower()
            if ctype == "message/rfc822":
                block = re.sub(
                    rb"(?i)\bmessage/rfc822\b",
                    _SHIELDED_RFC822_MIME.encode("ascii"),
                    block,
                )
        except Exception:
            pass
        out.append(block)
        if sep_line:
            out.append(sep_line)

    for line in lines:
        if in_headers:
            if line in (b"\r\n", b"\n"):
                _flush_headers(line)
                hdr_lines = []
                in_headers = False
            else:
                hdr_lines.append(line)
        else:
            if boundaries and line.rstrip(b" \t\r\n") in boundaries:
                out.append(line)
                in_headers = True
                hdr_lines = []
            else:
                out.append(line)
    if in_headers and hdr_lines:
        _flush_headers(b"")
    return b"".join(out)


def attachment_bytes(part):
    """message/rfc822 is a list of Message objects, not a decoded byte payload."""
    if part.get_content_type() == "message/rfc822":
        payload = part.get_payload()
        if isinstance(payload, list):
            if len(payload) != 1:
                raise ValueError("Attached message must contain one message")
            inner = payload[0]
            encoding = str(part.get("Content-Transfer-Encoding", "")).lower()
            if encoding in ("base64", "quoted-printable"):
                if list(inner.keys()) and any(
                    isinstance(d, MissingHeaderBodySeparatorDefect)
                    for d in inner.defects
                ):
                    raise ValueError("Malformed encoded attached message")
                raw = inner.as_bytes(policy=PRESERVE_HEADERS)
                return (
                    base64.b64decode(raw)
                    if encoding == "base64"
                    else quopri.decodestring(raw)
                )
            return inner.as_bytes(policy=PRESERVE_HEADERS)
    raw = part.get_payload(decode=True)
    if raw is None:
        raise ValueError("Attachment has no byte payload")
    return raw


def _serialize_part(part, default_name: str) -> dict:
    ctype = part.get_content_type()
    is_rfc822 = ctype in ("message/rfc822", _SHIELDED_RFC822_MIME)
    name = part.get_filename() or ("forwarded.eml" if is_rfc822 else default_name)
    desc = " ".join(str(x) for x in (part.get_all("Content-Description") or []))
    if _has_malformed_base64(part):
        raw_env = part.as_bytes(policy=PRESERVE_HEADERS)
        return {
            "name": name,
            "description": desc,
            "mime": UNINSPECTABLE_MIME,
            "data": base64.b64encode(raw_env[:MAX_FILE_BYTES]).decode(),
        }
    try:
        raw_bytes = attachment_bytes(part)
    except ValueError:
        raw_env = part.as_bytes(policy=PRESERVE_HEADERS)
        return {
            "name": name,
            "description": desc,
            "mime": UNINSPECTABLE_MIME,
            "data": base64.b64encode(raw_env[:MAX_FILE_BYTES]).decode(),
        }
    return {
        "name": name,
        "description": desc,
        "mime": "message/rfc822" if is_rfc822 else ctype,
        "data": base64.b64encode(raw_bytes).decode(),
    }


def message_attachments(message):
    """Serialize only the current envelope; import expands attached messages."""
    if not message.is_multipart() and message.get_content_type() in (
        "message/rfc822",
        _SHIELDED_RFC822_MIME,
    ):
        return [_serialize_part(message, "forwarded.eml")]
    return [_serialize_part(part, "attachment") for part in message.iter_attachments()]


def is_message(name, mime):
    base = mime.split(";", 1)[0].strip().lower()
    if base == UNINSPECTABLE_MIME:
        return False
    return base in ("message/rfc822", _SHIELDED_RFC822_MIME) or name.lower().endswith(
        ".eml"
    )


def expand_attachments(items):
    """Keep envelopes and expose their real child attachments, with parent indices.

    Email HTML bodies are not promoted into original-document attachments. Limits
    include the envelope and extracted bytes, so nesting cannot bypass size limits.
    """
    result = []
    total = 0

    def add(item, parent=None, depth=0):
        nonlocal total
        if depth > MAX_DEPTH:
            raise AttachmentLimitError("Attached message nesting limit exceeded")
        if not isinstance(item.get("name"), str) or not isinstance(
            item.get("mime", ""), str
        ):
            raise ValueError("Invalid attachment metadata")
        raw = base64.b64decode(item["data"], validate=True)
        total += len(raw)
        if (
            len(raw) > MAX_FILE_BYTES
            or total > MAX_TOTAL_BYTES
            or len(result) >= MAX_FILES
        ):
            raise AttachmentLimitError("Expanded attachment size or count exceeded")
        raw_name = PurePosixPath(
            re.sub(r"[\r\n\x00]+", " ", item["name"]).replace("\\", "/")
        ).name.strip()[:200]
        name = raw_name or "attachment"
        desc = re.sub(r"[\r\n\x00]+", " ", str(item.get("description") or "")).strip()[
            :500
        ]
        mime = (
            re.sub(
                r"[\r\n\x00]+",
                " ",
                item.get("mime", "application/octet-stream"),
            ).strip()[:120]
            or "application/octet-stream"
        )
        index = len(result)
        result.append(
            dict(
                name=name,
                description=desc,
                mime=mime,
                data=base64.b64encode(raw).decode(),
                parent=parent,
            )
        )
        if is_message(name, mime):
            if not raw:
                result[index]["mime"] = UNINSPECTABLE_MIME
                return
            message = BytesParser(policy=policy.default).parsebytes(
                _shield_encoded_rfc822_parts(raw)
            )
            if not list(message.keys()):
                result[index]["mime"] = UNINSPECTABLE_MIME
                return
            for child in message_attachments(message):
                add(child, index, depth + 1)

    for item in items:
        add(item)
    return result


_GATEWAY_CLOCK_SCRIPT_RE = re.compile(
    rb'(?:<script(?:\s+nonce="[A-Za-z0-9+/=_-]*")?\s+src="/rental-clock\.js"></script>)+(?=</head>)',
    re.IGNORECASE,
)


def canonical_html_hashes(raw: bytes) -> set[str]:
    """Return exact SHA-256 plus digest after stripping gateway's /rental-clock.js injection."""
    digests = {hashlib.sha256(raw).hexdigest()}
    stripped = _GATEWAY_CLOCK_SCRIPT_RE.sub(b"", raw, count=1)
    if stripped != raw:
        digests.add(hashlib.sha256(stripped).hexdigest())
    return digests


def document_hashes(file):
    """Recognise original bytes inside an accessible .eml as well as direct files.

    The caller must check the outer file's recipient permission first. This also
    handles non-native channels and preserved nonempty envelopes from older runs.
    """
    try:
        items = expand_attachments([file])
    except (ValueError, KeyError, TypeError):
        return set()
    digests = set()
    for item in items:
        digests.update(canonical_html_hashes(base64.b64decode(item["data"])))
    return digests
