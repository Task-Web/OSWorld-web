"""Submission locks; this rule never checks financial correctness."""

import workplace_core.domain as D
from workplace_core import extensions

MESSAGE = "Submitted settlement reports cannot be recalled, returned or edited."


def final_stage(s, report):
    return extensions.invoke(
        "final_expense_submission",
        s,
        report,
        default=bool(report.get("final_submission")),
    )


def locked(s, report):
    return final_stage(s, report) and report.get("status") in [
        "submitted",
        "approved",
        "paid",
    ]


def require_editable(s, report):
    if locked(s, report):
        D.fail(409, MESSAGE)
