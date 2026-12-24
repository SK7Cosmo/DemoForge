"""Semantic outcome domain and replay helpers.

This module is deliberately browser-independent: it operates on plain
JSON-native dictionaries that the capture layer has already produced and
privacy-bounded. It never reads page content, never formats raw exception text
and never carries assertion expectations of its own. Expectations stay in the
capture layer's assertion events (sanitized there) and are referenced here by
assertion ID only.

The vocabularies are closed. An outcome is one of ``verified``, ``failed``,
``inconclusive`` or ``observed``; an assertion is ``passed``, ``failed``,
``error`` or ``not_evaluated``. Outcome reasons and assertion reasons are
separate closed vocabularies that only share conditions which genuinely apply
at both levels (``page_unavailable`` and ``capture_aborted``). Derivation
follows the documented truth table:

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

# Closed outcome reason vocabulary. Each reason maps to exactly one status.
OUTCOME_REASONS = (
    "no_assertions",
    "all_assertions_passed",
    "assertion_failed",
    "assertion_error",
    "target_missing",
    "page_unavailable",
    "capture_aborted",
)

REASON_STATUS = {
    "no_assertions": "observed",
    "all_assertions_passed": "verified",
    "assertion_failed": "failed",
    "assertion_error": "inconclusive",
    "target_missing": "inconclusive",
    "page_unavailable": "inconclusive",
    "capture_aborted": "inconclusive",
}

# Closed assertion-level reason vocabulary. It stays distinct from the outcome
# reasons except for conditions that genuinely apply at both levels.
ASSERTION_REASONS = (
    "expectation_met",
    "expectation_not_met",
    "invalid_selector",
    "page_unavailable",
    "target_detached",
    "descriptor_unavailable",
    "capture_aborted",
)

ASSERTION_REASON_STATUS = {
    "expectation_met": "passed",
    "expectation_not_met": "failed",
    "invalid_selector": "error",
    "page_unavailable": "error",
    "target_detached": "error",
    "descriptor_unavailable": "not_evaluated",
    "capture_aborted": "not_evaluated",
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
        if key == "reason" and value is not None and value not in ASSERTION_REASONS:
            raise ValueError(f"unknown assertion reason: {value!r}")
        result[key] = value
    return result


def outcome_reason(assertions=(), aborted: bool = False,
                   execution_failed: bool = False,
                   target_missing: bool = False,
                   page_unavailable: bool = False) -> str:
    """Derive the closed reason for a step outcome.

    Failed assertions take precedence over evaluation problems, which take
    precedence over incomplete evaluation. An abort is only decisive when no
    assertion definitively failed. A generic execution error prevents a
    ``verified`` conclusion, but it is less specific than a page-unavailable or
    target-missing condition, so those are reported first when they apply.
    """
    statuses = [_record(assertion)["status"] for assertion in assertions]
    if "failed" in statuses:
        return "assertion_failed"
    if aborted:
        return "capture_aborted"
    if page_unavailable:
        return "page_unavailable"
    if "error" in statuses:
        return "assertion_error"
    if target_missing:
        return "target_missing"
    if execution_failed:
        # The step did not execute cleanly, so it cannot be verified or
        # observed. Report it with the existing vocabulary rather than
        # inventing a new reason.
        return "capture_aborted"
    if not statuses:
        return "no_assertions"
    if all(status == "passed" for status in statuses):
        return "all_assertions_passed"
    # Assertions exist but none was evaluated and nothing explains why: the
    # target was never observable.
    return "target_missing"


def outcome_status(assertions=(), aborted: bool = False,
                   execution_failed: bool = False,
                   target_missing: bool = False,
                   page_unavailable: bool = False) -> str:
    """Derive the outcome status from the truth table."""
    return REASON_STATUS[outcome_reason(assertions, aborted, execution_failed,
                                       target_missing, page_unavailable)]


def assertion_status(reason: str) -> str:
    """Assertion status for an assertion-level reason."""
    if reason not in ASSERTION_REASON_STATUS:
        raise ValueError(f"unknown assertion reason: {reason!r}")
    return ASSERTION_REASON_STATUS[reason]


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


def contradictions_from(assertions, after: dict | None = None) -> list[dict]:
    """Detect direct conflicts between verified claims and captured observations.

    Only passed assertions produce claims. A claim conflicts with evidence when
    the same selector's captured descriptor directly contradicts what the
    assertion established.

    Only visibility claims (``visible`` / ``hidden``) are comparable: the
    ``visible`` descriptor field is always captured regardless of the configured
    semantics and is directly comparable to the assertion's claim. Other
    assertion kinds are not compared because their expectations are not carried
    in assertion records and their descriptor fields depend on semantics, so a
    mismatch could not be established reliably from the available data.

    Missing evidence never produces a contradiction: an absent descriptor or an
    unknowable ``visible`` field is left unclassified rather than guessed.

    Returns a list of structured contradiction entries, deterministic in
    assertion order.
    """
    contradictions = []
    evidence: dict[str, dict] = {}
    if isinstance(after, dict):
        target = after.get("target")
        if isinstance(target, dict) and target.get("selector"):
            evidence[target["selector"]] = target
        for descriptor in after.get("assertions", []):
            if isinstance(descriptor, dict) and descriptor.get("selector"):
                evidence[descriptor["selector"]] = descriptor
    for claim in verified_claims(assertions):
        selector = claim.get("selector")
        kind = claim.get("kind")
        if not selector or kind not in ("visible", "hidden"):
            continue
        descriptor = evidence.get(selector)
        if not isinstance(descriptor, dict):
            continue
        visible = descriptor.get("visible")
        if visible is None:
            continue
        claimed_visible = kind == "visible"
        if visible != claimed_visible:
            contradictions.append({
                "selector": selector,
                "kind": kind,
                "claim": "visible" if claimed_visible else "hidden",
                "observed": bool(visible),
                "field": "visible",
            })
    return contradictions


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
               execution_failed: bool = False,
               target_missing: bool = False, page_unavailable: bool = False,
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
        "status": outcome_status(records, aborted, execution_failed,
                                 target_missing, page_unavailable),
        "reason": outcome_reason(records, aborted, execution_failed,
                                 target_missing, page_unavailable),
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
