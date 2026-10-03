"""Tests for JANUS V1 signature evolution and call compatibility."""

from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.events import EvolutionEvent, detect_signature_events
from janus.evolution.signatures import signature_from_source
from janus.models import Decision
from janus.scoring.engine import assess_compatibility


def assess(old: str, usage: str, target: str):
    return assess_compatibility(old, target, usage, "foo")


def test_removed_keyword_is_incompatible_and_dropped():
    result = assess("def foo(a, timeout=5): ...", "foo(x, timeout=10)", "def foo(a): ...")

    assert result.evolution_events
    assert result.compatible is False
    assert result.decision is Decision.DROP
    assert "Keyword 'timeout' is not accepted" in result.reasons[0]


def test_added_optional_parameter_is_compatible_and_kept():
    result = assess("def foo(a): ...", "foo(x)", "def foo(a, b=None): ...")

    assert result.evolution_events
    assert result.compatible is True
    assert result.decision is Decision.KEEP


def test_missing_required_argument_is_incompatible():
    result = assess("def foo(a): ...", "foo(x)", "def foo(a, b): ...")

    assert result.compatible is False
    assert "Missing required argument 'b'." in result.reasons


def test_too_many_positional_arguments_are_incompatible():
    result = assess("def foo(a, b): ...", "foo(x, y)", "def foo(a): ...")

    assert result.compatible is False
    assert "Too many positional arguments" in result.reasons[0]


def test_old_but_valid_call_is_kept_after_optional_parameter_removal():
    result = assess("def foo(a, timeout=5): ...", "foo(x)", "def foo(a): ...")

    assert result.compatible is True
    assert result.decision is Decision.KEEP


def test_supported_signature_events_are_detected():
    old = signature_from_source("def foo(a, timeout=5): ...", "foo")
    renamed = signature_from_source("def foo(a, wait=5): ...", "foo")
    removed = signature_from_source("def foo(a): ...", "foo")
    added = signature_from_source("def foo(a, b=None): ...", "foo")

    renamed_events = detect_signature_events(old, renamed)
    assert EvolutionEvent.PARAMETER_RENAMED in renamed_events
    assert EvolutionEvent.SIGNATURE_CHANGED in renamed_events
    assert EvolutionEvent.PARAMETER_REMOVED in detect_signature_events(old, removed)
    assert EvolutionEvent.PARAMETER_ADDED in detect_signature_events(removed, added)


def test_call_extraction_preserves_positional_and_keyword_shape():
    call = extract_call("foo(x, timeout=10)", "foo")

    assert call.positional_count == 1
    assert call.keywords == ("timeout",)
    assert validate_call(call, signature_from_source("def foo(a): ...", "foo")).compatible is False


def test_renamed_parameter_remains_valid_when_supplied_positionally():
    result = assess("def foo(a, timeout=5): ...", "foo(x, 3)", "def foo(a, wait=5): ...")

    assert result.compatible is True
    assert result.decision is Decision.KEEP


def test_mixed_call_accepts_required_arguments_and_uses_defaults():
    result = assess("def foo(a, b): ...", "foo(x, b=y)", "def foo(a, b, trace=False): ...")

    assert result.compatible is True


def test_required_keyword_only_parameter_is_missing_when_not_supplied():
    result = assess("def foo(a, b=1): ...", "foo(x)", "def foo(a, b=1, *, c): ...")

    assert result.compatible is False
    assert "Missing required argument 'c'." in result.reasons


def test_constructor_parameter_rename_rejects_old_keyword_usage():
    result = assess_compatibility(
        "class Timeout:\n    def __init__(self, connect=None, request=None, total=None): ...",
        "class Timeout:\n    def __init__(self, connect=None, read=None, total=None): ...",
        "Timeout(request=1)",
        "Timeout",
    )

    assert result.compatible is False
    assert result.decision is Decision.DROP


def test_constructor_parameter_rename_keeps_call_without_renamed_keyword():
    result = assess_compatibility(
        "class Timeout:\n    def __init__(self, connect=None, request=None, total=None): ...",
        "class Timeout:\n    def __init__(self, connect=None, read=None, total=None): ...",
        "Timeout(connect=1, total=2)",
        "Timeout",
    )

    assert result.compatible is True
    assert result.decision is Decision.KEEP


def test_dotted_call_uses_the_matching_function_signature():
    result = assess_compatibility(
        "def get(url, **kwargs): ...",
        "def get(url, timeout=None): ...",
        "requests.get(url)",
        "requests.get",
    )

    assert result.compatible is True
