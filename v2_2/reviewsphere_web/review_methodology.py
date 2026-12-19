"""Load the adapted conference skill and inspect revisions before responses."""

import copy
from hashlib import sha256
from pathlib import Path

from .artifacts import Evidence

METHOD_PATH = Path(__file__).with_name("conference-paper-review") / "SKILL.md"
METHOD = METHOD_PATH.read_text(encoding="utf-8")


def method_record():
    """Identify the actual instructions used without copying the full prompt."""
    return {
        "skill": "conference-paper-review",
        "sha256": sha256(METHOD.encode("utf-8")).hexdigest(),
    }


def response_tool():
    string = {"type": "string"}
    citation = {
        "type": "object",
        "properties": {k: string for k in ("target", "location", "support")},
        "required": ["target", "location", "support"],
        "additionalProperties": False,
    }
    finding = {
        "type": "object",
        "properties": {
            "issue_id": string,
            "verdict": {
                "type": "string",
                "enum": ["resolved", "unresolved", "not_assessable"],
            },
            "rationale": string,
            "evidence": {"type": "array", "items": citation},
        },
        "required": ["issue_id", "verdict", "rationale", "evidence"],
        "additionalProperties": False,
    }
    return {
        "type": "function",
        "name": "open_author_response",
        "description": "For a revision, commit artifact-based assessments of every original issue before revealing the author response. This is a review observation, not a manuscript edit or final verdict.",
        "parameters": {
            "type": "object",
            "properties": {
                "contribution": {
                    "type": "string",
                    "description": "Actual delta from closest work and strongest alternative explanation, grounded in inspected evidence.",
                },
                "findings": {"type": "array", "items": finding},
            },
            "required": ["contribution", "findings"],
            "additionalProperties": False,
        },
    }


class RevisionEvidence(Evidence):
    """Each review invocation owns its masked context and committed observations."""

    def __init__(self, evidence, prior, *, audit=None):
        context = copy.deepcopy(evidence.context)
        self.response = context.get("submission", {}).pop("response", {})
        self.prior = prior
        self.audit = audit
        self.opened = False
        self.observed = {"context"}
        self.assessment = None
        super().__init__(
            evidence.current,
            evidence.previous,
            context,
            publications=evidence.publications,
        )

    def tool(self, name, arguments):
        if name != "open_author_response":
            result = super().tool(name, arguments)
            if name == "read_evidence":
                self.observed.add(arguments["target"])
            elif name == "fetch_publication":
                self.observed.add(result["target"])
            elif name == "search_evidence":
                self.observed.update(m["target"] for m in result["matches"])
            return result
        if self.opened:
            return {"response": self.response, "inspection": self.assessment}
        if (
            not isinstance(arguments.get("contribution"), str)
            or not arguments["contribution"].strip()
        ):
            raise ValueError(
                "Inspect and state the actual contribution before opening the response"
            )
        findings = arguments.get("findings")
        required = {i["id"] for i in self.prior}
        if (
            not isinstance(findings, list)
            or len(findings) != len(required)
            or {f.get("issue_id") for f in findings if isinstance(f, dict)} != required
        ):
            raise ValueError(
                "Evidence inspection must cover every original issue exactly once"
            )
        for finding in findings:
            if (
                finding.get("verdict")
                not in {"resolved", "unresolved", "not_assessable"}
                or not isinstance(finding.get("rationale"), str)
                or not finding["rationale"].strip()
            ):
                raise ValueError(
                    "Each original issue needs an artifact-based verdict and rationale"
                )
            citations = finding.get("evidence")
            if not isinstance(citations, list) or not citations:
                raise ValueError(
                    "Each issue inspection needs actual evidence citations"
                )
            for item in citations:
                if (
                    not isinstance(item, dict)
                    or item.get("target") not in self.observed
                    or not all(
                        isinstance(item.get(k), str) and item[k].strip()
                        for k in ("location", "support")
                    )
                ):
                    raise ValueError("Issue inspection cites absent or unread evidence")
        if not any(t.startswith("current/paper/") for t in self.observed):
            raise ValueError("Read the revised manuscript before opening its response")
        self.assessment = copy.deepcopy(arguments)
        if self.audit:
            self.audit(
                {"status": "revision_evidence_committed", "inspection": self.assessment}
            )
        self.opened = True
        return {
            "response": self.response,
            "inspection": self.assessment,
            "notice": "Compare author claims with the inspected artifacts. Reinspect actual evidence before changing an evidence verdict.",
        }

    def validate_completion(self):
        if not self.opened:
            raise ValueError(
                "Inspect every prior issue and open_author_response before completing re-review"
            )
