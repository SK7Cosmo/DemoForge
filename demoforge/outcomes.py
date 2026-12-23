"""Semantic outcome domain and replay helpers.

This module is deliberately browser-independent: it operates on plain
JSON-native dictionaries that the capture layer has already produced and
privacy-bounded. It never reads page content, never formats raw exception text
and never carries assertion expectations of its own. Expectations stay in the
capture layer's assertion events (sanitized there) and are referenced here by
assertion ID only.

The vocabularies are closed. An outcome is one of ``verified``, ``failed``,
``inconclusive`` or ``observed``; an assertion is ``passed``, ``failed``,
``error`` or ``not_evaluated``. Derivation follows the documented truth table:

===============================  ====================================
Condition                        Outcome
===============================  ====================================
No assertions, step completed    observed
All evaluated assertions passed  verified
At least one assertion failed    failed
No failure, an evaluation error  inconclusive
Capture aborted before eval      inconclusive
===============================  ====================================

A definitive failure always wins; an abort only decides when nothing failed.
"""

OUTCOME_STATUSES = ("verified", "failed", "inconclusive", "observed")

ASSERTION_STATUSES = ("passed", "failed", "error", "not_evaluated")

# Closed reason vocabulary. Each reason maps to exactly one outcome status.
OUTCOME_REASONS = (
    "all_assertions_passed",
    "assertion_failed",
    "evaluation_error",
    "not_evaluated",
    "capture_aborted",
    "no_assertions",
)

REASON_STATUS = {
    "all_assertions_passed": "verified",
    "assertion_failed": "failed",
    "evaluation_error": "inconclusive",
    "not_evaluated": "inconclusive",
    "capture_aborted": "inconclusive",
    "no_assertions": "observed",
}

STABILITY_STATUSES = ("unknown", "stable", "unstable")

# Canonical descriptor field order, matching the descriptor documented in
# docs/architecture.md. The list is repeated here to keep this module free of
# a browser/Playwright import.
DESCRIPTOR_FIELDS = (
    "selector", "count", "present", "visible", "box",
    "tag", "role", "label", "text", "value",
)

# Descriptor fields a passed assertion kind can actually vouch for. A claim is
# never widened beyond what the assertion evaluated.
ASSERTION_FIELDS = {
    "visible": ("present", "visible"),
    "hidden": ("present", "visible"),
    "text": ("text",),
    "value": ("value",),
    "url": (),
}


def _positive(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer: {value!r}")
    return value


def _record(assertion) -> dict:
    """Accept an assertion record or a bare status string, validating status."""
    record = assertion if isinstance(assertion, dict) else {"status": assertion}
    if record.get("status") not in ASSERTION_STATUSES:
        raise ValueError(f"unknown assertion status: {record.get('status')!r}")
    return record


def _descriptor(value: dict | None, name: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a descriptor dictionary or None")
    return value


def assertion_id(step: int, position: int) -> str:
    """Deterministic, capture-unique assertion ID: ``step-{step}-a{position}``."""
    _positive(step, "step")
    _positive(position, "position")
    return f"step-{step}-a{position}"


def assertion_result(step: int, position: int, status: str, **fields) -> dict:
    """Build one JSON-native assertion result record.

    ``id``, ``index`` and ``status`` are reserved; extra fields (kind,
    selector, ...) are carried as given. The caller owns their privacy.
    """
    if status not in ASSERTION_STATUSES:
        raise ValueError(f"unknown assertion status: {status!r}")
    result = {"id": assertion_id(step, position), "index": position, "status": status}
    for key, value in fields.items():
        if key in result:
            raise ValueError(f"reserved assertion field: {key}")
        result[key] = value
    return result


def outcome_reason(assertions=(), aborted: bool = False) -> str:
    """Derive the closed reason for a step outcome.

    Failed assertions take precedence over evaluation errors, which take
    precedence over incomplete evaluation. An abort is only decisive when no
    assertion definitively failed.
    """
    statuses = [_record(assertion)["status"] for assertion in assertions]
    if "failed" in statuses:
        return "assertion_failed"
    if aborted:
        return "capture_aborted"
    if "error" in statuses:
        return "evaluation_error"
    if not statuses:
        return "no_assertions"
    if all(status == "passed" for status in statuses):
        return "all_assertions_passed"
    return "not_evaluated"


def outcome_status(assertions=(), aborted: bool = False) -> str:
    """Derive the outcome status from the truth table."""
    return REASON_STATUS[outcome_reason(assertions, aborted)]


def changed_fields(before: dict | None, after: dict | None) -> dict:
    """Compare two descriptors field by field.

    Returns ``{"changed": [field, ...], "fields": {field: {"before", "after"}}}``
    in canonical descriptor order (extra keys sorted) so results are
    deterministic. Missing descriptors and absent keys compare as ``None``.
    A change is only a change: it never implies success or failure.
    """
    left = _descriptor(before, "before")
    right = _descriptor(after, "after")
    names = [name for name in DESCRIPTOR_FIELDS if name in left or name in right]
    names += sorted((set(left) | set(right)) - set(DESCRIPTOR_FIELDS))
    fields = {}
    for name in names:
        if left.get(name) != right.get(name):
            fields[name] = {"before": left.get(name), "after": right.get(name)}
    return {"changed": list(fields), "fields": fields}


def verified_claims(assertions) -> list[dict]:
    """Claims backed only by passed assertions, in input order.

    Each claim references its assertion by ID and repeats only the identifying
    fields. The expectation itself is not duplicated here.
    """
    claims = []
    for assertion in assertions:
        record = _record(assertion)
        if record["status"] != "passed":
            continue
        claims.append({
            "id": record.get("id"),
            "kind": record.get("kind"),
            "selector": record.get("selector"),
        })
    return claims


def unverified_changes(before: dict | None, after: dict | None, assertions=()) -> list[dict]:
    """Descriptor changes that no passed assertion vouches for.

    A passed assertion covers a field only when its selector matches the
    descriptor selector and its kind can vouch for that field (see
    ``ASSERTION_FIELDS``). Everything else is reported as unverified.
    """
    changes = changed_fields(before, after)
    selector = (_descriptor(after, "after").get("selector")
                or _descriptor(before, "before").get("selector"))
    covered = set()
    for assertion in assertions:
        record = _record(assertion)
        if record["status"] != "passed" or record.get("selector") != selector:
            continue
        covered.update(ASSERTION_FIELDS.get(record.get("kind"), ()))
    return [
        {"selector": selector, "field": name,
         "before": changes["fields"][name]["before"],
         "after": changes["fields"][name]["after"]}
        for name in changes["changed"] if name not in covered
    ]


def stability(before: dict | None, after: dict | None) -> dict:
    """Conservative stability record for two descriptor observations.

    Two complete descriptors are stable when nothing changed. One-sided or
    absent observations stay ``unknown``: stability is not inferred from a
    single sample.
    """
    if before is None or after is None:
        return {"status": "unknown", "changed": []}
    changed = changed_fields(before, after)["changed"]
    return {"status": "unstable" if changed else "stable", "changed": changed}


def conclusion(step: int | None, assertions=(), before: dict | None = None,
               after: dict | None = None, aborted: bool = False,
               warnings=(), contradictions=()) -> dict:
    """Build a JSON-native outcome conclusion for one step.

    Only passed assertions become verified claims; descriptor changes that no
    assertion covers become unverified changes. Contradictions, warnings and
    stability are initialized conservatively and never manufactured.
    """
    if step is not None:
        _positive(step, "step")
    records = [_record(assertion) for assertion in assertions]
    return {
        "step": step,
        "status": outcome_status(records, aborted),
        "reason": outcome_reason(records, aborted),
        "assertions": [
            {"id": record.get("id"), "status": record["status"],
             "kind": record.get("kind"), "selector": record.get("selector")}
            for record in records
        ],
        "verified_claims": verified_claims(records),
        "unverified_changes": unverified_changes(before, after, records),
        "contradictions": list(contradictions),
        "warnings": list(warnings),
        "stability": stability(before, after),
    }


def outcomes_from(events) -> list[dict]:
    """Replay structured outcomes from ``outcome_concluded`` events.

    Accepts ``Event`` objects or raw JSONL records. Unrelated and unknown
    event kinds are ignored, so historical logs without conclusions return an
    empty list. Order is preserved and each payload is copied, not aliased.
    """
    outcomes = []
    for event in events:
        if isinstance(event, dict):
            kind, data = event.get("kind"), event.get("data")
        else:
            kind, data = getattr(event, "kind", None), getattr(event, "data", None)
        if kind == "outcome_concluded" and isinstance(data, dict):
            outcomes.append(dict(data))
    return outcomes
