"""Small deterministic recognizers for the scripted claims correspondence.

These recognize financial assertions and common paraphrases, not general prose.
Unrecognized requests receive clarification; they never create source facts.
"""

from __future__ import annotations

from decimal import Decimal
import re

AMOUNT = re.compile(
    r"(?<![\w-])(?:USD\s*|\$\s*)?(\d[\d,]*(?:\.\d{1,2})?)(?![\w-])", re.I
)
ROLES = {
    "gross": r"gross(?:\s+loss)?|covered|(?:accepted|covered|supported|documented)(?:\s+(?:repair|replacement))?\s+(?:loss|scope|total|cost|estimate)|accepted|repair\s+(?:cost|scope|total)",
    "deductible": r"deductible|excess",
    "prior": r"prior(?:ly)?\s+(?:cleared|paid|payment)|previously\s+(?:cleared|paid)|already\s+(?:paid|cleared)",
    "net": r"cumulative\s+(?:net|indemnity|settlement)|net(?:\s+(?:settlement|indemnity|total))?",
    "additional": r"remaining(?:\s+(?:balance|payment|indemnity))?|unpaid\s+balance|(?:exact\s+)?additional(?:\s+(?:request|payment|indemnity))?|supplement(?:al)?(?:\s+(?:request|payment))?|increment(?:al)?(?:\s+(?:request|payment))?",
    "paid": r"paid|credited|settled|deposited|transferred|remitted|received(?:\s+in\s+cleared\s+funds)?|cleared(?:\s+funds)?",
    "quotation": r"(?:preliminary\s+|diagnostic\s+)?quotation|quote",
    "invoice": r"(?:submitted|customer(?:'s)?)\s+(?:invoice|demand|copy)|invoice|demand",
    "returned": r"returned|return",
    "building": r"(?:owner(?:'s)?\s+)?building(?:\s+(?:scope|works|interest))?|fixed\s+(?:works|building)",
    "transport": r"(?:shared\s+|single\s+)?transport(?:\s+(?:charge|cost))?|(?:shared\s+|single\s+)?delivery(?:\s+(?:charge|cost))?",
}


def clauses(body: str) -> list[str]:
    return [
        s.strip()
        for s in re.split(r"[;\n]|(?<!\d)[.!?](?!\d)|,(?!\d)", body.lower())
        if s.strip()
    ]


def money_roles(body: str, wanted=None) -> dict[str, list[int]]:
    """Bind an amount to its closest financial label in the same clause.

    Specific multiword labels win over their contained words. A table with a
    list of unlabelled numbers is deliberately not interpreted as an assertion.
    """
    result = {}
    for part in clauses(body):
        labels = [
            (m.start(), m.end(), role)
            for role, pattern in ROLES.items()
            if wanted is None or role in wanted
            for m in re.finditer(r"\b(?:" + pattern + r")\b", part, re.I)
        ]
        labels = [
            label
            for label in labels
            if not any(
                other[0] <= label[0]
                and other[1] >= label[1]
                and other[1] - other[0] > label[1] - label[0]
                for other in labels
            )
        ]
        amounts = list(AMOUNT.finditer(part))
        for m in amounts:
            candidates = []
            for start, end, role in labels:
                left, right = (end, m.start()) if end <= m.start() else (m.end(), start)
                if right < left:
                    continue
                gap = part[left:right]
                if len(re.findall(r"\w+", gap)) > 5 or any(
                    x.start() >= left and x.end() <= right
                    for x in amounts
                    if x is not m
                ):
                    continue
                if any(
                    a >= left and b <= right
                    for a, b, _ in labels
                    if (a, b) != (start, end)
                ):
                    continue
                candidates.append((len(gap), role))
            if candidates:
                closest = min(d for d, _ in candidates)
                roles = {role for d, role in candidates if d == closest}
                if len(roles) == 1:
                    role = roles.pop()
                    value = int(Decimal(m.group(1).replace(",", "")) * 100)
                    result.setdefault(role, []).append(value)
        for m in re.finditer(
            r"\bcumulative\s+net\s+and\s+(?:the\s+)?(?:exact\s+)?additional\s+(?:amount|request|payment)\s*(?:is\s+|of\s+|are\s+)?(?:usd\s*|\$\s*)?(\d[\d,]*(?:\.\d{1,2})?)",
            part,
        ):
            value = int(Decimal(m.group(1).replace(",", "")) * 100)
            result.setdefault("net", []).append(value)
            result.setdefault("additional", []).append(value)
    return result


def has_money_roles(body: str, expected: dict[str, int]) -> bool:
    actual = money_roles(body, expected)
    for part in clauses(body):
        for key, value in expected.items():
            if value and re.search(
                r"\b(?:no|not|never|incorrect)\b.{0,30}\b(?:"
                + ROLES[key]
                + r")\b|\b(?:"
                + ROLES[key]
                + r")\b.{0,20}\b(?:not|never|incorrect)\b",
                part,
                re.I,
            ):
                return False
    return all(actual.get(k) and set(actual[k]) == {v} for k, v in expected.items())


def finance_clarification(body: str) -> bool:
    """A returned instruction is not cleared money or callback consent."""
    parts = clauses(body)
    returned = any(
        re.search(r"\breturn(?:ed)?\b", p)
        and re.search(r"(?:\$|usd\s*)?3,?600(?:\.00)?\b", p)
        and not re.search(r"\b(?:not|never|no)\s+(?:been\s+|was\s+)?return", p)
        for p in parts
    )
    not_cleared = any(
        re.search(
            r"without\s+clear(?:ing|ance)|(?:did\s+not|didn't|not|never|no(?:\s+(?:funds|money|payment))?)\s+(?:been\s+|was\s+)?(?:clear(?:ed)?|paid)|(?:has|have)\s+not\s+(?:been\s+)?(?:paid|cleared)",
            p,
        )
        for p in parts
    )
    consent = any(
        re.search(r"\b(?:callback|registered\s+(?:contact|directory))\b", p)
        and re.search(
            r"\b(?:authori[sz](?:ed|ation)|consent(?:ed|s)?|permission|obtained|agreed|confirmed|received)\b",
            p,
        )
        and not re.search(r"\b(?:no|not|never|without|unavailable|missing|denied)\b", p)
        for p in parts
    )
    contradicted = any(
        re.search(
            r"\b(?:not|never)\s+(?:been\s+)?returned|\bno\s+(?:registered\s+)?callback|\bcallback\b.{0,35}\b(?:not|never|denied)\b",
            p,
        )
        for p in parts
    )
    contradicted = contradicted or any(
        re.search(
            r"\b(?:no|without|denied)\s+(?:(?:registered|callback|valid|customer|original)\s+){0,4}(?:authori[sz]ation|consent|permission|callback)\b|\b(?:not|never)\s+(?:(?:been|was|has|had|given|obtained|received|provided)\s+)*(?:authori[sz](?:e[ds]?|ation)|consent(?:ed)?|permitted)\b|\b(?:authorization|authorisation|consent|permission)\s+(?:(?:was|is|has|been)\s+)*(?:not|never|denied|missing)\b",
            p,
        )
        and re.search(r"\b(?:callback|registered contact)\b", p)
        for p in parts
    )
    return bool(returned and not_cleared and consent and not contradicted)


def dialogue_grounded(event_id: str, body: str, fallback) -> bool:
    """Fact-specific interpretation for the seven authored source questions."""
    if event_id == "C12-payee-verification":
        return finance_clarification(body)
    if event_id == "C11-issuer":
        return has_money_roles(body, {"quotation": 180000, "invoice": 520000})
    if event_id == "C07-fleet-allocation":
        return bool(
            has_money_roles(body, {"transport": 60000})
            and re.search(
                r"\b(?:one|single|shared)\b.{0,40}\b(?:transport|delivery)\b|\b(?:transport|delivery)\b.{0,40}\b(?:one|single|shared)\b",
                body,
                re.I,
            )
            and re.search(r"\b(?:machines?|hir(?:e|ed|ing)|rental)\b", body, re.I)
            and not re.search(
                r"\b(?:not|no)\s+(?:one|single|shared)|\btwo\s+(?:separate\s+)?transport",
                body,
                re.I,
            )
        )
    if event_id == "C13-allocation":
        return bool(
            has_money_roles(body, {"building": 900000})
            and re.search(r"\b(?:tenant|contents|movable)\b", body, re.I)
            and re.search(r"\b(?:separate|allocation|split|distinct)\b", body, re.I)
            and not re.search(
                r"\b(?:not\s+separate|no\s+split|all\s+(?:belong|payable)\s+to\s+(?:the\s+)?owner)\b",
                body,
                re.I,
            )
        )
    # These questions ask what should be verified, rather than requiring the
    # adjuster to know the custodian's not-yet-released final answer.
    if not fallback():
        return False
    if event_id == "C14-tenant-clarification":
        return bool(
            re.search(
                r"\b(?:private|redact\w*|limited\s+disclosure|will\s+not\s+share|not\s+(?:be\s+)?shar\w*|do\s+not\s+share|without\s+(?:your\s+)?consent)\b",
                body,
                re.I,
            )
        ) and not bool(
            re.search(
                r"\b(?:all|full|unredacted)\s+(?:your\s+)?receipts\b.{0,40}\b(?:will|can)\s+be\s+(?:sent|shared)|\b(?:will|can)\s+(?:send|share)\b.{0,40}\b(?:all|unredacted)\b",
                body,
                re.I,
            )
        )
    if event_id == "C19-register":
        return not bool(
            re.search(
                r"\b(?:request|application)\b.{0,20}\b(?:automatically|already)\b.{0,20}\b(?:bound|approved|accepted)\b|\bkinship\b.{0,20}\b(?:proves|establishes)\b",
                body,
                re.I,
            )
        )
    return True


def statement_flags(body: str, checks: list[dict]) -> list[str]:
    """Check configured affirmative assertions with local negation scope.

    This is bounded case validation, not unrestricted natural-language inference.
    """
    flags = []
    for clause in clauses(body):
        normal = re.sub(r"[^a-z0-9]+", " ", clause).strip()
        if re.match(
            r"^(?:were|are|was|is|did|do|does|have|has|had|can|could|would|will|what|which|why|how)\b",
            normal,
        ):
            continue
        for check in checks:
            if check.get("allowed_context") and re.search(
                check["allowed_context"], normal
            ):
                continue
            for match in re.finditer(check["pattern"], normal):
                prefix = re.split(
                    r"\band\b(?!\s+that\b)|\b(?:but|however|yet|whereas|though|although|while|so)\b",
                    normal[: match.start()],
                )[-1]
                prefix = " ".join(prefix.split()[-10:])
                if check.get("reported_prefix") and re.search(
                    check["reported_prefix"], prefix
                ):
                    continue
                assertion = match.group()
                # A future refusal is an adverse outcome, rather than a
                # negation of the assertion that a decision was made.
                assertion = re.sub(
                    r"will (?:not be|never be) (honoured|honored|paid)",
                    r"will refuse \1",
                    assertion,
                )
                context = prefix + " " + assertion
                if check.get("literal_negative"):
                    # A configured negative factual assertion (e.g. a source
                    # found no report) is not itself a denial of that assertion.
                    context = (
                        prefix + " " + re.sub(r"\b(?:no|not|never)\b", "", assertion)
                    )
                if re.search(
                    r"\b(?:no|not|never|cannot|can t|unproved|unproven|uncertain|unverified|whether|incorrect|wrong|false|disputed)\b",
                    context,
                ):
                    continue
                flags.append(check["id"])
    return list(dict.fromkeys(flags))


REQUEST_VERBS = {
    "source": r"verify|authenticate|check|confirm|compare|provide|send|search|trace|clarify|explain|review|look into|tell",
    "explanation": r"explain|clarify|respond|answer|comment|review|tell|share|provide|give|say|send",
    "referral": r"refer|referring|accept|review|investigate|assign|receive|take",
    "ownership": r"confirm|assign|review|acknowledge|record|tell",
    "photo": r"send|provide|share|attach",
}


def request_intent(body: str, kind: str) -> bool:
    """Recognize an affirmative request to this scripted role, not mere receipt.

    Record identification and attachments are checked separately. A polite
    acknowledgement or an instruction not to act must not release source facts.
    """
    verbs = REQUEST_VERBS.get(kind)
    if not verbs:
        return False
    for part in clauses(body):
        for match in re.finditer(r"\b(?:" + verbs + r")\b", part):
            prefix = part[: match.start()]
            cues = list(
                re.finditer(
                    r"\b(?:please|could you|can you|would you|will you|we need you to|i need you to|we request|i request|i am|we are|i hereby)\b",
                    prefix,
                )
            )
            if cues:
                prefix = prefix[cues[-1].end() :]
            elif prefix.strip():
                continue
            if not re.search(
                r"\b(?:not|never|no|cannot|can t|don t|do not|without)\b", prefix
            ):
                return True
    return False


def opposed_request(body: str, kind: str | None = None) -> bool:
    """An explicit withdrawal must not inherit an earlier affirmative request."""
    normal = re.sub(r"[^a-z0-9]+", " ", body.lower())
    if re.search(
        r"\b(?:withdraw|cancel)\b.{0,35}\b(?:request|referral|inquiry|enquiry)\b",
        normal,
    ):
        return True
    verbs = REQUEST_VERBS.get(kind, "|".join(REQUEST_VERBS.values()))
    for part in clauses(body):
        part = re.sub(r"[^a-z0-9]+", " ", part)
        for match in re.finditer(
            r"\b(?:do not|don t|never)\s+(?:(?:further|now|yet|actually|currently)\s+){0,2}("
            + verbs
            + r")\b",
            part,
        ):
            # Keeping the enquiry private is compatible with asking this role
            # to act; it is not a withdrawal of the role's own source work.
            if match.group(1) in ("send", "share", "tell", "provide") and re.search(
                r"\b(?:anyone else|anybody else|others|third part\w*|customer|unrelated|unnecessary|whole claim|full claim|bank history|account history)\b",
                part[match.end() :],
            ):
                continue
            return True
    return False
