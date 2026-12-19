"""The venue review contract, assessment anchors, and publication decision."""

DIMENSIONS = (
    "originality",
    "soundness",
    "significance",
    "experimental_sufficiency",
    "fair_comparison",
    "statistical_rigor",
    "reproducibility_integrity",
    "presentation",
    "limitations",
)
RECOMMENDATION_GUIDE = """Overall recommendation anchors (1-6; not an average of dimensions):
1 Strong reject: negligible established new scientific knowledge, or a
  fundamental validity/presentation failure prevents assessment. Correct code,
  honest reporting and reproducible arithmetic do not rescue a course-report
  reproduction, routine derivation or unmotivated mathematical exercise.
2 Reject: competent work, but sufficiently original and significant knowledge
  has not been established. A new restriction, identifiable formal difference,
  toy counterexample or conceivable diagnostic use does not by itself clear
  the bar. Acceptance needs substantial new scientific work or evidence.
3 Weak reject: a sufficiently ORIGINAL and scientifically VALUABLE core is
  established, but a specific major weakness prevents publication. Identify
  both that core and the decisive remaining gap. This is not a consolation
  score for an incremental result whose importance is still speculative.
4 Weak accept: an affirmative main-conference publication case is established.
  Identify the nontrivial new knowledge beyond the closest work, why the
  question matters, its demonstrated consequence, and why the strongest
  competent alternative does not remove that contribution. All nine bars
  must be met and remaining repairs limited. A tie with a simple strong
  baseline defeats an empirical-superiority case; any remaining theory must
  independently justify publication. If a necessary premise is untested or
  merely conjectured, mark the affected dimension below the bar and reject.
5 Accept: a convincing original contribution, substantial scientific/practical
  value, strong comparative evidence and a professional, self-contained paper.
6 Strong accept: an exceptional advance with unusually compelling evidence,
  insight and significance. Good bookkeeping alone never earns this score.
If originality or significance is below the bar, the recommendation is at most
2. Explain whether the work deserves 1 or 2 using the actual content. Strong
negative findings can qualify when they establish a previously unestablished,
useful mechanism or boundary, test competing explanations and validate what
others can reuse; an expected slowdown on one familiar configuration is not
automatically such a finding. Do not target any predetermined paper score.
Use the same overall anchors in both rounds. Judge the revised paper on its
current contribution and evidence. Assess issue resolutions separately. A
correction can remove an objection while the absolute recommendation stays
the same or falls. To raise the recommendation, identify the evidence that
changes the publication case and meets the higher anchor.
Keep the card focused: summary at most 180 words, each dimension rationale at
most 120 words, each issue request at most 90 words and each resolution rationale
at most 80 words. Cite precise observations instead of reprinting whole prior
reviews. Brevity must preserve every prior issue and its evidence-based verdict.
"""
DIMENSION_GUIDE = """Dimension anchors (1-5):
1 absent, fundamentally invalid or unusable; 2 a major weakness/below the bar;
3 the demanding main-conference scientific threshold is established;
4 strong; 5 exceptional. A 3 is not credit for some work or some difference.
Set meets_bar to true exactly for ratings 3-5. Assess each requirement separately;
excellent reproducibility cannot compensate for missing novelty or significance.
Originality: establish a substantial, nontrivial delta from the closest primary
work, including relevant work in adjacent fields. Try a reduction, standard
composition or elementary derivation before granting 3. Different notation,
optimization variables, an added restriction or absence of an identical theorem
does not establish adequate novelty. A routine application of known machinery
or a new toy instance remains below the bar without a substantive advance.
Soundness: the central argument and empirical/theoretical conclusions follow
from the evidence. Disclaiming unsupported claims is necessary but does not
create a supported contribution.
Significance: establish an important scientific consequence at the claimed
scope, not a plausible future user or merely detectable effect. Justify new
constraints against the assumed information and simplest available remedy.
For theory, establish the meaningful question and nontrivial intellectual
advance; hardware benefit is not mandatory. A conjectural use, artificial
budget with no established importance, or weak-control gain cannot earn 3.
Experimental sufficiency: the evidence establishes the main claim against its
alternatives. Empirical claims need relevant baselines, controls, coverage and
repeated measurements. A theoretical claim can satisfy this dimension through
complete nontrivial proofs and discriminating mathematical comparisons, without
experiments. Neither demand an arbitrary model count nor excuse an underpowered
empirical claim as a single-GPU hardware limit.
Fair comparison: compare the same objectives and admissible assumptions; for
empirical work, match inputs, output behavior, tuning, precision and full costs.
Inspect the strongest relevant competitor and simpler matched alternatives,
including mathematical predecessors for theory. Mechanism-isolating controls
cannot replace competitive baselines. State whether ties or losses remove the
main claim.
Statistical rigor: correct units of replication, uncertainty, tuning/test
separation, multiplicity and disclosed selections where empirical claims apply.
For exact theoretical analysis, assess the relevant assumptions and deterministic
justification and state why empirical statistics are unnecessary. Irrelevant
statistical requirements are not a reason for a low rating; no applicable data
is also not automatic strong statistical evidence.
Reproducibility/integrity: native code and raw records support the paper, with
traceable provenance, correct citations and feasible reproduction instructions.
Presentation: a coherent conference paper with an explicit contribution, precise
method, substantive related-work comparison and a self-contained scientific
argument, with proofs or experiments appropriate to its claims.
Inspect rendered pages and figures, not text alone: axes, legends, uncertainty,
captions, tables, layout and scientific interpretation must be useful and clear.
A template, fluent prose or a few decorative plots does not meet this bar.
Figure count alone is neither a merit nor a defect.
Limitations: scope, failed tests and threats are specific and honest; listing
many caveats does not rescue a scientifically empty central claim.
For a revision, evaluate the resulting contribution again. Correcting a claim
can resolve that particular issue while leaving novelty/significance below the
bar. A rebuttal is not successful merely because every issue ID has an answer.
"""


def validate_card(card, role, targets, prior=()):
    if not isinstance(card, dict) or set(card) != {
        "reviewer_id",
        "summary",
        "dimensions",
        "recommendation",
        "issues",
        "resolutions",
    }:
        required = {
            "reviewer_id",
            "summary",
            "dimensions",
            "recommendation",
            "issues",
            "resolutions",
        }
        if isinstance(card, dict):
            raise ValueError(
                "Review card fields differ: missing="
                + str(sorted(required - set(card)))
                + ", extra="
                + str(sorted(set(card) - required))
            )
        raise ValueError("Review card must be an object")
    if card.get("reviewer_id") != role:
        raise ValueError("Review card reviewer_id must be " + role)
    if not isinstance(card.get("dimensions"), dict) or set(card["dimensions"]) != set(
        DIMENSIONS
    ):
        actual = (
            set(card["dimensions"])
            if isinstance(card.get("dimensions"), dict)
            else set()
        )
        raise ValueError(
            "Scientific dimension keys differ: missing="
            + str(sorted(set(DIMENSIONS) - actual))
            + ", extra="
            + str(sorted(actual - set(DIMENSIONS)))
        )

    def evidence(items):
        if not isinstance(items, list) or not items:
            raise ValueError("Evidence citations are required")
        for item in items:
            if (
                isinstance(item, dict)
                and isinstance(item.get("target"), str)
                and item["target"] not in targets
            ):
                raise ValueError(
                    "Evidence citation target was not inspected or is absent: "
                    + item["target"][:300]
                )
            if (
                not isinstance(item, dict)
                or set(item) != {"target", "location", "support"}
                or not isinstance(item.get("target"), str)
                or item.get("target") not in targets
                or not all(
                    isinstance(item.get(k), str) and item[k].strip()
                    for k in ("location", "support")
                )
            ):
                raise ValueError("Invalid or absent evidence citation")

    for name, item in card["dimensions"].items():
        if (
            not isinstance(item, dict)
            or set(item) != {"rating", "meets_bar", "rationale", "evidence"}
            or type(item.get("rating")) is not int
            or not 1 <= item["rating"] <= 5
            or type(item.get("meets_bar")) is not bool
            or not isinstance(item.get("rationale"), str)
            or not item["rationale"].strip()
        ):
            raise ValueError("Invalid scientific dimension assessment")
        if item["meets_bar"] != (item["rating"] >= 3):
            raise ValueError(
                f"{name}: meets_bar must agree with the 1-5 dimension anchors"
            )
        evidence(item.get("evidence"))
    if (
        type(card.get("recommendation")) is not int
        or not 1 <= card["recommendation"] <= 6
        or not isinstance(card.get("summary"), str)
        or not card["summary"].strip()
    ):
        raise ValueError("Invalid conference recommendation")
    if card["recommendation"] > 2 and any(
        not card["dimensions"][name]["meets_bar"]
        for name in ("originality", "significance")
    ):
        raise ValueError(
            "Recommendation contradicts the scientific anchors: below-bar "
            "originality or significance requires recommendation 1 or 2. "
            "Reassess the evidence; do not inflate dimension ratings to fit a score."
        )
    if card["recommendation"] >= 4 and not all(
        item["meets_bar"] for item in card["dimensions"].values()
    ):
        raise ValueError("An accept recommendation requires all nine scientific bars")
    if not isinstance(card["issues"], list) or not isinstance(
        card["resolutions"], list
    ):
        raise ValueError("Scientific issues and resolutions must be lists")
    ids = set()
    for issue in card["issues"]:
        if not isinstance(issue, dict) or set(issue) != {
            "id",
            "severity",
            "request",
            "evidence",
        }:
            raise ValueError("Invalid scientific issue fields")
        key = issue["id"]
        if not isinstance(key, str) or not key.startswith(role + "-"):
            raise ValueError("New issue ids must start with " + role + "-")
        if key in ids:
            raise ValueError("New issue ids must be unique within the card")
        if (
            not isinstance(issue.get("severity"), str)
            or issue["severity"] not in {"minor", "major", "critical"}
            or not isinstance(issue.get("request"), str)
            or not issue["request"].strip()
        ):
            raise ValueError("Invalid scientific issue")
        ids.add(key)
        evidence(issue.get("evidence"))
    expected = {i["id"] for i in prior}
    resolutions = card.get("resolutions", [])
    if (
        len(resolutions) != len(expected)
        or any(
            not isinstance(r, dict) or not isinstance(r.get("issue_id"), str)
            for r in resolutions
        )
        or {r.get("issue_id") for r in resolutions} != expected
    ):
        raise ValueError(
            "Every prior issue requires a resolution; issue_id values must match exactly: "
            + str(sorted(expected))
            + "; initial reviews require an empty resolutions list"
        )
    for resolution in resolutions:
        if (
            set(resolution) != {"issue_id", "resolved", "rationale", "evidence"}
            or type(resolution.get("resolved")) is not bool
            or not isinstance(resolution.get("rationale"), str)
            or not resolution["rationale"].strip()
        ):
            raise ValueError("Invalid issue resolution")
        evidence(resolution.get("evidence"))
    return card


def decision(reviews, initial):
    available = [r["card"] for r in reviews if r["state"] == "completed"]
    complete = (
        len(available) == 3
        and len(initial) == 3
        and all(r["state"] == "completed" for r in initial)
    )
    critical = {
        issue["id"]
        for row in initial
        if row.get("card")
        for issue in row["card"]["issues"]
        if issue["severity"] == "critical"
    }
    unresolved = sorted(
        issue_id
        for issue_id in critical
        if sum(
            any(
                r["issue_id"] == issue_id and not r["resolved"]
                for r in c["resolutions"]
            )
            for c in available
        )
        >= 2
    )
    accepted = (
        complete
        and not unresolved
        and sum(c["recommendation"] >= 4 for c in available) >= 2
    )
    return {
        "decision": (
            "accept"
            if accepted
            else "reject" if complete else "pending_incomplete_review"
        ),
        "academic_evaluation_complete": complete,
        **({"unresolved_critical_issue_ids": unresolved} if unresolved else {}),
    }
