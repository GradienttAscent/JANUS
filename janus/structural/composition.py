"""Lineage-to-static resolution analysis for frozen structural cases.

Lineage selects a target identity.  Static validation then binds the historical
call arguments to that target signature.  Neither step supplies correctness
labels; this module reports only whether a static decision becomes possible.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Optional

from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.signatures import signature_from_source


RESOLVED = {"compatible", "incompatible"}


def compose_case(
    case: dict[str, Any],
    *,
    enabled_event_types: Optional[set[str]] = None
) -> dict[str, Any]:
    """Resolve one recorded lineage edge, then bind its historical call."""
    evidence = case.get("git_evidence", {})
    target_source = evidence.get("target_source", "")
    target_symbol = case.get("target_symbol", "")
    usage = (case.get("historical_usages") or [{}])[0]
    structural_event_type = case.get("structural_event_type")
    event_enabled = (
        enabled_event_types is None
        or structural_event_type in enabled_event_types
    )
    mapping_success = bool(
        event_enabled
        and structural_event_type != "AMBIGUOUS"
        and case.get("target_path")
        and target_symbol
        and target_source
    )
    result = {
        "repository": case.get("repository"),
        "historical_sha": case.get("historical_sha"),
        "target_sha": case.get("target_sha"),
        "old_path": case.get("old_path"),
        "old_symbol": case.get("old_symbol"),
        "target_path": case.get("target_path"),
        "target_symbol": target_symbol,
        "structural_event_type": structural_event_type,
        "historical_usage": usage,
        "git_provenance": {
            "evidence_source": evidence.get("evidence_source"),
            "provenance": evidence.get("provenance"),
        },
        "static_direct": case.get("static_only_outcome"),
        "lineage_mapping": "success" if mapping_success else "failure",
        "target_definition": "not_found",
        "static_after_lineage": "abstain",
        "static_reason": "Lineage component disabled by ablation configuration." if not event_enabled else "No provenance-backed target identity was available.",
    }
    if not mapping_success:
        return result
    try:
        target = signature_from_source(target_source, target_symbol)
    except (SyntaxError, ValueError) as exc:
        result["static_reason"] = f"Mapped target definition was not found: {exc}"
        return result
    result["target_definition"] = "found"
    result["mapped_target_signature"] = target.render()
    try:
        call = extract_call(str(usage.get("snippet", "")), str(usage.get("callee", "")))
    except (SyntaxError, ValueError) as exc:
        result["static_after_lineage"] = "unsupported"
        result["static_reason"] = f"Historical call could not be extracted: {exc}"
        return result
    if call.has_starred_args or call.has_keyword_expansion:
        result["static_after_lineage"] = "unsupported"
        result["static_reason"] = "Variadic call expansion is unsupported by existing static analysis."
        return result
    verdict = validate_call(call, target)
    result["static_after_lineage"] = "compatible" if verdict.compatible else "incompatible"
    result["static_reason"] = verdict.reasons[0] if verdict.reasons else "Historical call binds to mapped target signature."
    return result


def _bucket(records: list[dict[str, Any]]) -> dict[str, Any]:
    direct = Counter(record["static_direct"] for record in records)
    mapping = Counter(record["lineage_mapping"] for record in records)
    definitions = Counter(record["target_definition"] for record in records)
    composed = Counter(record["static_after_lineage"] for record in records)
    direct_resolved = sum(direct[key] for key in RESOLVED)
    residual = [record for record in records if record["static_direct"] not in RESOLVED]
    residual_composed = Counter(record["static_after_lineage"] for record in residual)
    # The composed method is STATIC first.  A mapped-target attempt cannot
    # discard an already available direct-static decision.
    final_compatible = direct["compatible"] + residual_composed["compatible"]
    final_incompatible = direct["incompatible"] + residual_composed["incompatible"]
    composed_resolved = final_compatible + final_incompatible
    total = len(records)
    return {
        "N": total,
        "direct_static_resolved": direct_resolved,
        "direct_static_abstained": direct["abstain"],
        "lineage_mappings": mapping["success"],
        "mapped_target_definitions_recovered": definitions["found"],
        "mapped_static_resolved_on_direct_abstentions": sum(residual_composed[key] for key in RESOLVED),
        "lineage_static_resolved": composed_resolved,
        "lineage_static_compatible": final_compatible,
        "lineage_static_incompatible": final_incompatible,
        "lineage_static_abstained": residual_composed["abstain"],
        "lineage_static_unsupported": residual_composed["unsupported"],
        "direct_resolution_coverage": direct_resolved / total if total else 0.0,
        "lineage_static_resolution_coverage": composed_resolved / total if total else 0.0,
        "absolute_coverage_increase": (composed_resolved - direct_resolved) / total if total else 0.0,
    }


def _filter_cases_by_event_type(
    cases: Iterable[dict[str, Any]],
    enabled_event_types: Optional[set[str]] = None
) -> list[dict[str, Any]]:
    """Filter cases to only include specified event types.

    Args:
        cases: Iterable of case dictionaries
        enabled_event_types: Set of event types to include. If None, all types included.

    Returns:
        Filtered list of cases
    """
    if enabled_event_types is None:
        return list(cases)

    return [case for case in cases if case.get("structural_event_type") in enabled_event_types]


def analyze_composition(
    cases: Iterable[dict[str, Any]],
    *,
    enabled_event_types: Optional[set[str]] = None
) -> dict[str, Any]:
    """Produce coverage-only composition results and breakdowns.

    Args:
        cases: Iterable of case dictionaries
        enabled_event_types: Set of event types to include (ALIAS, MOVE, RE_EXPORT, WRAPPER).
                            If None, all types included.

    Returns:
        Composition analysis with optional filtering
    """
    records = [compose_case(case, enabled_event_types=enabled_event_types) for case in cases]
    representatives = [
        record for record in records
        if record["static_direct"] == "abstain" and record["static_after_lineage"] in RESOLVED
    ][:5]
    return {
        "claim_boundary": "Resolution/coverage analysis only. These outputs are not compatibility ground truth and must not be described as correct without independent or runtime labels.",
        "overall": _bucket(records),
        "by_structural_event_type": {
            event: _bucket([record for record in records if record["structural_event_type"] == event])
            for event in sorted({record["structural_event_type"] for record in records})
        },
        "by_repository": {
            repository: _bucket([record for record in records if record["repository"] == repository])
            for repository in sorted({record["repository"] for record in records})
        },
        "representative_cases": representatives,
        "records": records,
    }
