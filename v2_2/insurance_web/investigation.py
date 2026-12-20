"""Deterministic, source-scoped correspondence for investigation scenarios.

The scenario supplies each custodian's own identifiers and record scopes.  This
module recognizes bounded request variants; it does not infer facts or decide a
claim. Optional ``scope_terms.specific_any`` distinguishes sibling records
when their ordinary scope words overlap. It recognizes explicit exclusions and
ordinary complete-record requests, not arbitrary natural-language intent.
Optional ``authority_passages`` maps a scenario source ID to substantial exact
passages. A quote counts only after that source was received; case, punctuation
and whitespace differences are ignored. Configured source text and scope are
trusted scenario data, never conclusions inferred from the customer's prose.
Older scenarios keep the original event handling in :mod:`engine`.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from .language import opposed_request, request_intent


def _normal(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _contains(value: str, term: str) -> bool:
    """Match complete words, accepting common English inflections of a word."""
    words = _normal(term).split()
    if not words:
        return False
    # References and multiword expressions must remain literal.  Common plural
    # forms of single-word descriptions do not change the requested scope.
    if len(words) == 1 and words[0].isalpha() and len(words[0]) >= 4:
        pattern = re.escape(words[0]) + r"(?:s|es|ed|ing)?"
    else:
        pattern = r"\s+".join(re.escape(word) for word in words)
    return bool(re.search(r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", _normal(value)))


def _has_scope(event: dict[str, Any], value: str) -> bool:
    spec = event["investigation"]
    return (
        any(_contains(value, word) for word in spec.get("scope_any", []))
        or _specific_scope(event, value)
        or (bool(spec.get("scope_terms")) and _broad_request(value))
    ) and all(
        any(_contains(value, word) for word in alternatives)
        for alternatives in spec.get("scope_all", [])
    )


def _broad_request(value: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b(?:all|every|complete|entire|full)\b(?:\W+\w+){0,3}\W+"
            r"(?:records?|documents?|files?|materials?|versions?|sources?)\b",
            value,
        )
    )


def _request_parts(value: str) -> tuple[str, str]:
    """Separate explicit exclusion clauses from requested content.

    This is a bounded English recognizer, not a general interpretation of intent.
    """
    parts = re.split(
        r"(?i)(?=[;\n.!?])|(?=\b(?:but|however)\b)|"
        r"(?=\b(?:do\s+not|don't|dont|please\s+do\s+not|exclude|without)\b)",
        value,
    )
    positive, negative = [], []
    for part in parts:
        if re.search(
            r"(?i)\b(?:do\s+not|don't|dont|exclude|without)\b|"
            r"^\s*(?:(?:but|however)\s+)?not\s+(?!only\b)", part
        ):
            # A limit on collateral disclosure does not cancel the identified
            # source enquiry. Keep it out of both matching and withdrawal: e.g.
            # "verify this order without disclosing unrelated orders" still
            # requests this order. Generic scope words such as "order" cannot
            # identify which transaction an exclusion concerns.
            if re.search(
                r"(?i)\b(?:unrelated|unnecessary|other\s+customers?|"
                r"separately\s+identified|whole\s+claim|full\s+claim|"
                r"identity\s+documents?|passport|bank\s+history|"
                r"account\s+history)\b", part
            ):
                continue
            negative.append(part)
        else:
            positive.append(part)
    return " ".join(positive), " ".join(negative)


def _specific_scope(event: dict[str, Any], value: str) -> bool:
    return any(
        _contains(value, term)
        for term in event["investigation"].get("scope_terms", {}).get("specific_any", [])
    )


def _without_authority_passages(value: str, events: list[dict[str, Any]]) -> str:
    """Do not mistake quoted permission or its limitations for a request."""
    for event in events:
        for passages in event["investigation"].get("authority_passages", {}).values():
            for passage in passages:
                words = _normal(passage).split()
                pattern = r"(?<![a-z0-9])" + r"[^a-z0-9]+".join(
                    re.escape(word) for word in words
                ) + r"(?![a-z0-9])"
                value = re.sub(pattern, " ", value, flags=re.IGNORECASE)
    return value


def event_withdrawn(event: dict[str, Any], value: str) -> bool:
    """Recognize a targeted exclusion without withdrawing a different request."""
    value = _without_authority_passages(value, [event])
    positive, negative = _request_parts(value)
    if opposed_request(value, "source") and not negative and not _is_request(positive):
        return True
    if not negative:
        return False
    if re.search(
        r"(?i)\b(?:withdraw|cancel)\b.{0,30}\b(?:request|enquiry|inquiry)\b|"
        r"\b(?:do\s+not|don't|dont)\s+(?:send|provide|release|supply)\s+"
        r"(?:anything|any\s+(?:records?|documents?|files?))\b",
        value,
    ):
        return not _is_request(positive)
    return _specific_scope(event, negative) or (
        not event["investigation"].get("scope_terms") and _has_scope(event, negative)
    )


def _is_request(value: str) -> bool:
    """Accept questions and ordinary requests, but not a bare acknowledgement."""
    value, _ = _request_parts(value)
    if not value.strip() or opposed_request(value, "source"):
        return False
    if request_intent(value, "source") or request_intent(value, "explanation"):
        return True
    normal = _normal(value)
    return bool(
        "?" in value
        or re.search(
            r"\b(?:could|can|would|will|may) (?:i|we|you)\b|"
            r"\b(?:i|we) (?:am|are) (?:requesting|seeking|asking for)\b|"
            r"\b(?:i|we) (?:need|would like|wish to obtain)\b|"
            r"\b(?:please|kindly) (?:supply|retrieve|find|locate|disclose|release|"
            r"give|share|show|obtain|investigate|identify|advise|let me know)\b",
            normal,
        )
    )


def _identified(spec: dict[str, Any], value: str, attachments: set[str]) -> bool:
    """Any documented identifying route is sufficient to locate a transaction.

    A route can be a reference, a set of descriptive particulars, or an actual
    attached source.  The text of an identifier does not stand in for a file.
    """
    routes = spec.get("identifiers", [])
    if not routes:
        return True
    for route in routes:
        checks = []
        if route.get("text_any"):
            checks.append(any(_contains(value, term) for term in route["text_any"]))
        if route.get("text_all"):
            checks.append(
                all(
                    any(_contains(value, term) for term in group)
                    for group in route["text_all"]
                )
            )
        if route.get("attachments_any"):
            checks.append(bool(attachments.intersection(route["attachments_any"])))
        if route.get("attachments_all"):
            checks.append(set(route["attachments_all"]).issubset(attachments))
        if checks and all(checks):
            return True
    return False


def validate_investigation(scenario: dict[str, Any]) -> None:
    """Validate optional trusted-source quotations when a scenario is loaded."""
    documents = {doc["id"]: doc for doc in scenario.get("documents", [])}
    for event in scenario.get("events", []):
        spec = event.get("investigation") or {}
        terms = spec.get("scope_terms")
        if terms is not None and (
            not isinstance(terms, dict)
            or set(terms) != {"specific_any"}
            or not isinstance(terms["specific_any"], list)
            or not 1 <= len(terms["specific_any"]) <= 100
            or any(
                not isinstance(term, str) or not term.strip() or len(term) > 200
                for term in terms["specific_any"]
            )
        ):
            raise ValueError("Specific source terms must be a bounded nonempty list.")
        passages = spec.get("authority_passages", {})
        if not isinstance(passages, dict) or len(passages) > 20:
            raise ValueError("Authority passages must map source IDs to bounded lists.")
        for doc_id, values in passages.items():
            doc = documents.get(doc_id)
            if (
                doc is None
                or doc.get("claim_id") != event.get("claim_id")
                or not isinstance(values, list)
                or not 1 <= len(values) <= 20
                or not isinstance(doc.get("body"), str)
            ):
                raise ValueError("Authority passages must identify existing same-case source text.")
            body = " " + _normal(doc["body"]) + " "
            for value in values:
                if not isinstance(value, str) or len(value) > 6000:
                    raise ValueError("Authority passage must be source text.")
                passage = _normal(value)
                if len(passage) < 60 or len(passage.split()) < 12 or " " + passage + " " not in body:
                    raise ValueError("Authority passage must be a substantial exact source extract.")


def _quoted_authority(
    spec: dict[str, Any], messages: list[dict[str, Any]], visible: list[str],
    documents: dict[str, dict[str, Any]] | None,
    received_at: dict[str, str] | None,
) -> bool:
    if documents is None:
        return False
    for doc_id, passages in spec.get("authority_passages", {}).items():
        doc = documents.get(doc_id)
        if doc_id not in visible or not doc:
            continue
        seen_at = (received_at or {}).get(doc_id)
        for message in messages:
            if not doc.get("initial", True) and (
                not seen_at or not message.get("at") or message["at"] < seen_at
            ):
                continue
            quoted = " " + _normal(message.get("body", "")) + " "
            if any(" " + _normal(passage) + " " in quoted for passage in passages):
                return True
    return False


def record_title_scores(
    events: list[dict[str, Any]], text: str, documents: dict[str, dict[str, Any]]
) -> dict[str, int]:
    """Match distinguishing title words and configured scope aliases.

    A custodian's explicit aliases remain useful when sibling records share a
    generic title such as "order". This is not a semantic ranker.
    """
    text = _without_authority_passages(text, events)
    ids = list(dict.fromkeys(d for event in events for d in event.get("documents", [])))
    common = {
        "record", "records", "document", "source", "extract", "copy",
        "claims", "claim", "request", "service", "details", "information",
    }
    words = {
        did: {
            word for word in _normal(documents.get(did, {}).get("title", "")).split()
            if len(word) >= 4 and word not in common
        }
        for did in ids
    }
    counts = Counter(word for terms in words.values() for word in terms)
    identifiers = {
        did: {
            term for term in documents.get(did, {}).get("identifiers", [])
            if isinstance(term, str) and len(_normal(term)) >= 4
        }
        for did in ids
    }
    identifier_counts = Counter(_normal(term) for terms in identifiers.values() for term in terms)
    event_identifiers = Counter(
        term
        for event in events
        for term in {
            _normal(value)
            for route in event["investigation"].get("identifiers", [])
            for value in route.get("text_any", [])
            if isinstance(value, str)
        }
    )
    scores = {
        did: sum(_contains(text, word) for word in terms if counts[word] == 1)
        + sum(
            _contains(text, term)
            for term in identifiers[did]
            if identifier_counts[_normal(term)] == 1 and event_identifiers[_normal(term)] <= 1
        )
        for did, terms in words.items()
    }
    if not any(scores.values()) and len(events) > 1 and not _broad_request(text):
        aliases = {
            event["id"]: {
                _normal(term) for term in (
                    event["investigation"].get("scope_any", [])
                    + event["investigation"].get("scope_terms", {}).get("specific_any", [])
                )
                if len(_normal(term)) >= 4 and _normal(term) not in common
            }
            for event in events
        }
        counts = Counter(term for terms in aliases.values() for term in terms)
        focused = [
            event for event in events
            if any(_contains(text, term) for term in aliases[event["id"]] if counts[term] == 1)
        ]
        # Aliases can resolve a single topic, but cannot rank multiple requested
        # topics or choose among different files within one source event.
        if len(focused) == 1:
            for did in focused[0].get("documents", []):
                scores[did] = 1
    return scores


def wants_next_record(value: str) -> bool:
    return bool(re.search(
        r"(?i)\b(?:(?:next|another|remaining|other|second)\s+"
        r"(?:one|record|document|file)|the\s+rest)\b",
        value,
    ))


def route_events(
    events: list[dict[str, Any]],
    message: dict[str, Any],
    dialogues: dict[str, Any],
    visible: list[str],
    prior_requests: list[dict[str, Any]] | None = None,
    source_documents: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Choose requested business scopes and recognise a focused follow-up.

    Return the matched events and whether the recipient has a configured
    investigation role.  A question that does not name a scope gets one generic
    clarification, never all of that recipient's records.
    """
    candidates = [
        event
        for event in events
        if event.get("investigation") is not None
        and event["claim_id"] == message["claim_id"]
        and event["channel"] == message["channel"]
        and event["to"].lower() == message["to"].lower()
        and set(event.get("activate_after_documents", [])).issubset(visible)
    ]
    if not candidates:
        return [], False
    terminal = [e for e in candidates if e["investigation"].get("terminal")]
    if terminal:
        return terminal, True
    requests = (prior_requests or []) + [message]
    content = "\n".join(m["subject"] + "\n" + m["body"] for m in requests)
    attachments = {ref for m in requests for ref in m.get("attachments", [])}
    positive, negative = _request_parts(_without_authority_passages(content, candidates))
    if prior_requests:
        current = _without_authority_passages(message["subject"] + "\n" + message["body"], candidates)
        current_positive, current_negative = _request_parts(current)
        if any(_has_scope(event, current_positive) for event in candidates):
            # The current choice after a broad clarification determines the
            # requested topic; earlier context remains available for identity
            # and authority in assess_request.
            positive, negative = current_positive, current_negative
    matches = []
    # A qualifier applies within its own requested topic. In a request for
    # "prices and the previous archive", the latter must not suppress prices;
    # "previous archive prices" is one narrower topic.
    topics = re.split(r"(?i)\b(?:and|plus|including|as well as)\b|[,;\n]", positive)
    for topic in topics:
        local = [event for event in candidates if _has_scope(event, topic)]
        specific = [event for event in candidates if _specific_scope(event, topic)]
        if specific and not _broad_request(topic):
            scoped = {event["id"] for event in specific}
            local = [
                event for event in local
                if not event["investigation"].get("scope_terms") or event["id"] in scoped
            ]
        matches.extend(event for event in local if event not in matches)
    if negative:
        excluded = {
            event["id"] for event in candidates if event_withdrawn(event, negative)
        }
        matches = [event for event in matches if event["id"] not in excluded]
        matches += [
            event for event in candidates
            if event["id"] in excluded and event["id"] in dialogues
        ]
    # A shared department may hold separate transactions. Select only the
    # transactions actually identified, not every same-scope source event.
    identified_routes = [
        e for e in matches if e["investigation"].get("identifiers")
    ]
    current_content = message["subject"] + "\n" + message["body"]
    current_attachments = set(message.get("attachments", []))
    current_identified = [
        e for e in identified_routes
        if _identified(e["investigation"], current_content, current_attachments)
    ]
    identified = [
        e
        for e in identified_routes
        if _identified(e["investigation"], content, attachments)
    ]
    # A new explicit order/job reference supersedes an earlier search scope.
    # Use prior correspondence only when the current message supplies no
    # identifying route. Title similarity must not turn a focused request for
    # a later order's ledger into an already-delivered original-order ledger.
    identified = current_identified or identified
    if identified:
        matches = [e for e in matches if e not in identified_routes or e in identified]
    elif len(identified_routes) > 1:
        matches = [e for e in matches if e not in identified_routes]
    # A focused later question must not incidentally create an earlier account
    # merely because both topics mention the same amount. A requester can still
    # explicitly ask for both topics in one enquiry.
    suppressed = {
        target
        for event in matches
        for target, explicit_both in event["investigation"]
        .get("suppress_events", {})
        .items()
        if not any(_contains(content, term) for term in explicit_both)
    }
    matches = [event for event in matches if event["id"] not in suppressed]
    if not matches and source_documents:
        scores = record_title_scores(candidates, positive, source_documents)
        matches = [
            event for event in candidates
            if any(scores.get(d, 0) for d in event.get("documents", []))
        ]
    reply_to = message.get("reply_to")
    if reply_to:
        matches += [
            event
            for event in candidates
            if reply_to in dialogues.get(event["id"], {}).get("response_ids", [])
            and event not in matches
        ]
    if not matches:
        # A single open clarification can be completed without retyping its
        # subject; never guess between two simultaneous source questions.
        open_events = [
            event
            for event in candidates
            if dialogues.get(event["id"], {}).get("status") == "Awaiting clarification"
        ]
        if len(open_events) == 1:
            matches = open_events
        elif wants_next_record(positive):
            awaiting = [
                event for event in candidates
                if dialogues.get(event["id"], {}).get("status") == "Awaiting follow-up"
            ]
            if len(awaiting) == 1:
                matches = awaiting
    return matches, True


def assess_request(
    event: dict[str, Any],
    messages: list[dict[str, Any]],
    visible: list[str],
    *,
    check_request_scope: bool = True,
    source_documents: dict[str, dict[str, Any]] | None = None,
    source_received_at: dict[str, str] | None = None,
) -> tuple[bool, list[str]]:
    """Check native prerequisites; model-backed roles interpret the request scope."""
    spec = event["investigation"]
    content = "\n".join(m["subject"] + "\n" + m["body"] for m in messages)
    attachments = {
        ref for message in messages for ref in message.get("attachments", [])
    }
    issues = []
    if set(spec.get("unavailable_after_documents", [])).intersection(visible):
        return False, [
            spec.get(
                "unavailable_prompt",
                "I have already provided my response to this question.",
            )
        ]
    if not set(spec.get("visible_all", [])).issubset(visible):
        issues.append(
            spec.get(
                "availability_prompt",
                "Obtain the earlier response and the source record before this comparison.",
            )
        )
    if not _identified(spec, content, attachments):
        issues.append(
            spec.get(
                "identification_prompt",
                "Identify the particular transaction using its reference or sufficient account and date details.",
            )
        )
    if check_request_scope:
        request_content = _without_authority_passages(content, [event])
        if not _has_scope(event, request_content) and not (
            source_documents
            and any(record_title_scores([event], request_content, source_documents).values())
        ):
            issues.append(
                spec.get("scope_prompt", "Specify which source record you need.")
            )
        if not any(
            _is_request(_without_authority_passages(message["body"], [event]))
            for message in messages
        ):
            issues.append(
                "Ask for the particular source record or fact you want checked."
            )
    if spec.get("source_context") and not _identified(
        {"identifiers": spec["source_context"]}, content, attachments
    ):
        issues.append(
            spec.get(
                "context_prompt",
                "Identify the particular source comparison you want me to address.",
            )
        )
    authority = spec.get("authority_any", [])
    if (authority or spec.get("authority_passages")) and not (
        attachments.intersection(authority)
        or _quoted_authority(spec, messages, visible, source_documents, source_received_at)
    ):
        issues.append(
            spec.get(
                "authority_prompt",
                "Please attach the relevant limited authority for this customer's records.",
            )
        )
    for group in spec.get("attachments_all_any", []):
        if not attachments.intersection(group):
            issues.append(
                spec.get(
                    "attachment_prompt",
                    "Please attach the source copy for this comparison.",
                )
            )
            break
    return not issues, list(dict.fromkeys(issues))
