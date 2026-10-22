from experiments.conference.capability_evaluation.run import _metrics


def test_metrics_scores_identity_separately_from_indeterminate_compatibility() -> None:
    rows = [
        {"case_id": "mapped", "method": "JANUS", "identity_status": "mapped", "compatibility_status": "unsupported"},
        {"case_id": "deleted", "method": "JANUS", "identity_status": "unresolved", "compatibility_status": "abstain"},
    ]
    oracle = {
        "mapped": {"identity": "MATCH", "compatibility": "INDETERMINATE"},
        "deleted": {"identity": "NO_MATCH", "compatibility": "INDETERMINATE"},
    }
    metrics = _metrics(rows, oracle)["JANUS"]
    assert (metrics["tp"], metrics["correct_abstain"], metrics["compat_total"]) == (1, 1, 0)
