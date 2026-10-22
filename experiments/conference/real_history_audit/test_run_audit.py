from __future__ import annotations

import ast

from experiments.conference.real_history_audit.run_audit import _janus_frozen_candidate, _signature


def test_signature_binds_keyword_only_call() -> None:
    arguments = ast.parse("def target(value, *, flag=False): pass").body[0].args
    _signature(arguments, False).bind(1, flag=True)


def test_signature_rejects_missing_required_argument() -> None:
    arguments = ast.parse("def target(value, required): pass").body[0].args
    try:
        _signature(arguments, False).bind(1)
    except TypeError:
        return
    raise AssertionError("expected missing required argument to be rejected")


def test_constructor_signature_omits_self() -> None:
    arguments = ast.parse("class Target:\n    def __init__(self, value): pass").body[0].body[0].args
    _signature(arguments, True).bind(1)


def test_janus_uses_frozen_source_backed_candidate() -> None:
    result = _janus_frozen_candidate({
        "case_id": "rha-test",
        "old_symbol": "target",
        "target_symbol": "target",
        "target_path": "core.py",
        "structural_event_type": "MOVE",
        "git_evidence": {"target_source": "def target(value):\n    return value\n"},
        "historical_usages": [{"snippet": "target(1)", "callee": "target"}],
    })
    assert result.identity_status == "mapped"
    assert result.compatibility_status == "compatible"
