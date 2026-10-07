"""Reproducible tests for JANUS V2 real git mining.

The mining tests build a throwaway git repository from scratch, so they need no
network access and no pre-existing clone. The artifact tests validate the mined
benchmark records and the mining report that are committed to the repository.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from janus.evolution.git_miner import (
    DEFAULT_REPOSITORIES,
    REPOSITORY_REVISIONS,
    GitRepository,
    build_records,
    build_report,
    definition_source,
    extract_call_sites,
    extract_definitions,
    import_bindings,
    load_schema,
    mine_repository,
    module_matches,
    module_name_candidates,
    validate_record,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = load_schema()
MINED_DIR = ROOT / "benchmark" / "mined"
REPORT_PATH = ROOT / "results" / "mining" / "mining_report.json"
AUDIT_QUEUE_PATH = ROOT / "results" / "mining" / "human_audit_queue.json"
AUDIT_RESULTS_PATH = ROOT / "results" / "mining" / "human_audit_results.json"
V3_HANDOFF_PATH = ROOT / "results" / "mining" / "v3_handoff.json"

requires_git = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is required to mine history"
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
    )


def _write(repository: Path, path: str, content: str) -> None:
    target = repository / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _commit(repository: Path, message: str) -> str:
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "-m", message, "--no-gpg-sign")
    return subprocess.run(
        ["git", "-C", str(repository), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def sample_repository(tmp_path: Path) -> Path:
    """A three-commit repository with two independent API evolution events."""
    repository = tmp_path / "sampleproject"
    repository.mkdir()
    _git(repository, "init", "-q", "-b", "main")
    _git(repository, "config", "user.email", "miner@example.invalid")
    _git(repository, "config", "user.name", "JANUS Miner")

    _write(
        repository,
        "sampleproject/api.py",
        "def fetch(url, timeout=5, retries=3):\n"
        "    return url\n"
        "\n"
        "\n"
        "class Client:\n"
        "    def __init__(self, host, port=80):\n"
        "        self.host = host\n",
    )
    _write(
        repository,
        "sampleproject/consumer.py",
        "from sampleproject.api import Client, fetch\n"
        "\n"
        "\n"
        "def run():\n"
        "    fetch('http://example.invalid', timeout=1)\n"
        "    fetch('http://example.invalid')\n"
        "    return Client('example.invalid')\n",
    )
    _write(
        repository,
        "tests/test_consumer.py",
        "from sampleproject.api import Client, fetch\n"
        "\n"
        "\n"
        "def test_fetch():\n"
        "    assert fetch('http://example.invalid', retries=2)\n"
        "\n"
        "\n"
        "def test_client():\n"
        "    assert Client('example.invalid', 8080)\n",
    )
    _commit(repository, "initial api")

    # Event 1: `timeout` is removed from fetch, and every historical caller that
    # passed it by keyword becomes incompatible.
    _write(
        repository,
        "sampleproject/api.py",
        "def fetch(url, retries=3):\n"
        "    return url\n"
        "\n"
        "\n"
        "class Client:\n"
        "    def __init__(self, host, port=80):\n"
        "        self.host = host\n",
    )
    _commit(repository, "drop the timeout parameter")

    # Event 2: a required parameter is added to the Client constructor, so even
    # the call site that never mentioned `host` becomes incompatible.
    _write(
        repository,
        "sampleproject/api.py",
        "def fetch(url, retries=3):\n"
        "    return url\n"
        "\n"
        "\n"
        "class Client:\n"
        "    def __init__(self, host, port, scheme='http'):\n"
        "        self.host = host\n",
    )
    _write(
        repository,
        "sampleproject/consumer.py",
        "from sampleproject.api import Client, fetch\n"
        "\n"
        "\n"
        "def run():\n"
        "    fetch('http://example.invalid')\n"
        "    return Client('example.invalid', 8080)\n",
    )
    _commit(repository, "require the port argument")
    return repository


@pytest.fixture
def sample_scan(sample_repository: Path):
    """Mine the sample repository at its own head."""
    return mine_repository(
        label="sampleproject",
        url="https://example.invalid/sampleproject.git",
        path=sample_repository,
        revision="HEAD",
        max_usages_per_event=10,
    )


# --------------------------------------------------------------------------- #
# signature rendering and definition extraction
# --------------------------------------------------------------------------- #


def test_definition_source_round_trips_through_the_frozen_parser():
    from janus.evolution.signatures import signature_from_source

    definitions = extract_definitions(
        "def build(a, /, b, *args, c, d=1, **kwargs):\n    return a\n"
    )
    rendered = definitions["build"].source
    assert signature_from_source(rendered, "build") == definitions["build"].signature

    classes = extract_definitions(
        "class Client:\n    def __init__(self, host, port, *, scheme='http'):\n"
        "        self.host = host\n"
    )
    rendered_class = classes["Client"].source
    assert rendered_class.startswith("class Client:")
    assert signature_from_source(rendered_class, "Client") == classes["Client"].signature


def test_definition_source_keeps_the_class_name_for_constructors():
    definitions = extract_definitions(
        "class Client:\n    def __init__(self, host, port=80):\n        pass\n"
    )

    assert definitions["Client"].source == (
        "class Client:\n    def __init__(self, host, port=...): ..."
    )
    assert definition_source(definitions["Client"].signature, class_name="Client") == (
        definitions["Client"].source
    )


def test_only_janus_supported_definitions_are_extracted():
    definitions = extract_definitions(
        "import os\n"
        "CONSTANT = 1\n"
        "def free(a):\n    return a\n"
        "def _private(a):\n    return a\n"
        "class NoInit:\n    value = 2\n"
        "class Nested:\n    class Inner:\n        def __init__(self):\n"
        "            pass\n"
    )

    assert set(definitions) == {"free", "_private"}


def test_unparsable_source_yields_no_definitions():
    assert extract_definitions("def broken(:\n") == {}


# --------------------------------------------------------------------------- #
# module resolution and call-site scope
# --------------------------------------------------------------------------- #


def test_module_candidates_ignore_the_source_root_layout():
    assert "click._termui_impl" in module_name_candidates("src/click/_termui_impl.py")
    assert "itsdangerous" in module_name_candidates("itsdangerous.py")
    assert module_matches("click._termui_impl", "src/click/_termui_impl.py")
    assert module_matches("urllib3.util", "src/urllib3/util.py")
    assert not module_matches("other._termui_impl", "src/click/_termui_impl.py")


def test_relative_and_absolute_imports_bind_the_symbol():
    absolute = "from sampleproject.api import fetch\n"
    relative = "from .api import fetch\n"
    parent_relative = "from ..api import fetch\n"

    assert import_bindings(absolute, "fetch", "src/sampleproject/api.py", "x/y.py")[0]
    assert import_bindings(
        relative, "fetch", "src/sampleproject/api.py", "sampleproject/consumer.py"
    )[0]
    assert import_bindings(
        parent_relative, "fetch", "src/sampleproject/api.py", "sampleproject/sub/c.py"
    )[0]
    assert not import_bindings(
        "from other.api import fetch\n", "fetch", "src/sampleproject/api.py", "x/y.py"
    )[0]
    # A relative import resolves against the importing file's own package, so a
    # sibling package that merely shares the module name must not match.
    assert not import_bindings(
        relative, "fetch", "src/sampleproject/api.py", "unrelated/consumer.py"
    )[0]


def test_module_object_imports_expose_local_aliases():
    binds_symbol, aliases = import_bindings(
        "import sampleproject.api as api\n",
        "fetch",
        "src/sampleproject/api.py",
        "x/y.py",
    )

    assert binds_symbol is False
    assert aliases == {"api"}


def test_call_sites_are_limited_to_files_that_can_reach_the_symbol():
    in_scope = "from sampleproject.api import fetch\nfetch('u', timeout=1)\n"
    out_of_scope = "from other.api import fetch\nfetch('u', timeout=1)\n"

    assert extract_call_sites(
        in_scope, "a/b.py", "fetch", "src/sampleproject/api.py"
    )[0].snippet == "fetch('u', timeout=1)"
    assert (
        extract_call_sites(out_of_scope, "a/b.py", "fetch", "src/sampleproject/api.py")
        == []
    )


def test_aliased_module_call_sites_are_mined_with_their_dotted_callee():
    source = "import sampleproject.api as api\napi.fetch('u', timeout=1)\n"

    sites = extract_call_sites(source, "a/b.py", "fetch", "src/sampleproject/api.py")

    assert [site.callee for site in sites] == ["api.fetch"]
    assert sites[0].snippet == "api.fetch('u', timeout=1)"


def test_call_sites_inside_the_defining_module_need_no_import():
    source = "def fetch(url, timeout=5):\n    return url\n\nfetch('u', timeout=2)\n"

    sites = extract_call_sites(source, "src/sampleproject/api.py", "fetch", "src/sampleproject/api.py")

    assert [site.line for site in sites] == [4]


# --------------------------------------------------------------------------- #
# end-to-end mining on a throwaway repository
# --------------------------------------------------------------------------- #


@requires_git
def test_mining_detects_both_independent_evolution_events(sample_scan):
    detected = {
        (event.event.symbol, event.event.evolution_type)
        for event in sample_scan.events
    }

    assert ("fetch", "parameter_removed") in detected
    assert ("Client", "parameter_added") in detected
    assert sample_scan.candidate_events == 2
    assert sample_scan.usable_events == 2
    assert sample_scan.commits_examined == 3


@requires_git
def test_mining_extracts_both_definition_versions_and_the_commit_pair(sample_scan):
    events = {event.event.symbol: event.event for event in sample_scan.events}

    fetch = events["fetch"]
    assert fetch.historical_source == "def fetch(url, timeout=..., retries=...): ..."
    assert fetch.target_source == "def fetch(url, retries=...): ..."
    assert fetch.commit != fetch.historical_commit
    assert len(fetch.commit) == 40 and len(fetch.historical_commit) == 40

    client = events["Client"]
    assert client.is_constructor is True
    assert client.historical_source == (
        "class Client:\n    def __init__(self, host, port=...): ..."
    )
    assert client.target_source == (
        "class Client:\n    def __init__(self, host, port, scheme=...): ..."
    )


@requires_git
def test_mining_finds_real_historical_call_sites_with_provenance(sample_scan):
    fetch_event = next(
        event for event in sample_scan.events if event.event.symbol == "fetch"
    )

    snippets = {usage.call_site.snippet for usage in fetch_event.usages}
    paths = {usage.call_site.path for usage in fetch_event.usages}

    assert "fetch('http://example.invalid', timeout=1)" in snippets
    assert "fetch('http://example.invalid')" in snippets
    assert "assert fetch('http://example.invalid', retries=2)" not in snippets
    assert "sampleproject/consumer.py" in paths
    assert "tests/test_consumer.py" in paths
    assert fetch_event.call_site_count == len(fetch_event.usages)


@requires_git
def test_mining_labels_compatibility_with_the_janus_contract(sample_scan):
    fetch_event = next(
        event for event in sample_scan.events if event.event.symbol == "fetch"
    )
    by_snippet = {usage.call_site.snippet: usage for usage in fetch_event.usages}

    assert by_snippet["fetch('http://example.invalid', timeout=1)"].compatible is False
    assert by_snippet["fetch('http://example.invalid', timeout=1)"].decision.value == "drop"
    assert by_snippet["fetch('http://example.invalid')"].compatible is True
    assert by_snippet["fetch('http://example.invalid')"].decision.value == "keep"


@requires_git
def test_mining_marks_the_added_required_parameter_incompatible(sample_scan):
    client_event = next(
        event for event in sample_scan.events if event.event.symbol == "Client"
    )

    # `port` became required, so the caller that omits it breaks while the
    # caller that already passed it positionally keeps working.
    assert [usage.compatible for usage in client_event.usages] == [False, True]
    assert client_event.usages[0].call_site.snippet == "Client('example.invalid')"
    assert client_event.usages[1].call_site.snippet == "Client('example.invalid', 8080)"
    assert "Missing required argument 'port'." in client_event.usages[0].reasons
    assert client_event.any_incompatible is True
    assert client_event.all_incompatible is False


@requires_git
def test_emitted_records_validate_against_the_frozen_schema(
    sample_scan, sample_repository
):
    records = build_records(sample_scan, sample_repository, SCHEMA)

    assert records
    for record in records:
        assert validate_record(record, SCHEMA) == []
        assert record["source"] == "mined"
        assert record["api_changed"] is True
        assert record["commit_distance"] >= 0
        metadata = record["metadata"]
        assert metadata["evolution_event_id"]
        assert metadata["evolution_category"] == record["evolution_type"]
        assert metadata["evolution_events"]
        assert metadata["call_site_count"] >= 1
        assert metadata["compatibility_source"] == (
            "janus.scoring.engine.assess_compatibility"
        )


@requires_git
def test_report_reports_usage_level_and_deduplicated_event_level_counts(
    sample_scan, sample_repository
):
    records = build_records(sample_scan, sample_repository, SCHEMA)
    report = build_report(
        [sample_scan], {"sampleproject": records}, {"protocol": "test"}
    )

    assert report["repositories_scanned"] == 1
    assert report["candidate_events"] == 2
    assert report["usable_events"] == 2
    assert report["independent_events"] == 2
    assert report["historical_usages"] == sum(
        event.call_site_count for event in sample_scan.events
    )
    assert report["usage_level"]["total"] == report["historical_usages"]
    assert (
        report["usage_level"]["compatible"] + report["usage_level"]["incompatible"]
        == report["historical_usages"]
    )
    # Event-level counts deduplicate the usages of the same evolution event.
    assert report["event_level"]["total"] == 2
    assert (
        report["event_level"]["compatible"] + report["event_level"]["incompatible"]
        == 2
    )
    assert report["event_level"]["deduplication_key"] == "metadata.evolution_event_id"
    assert report["event_level"]["mixed_outcome_events"] == 2
    assert report["event_level"]["all_usages_incompatible"] == 0
    assert report["event_level"]["all_usages_compatible"] == 0
    assert report["event_level"]["incompatible"] == 2
    assert set(report["by_evolution_type"]) == {"parameter_removed", "parameter_added"}
    assert report["by_repository"]["sampleproject"]["usages"] == report["historical_usages"]
    assert report["records_validated_against_schema"] == report["historical_usages"]
    assert report["records_failing_schema"] == 0
    assert report["exclusion_reasons"]
    assert report["examples_changed_but_compatible"]
    assert report["examples_changed_and_incompatible"]


@requires_git
def test_event_deduplication_counts_one_event_once_even_with_many_usages(
    sample_scan, sample_repository
):
    records = build_records(sample_scan, sample_repository, SCHEMA)
    report = build_report(
        [sample_scan], {"sampleproject": records}, {"protocol": "test"}
    )
    event_ids = [record["metadata"]["evolution_event_id"] for record in records]

    assert len(event_ids) > report["event_level"]["total"]
    assert len(set(event_ids)) == report["event_level"]["total"]
    grouped = Counter(event_ids)
    for event_id, count in grouped.items():
        matching = [
            record
            for record in records
            if record["metadata"]["evolution_event_id"] == event_id
        ]
        assert count == matching[0]["metadata"]["call_site_count"]


@requires_git
def test_mining_is_deterministic_for_the_same_repository(sample_repository):
    first = mine_repository(
        label="sampleproject", url="", path=sample_repository, revision="HEAD"
    )
    second = mine_repository(
        label="sampleproject", url="", path=sample_repository, revision="HEAD"
    )

    assert [event.event_id for event in first.events] == [
        event.event_id for event in second.events
    ]
    assert [usage.call_site.line for event in first.events for usage in event.usages] == [
        usage.call_site.line for event in second.events for usage in event.usages
    ]


@requires_git
def test_missing_revision_is_reported_instead_of_being_silently_skipped(
    sample_repository,
):
    scan = mine_repository(
        label="sampleproject",
        url="",
        path=sample_repository,
        revision="0" * 40,
    )

    assert scan.events == []
    assert scan.exclusions["revision_unavailable"] == 1


@requires_git
def test_pinned_revision_bounds_history_even_when_head_advances(sample_repository):
    commits = subprocess.run(
        ["git", "-C", str(sample_repository), "rev-list", "--reverse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.splitlines()
    pinned_b = commits[1]
    before = mine_repository("sampleproject", "", sample_repository, pinned_b)
    assert before.resolved_revision == pinned_b
    assert before.commits_examined == 2
    assert all(event.event.commit in set(commits[:2]) for event in before.events)

    _write(sample_repository, "sampleproject/api.py", "def fetch(url):\n    return url\n")
    _commit(sample_repository, "newer than the configured pin")
    after = mine_repository("sampleproject", "", sample_repository, pinned_b)
    assert after.head != pinned_b
    assert after.resolved_revision == pinned_b
    assert [event.event_id for event in after.events] == [event.event_id for event in before.events]
    assert build_records(after, sample_repository, SCHEMA) == build_records(before, sample_repository, SCHEMA)


@requires_git
def test_events_without_historical_call_sites_are_excluded(sample_repository):
    _write(
        sample_repository,
        "sampleproject/lonely.py",
        "def isolated(value, flag=False):\n    return value\n",
    )
    _commit(sample_repository, "add an api without callers")
    _write(
        sample_repository,
        "sampleproject/lonely.py",
        "def isolated(value, flag=False, extra=None):\n    return value\n",
    )
    _commit(sample_repository, "extend the api without callers")

    scan = mine_repository(
        label="sampleproject", url="", path=sample_repository, revision="HEAD"
    )

    assert scan.candidate_events >= 1
    assert scan.exclusions["no_historical_call_site"] >= 1
    assert all(event.event.symbol != "isolated" for event in scan.events)


# --------------------------------------------------------------------------- #
# git wrapper behaviour
# --------------------------------------------------------------------------- #


@requires_git
def test_git_repository_reads_history_file_versions_and_trees(sample_repository):
    repository = GitRepository(path=sample_repository)
    commits = repository.changed_python_versions()
    revisions = [commit[0] for commit in commits]

    assert len(set(revisions)) == 3
    assert all(len(revision) == 40 for revision in revisions)
    assert all(commit[4] != "0" * 40 for commit in commits)
    assert any(commit[3] == "0" * 40 for commit in commits)

    files = repository.python_files(repository.head())
    assert "sampleproject/api.py" in files

    contents = repository.read_blobs(list(files.values()))
    assert all("def fetch" in text for path, text in contents.items() if "api.py" in path)

    # commits are newest first, so the last entry is the root commit
    assert repository.commit_distance(commits[-1][0], repository.head()) == 2
    assert repository.commit_distance(commits[0][0], commits[0][0]) == 0


@requires_git
def test_commit_window_limits_the_examined_commits(sample_repository):
    repository = GitRepository(path=sample_repository)

    limited = repository.changed_python_versions(max_commits=1)

    assert len({commit[0] for commit in limited}) == 1


# --------------------------------------------------------------------------- #
# schema validator
# --------------------------------------------------------------------------- #


def test_validator_accepts_the_controlled_benchmark_cases():
    cases = json.loads(
        (ROOT / "benchmark" / "controlled" / "core_cases.json").read_text(encoding="utf-8")
    )

    assert cases
    for case in cases:
        assert validate_record(case, SCHEMA) == []


def test_validator_rejects_missing_extra_and_mistyped_fields():
    valid = {
        "case_id": "x",
        "repository": "r",
        "historical_commit": "a",
        "target_commit": "b",
        "file": "f.py",
        "symbol": "s",
        "historical_signature": "def s(): ...",
        "target_signature": "def s(a): ...",
        "historical_snippet": "s()",
        "evolution_type": "parameter_added",
        "api_changed": True,
        "ground_truth_compatible": True,
        "ground_truth_reason": "r",
        "source": "mined",
        "commit_distance": 0,
        "metadata": {},
    }

    missing = dict(valid)
    del missing["symbol"]
    assert any("symbol" in error for error in validate_record(missing, SCHEMA))

    extra = dict(valid, unexpected=1)
    assert any("unexpected" in error for error in validate_record(extra, SCHEMA))

    mistyped = dict(valid, commit_distance="1")
    assert any("commit_distance" in error for error in validate_record(mistyped, SCHEMA))

    bad_enum = dict(valid, source="synthetic")
    assert any("source" in error for error in validate_record(bad_enum, SCHEMA))

    negative = dict(valid, commit_distance=-1)
    assert any("commit_distance" in error for error in validate_record(negative, SCHEMA))

    assert validate_record(valid, SCHEMA) == []


# --------------------------------------------------------------------------- #
# committed mining artifacts
# --------------------------------------------------------------------------- #


def _committed_records() -> list[dict]:
    records: list[dict] = []
    for path in sorted(MINED_DIR.glob("*_cases.json")):
        records.extend(json.loads(path.read_text(encoding="utf-8")))
    return records


def test_mined_records_directory_is_not_empty():
    assert _committed_records()


def test_committed_mined_records_validate_against_the_frozen_schema():
    for record in _committed_records():
        assert validate_record(record, SCHEMA) == [], record["case_id"]


def test_committed_mined_records_preserve_full_provenance():
    records = _committed_records()
    assert len({record["case_id"] for record in records}) == len(records)

    for record in records:
        metadata = record["metadata"]
        assert record["repository"]
        assert record["historical_commit"] != record["target_commit"]
        assert len(record["historical_commit"]) == 40
        assert len(record["target_commit"]) == 40
        assert metadata["evolution_event_id"].startswith(f"{record['repository']}:")
        assert metadata["evolution_category"] == record["evolution_type"]
        assert metadata["evolution_category"] in {
            "parameter_added",
            "parameter_removed",
            "parameter_renamed",
            "signature_changed",
        }
        assert metadata["call_site_count"] >= 1
        assert metadata["call_site_path"] and metadata["call_site_line"] >= 1
        assert metadata["decision"] in {"keep", "drop"}
        assert metadata["compatibility_reasons"]
        assert record["ground_truth_compatible"] is (metadata["decision"] == "keep")
        assert record["symbol"] == metadata["callee"]
        assert record["symbol"].rsplit(".", 1)[-1] == metadata["definition_symbol"]


def test_committed_mined_records_recompute_to_the_same_label():
    """Every committed label must be reproducible from its own record fields."""
    from janus.scoring.engine import assess_compatibility

    for record in _committed_records():
        verdict = assess_compatibility(
            record["historical_signature"],
            record["target_signature"],
            record["historical_snippet"],
            record["symbol"],
        )
        assert verdict.compatible == record["ground_truth_compatible"], record["case_id"]
        assert verdict.reasons[0] == record["ground_truth_reason"], record["case_id"]
        assert record["api_changed"] is True


def test_committed_mined_records_are_scorable_by_the_v1_evaluator():
    """Mined records must plug into the frozen V1 evaluation path unchanged."""
    from experiments.core.evaluate import evaluate_case

    for record in _committed_records():
        methods = evaluate_case(record)
        assert methods["JANUS CORE"] == record["ground_truth_compatible"]
        assert methods["STATIC-ONLY"] == record["ground_truth_compatible"]
        assert methods["CHANGE-ONLY"] is False


def test_committed_mined_records_cover_multiple_repositories_and_events():
    records = _committed_records()

    repositories = {record["repository"] for record in records}
    events = {record["metadata"]["evolution_event_id"] for record in records}
    evolution_types = {record["evolution_type"] for record in records}

    assert len(repositories) >= 2
    assert len(events) >= 2
    assert {"parameter_added", "parameter_removed"} <= evolution_types


def test_committed_mining_report_matches_the_committed_records():
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    records = _committed_records()

    assert report["schema"] == "benchmark/schema.json"
    assert report["repositories_scanned"] == len(DEFAULT_REPOSITORIES)
    assert report["historical_usages"] == len(records)
    assert report["records_validated_against_schema"] == len(records)
    assert report["records_failing_schema"] == 0
    assert report["usage_level"]["compatible"] + report["usage_level"]["incompatible"] == len(records)
    assert report["event_level"]["compatible"] + report["event_level"]["incompatible"] == report["event_level"]["total"]
    assert report["event_level"]["total"] == len(
        {record["metadata"]["evolution_event_id"] for record in records}
    )
    assert report["independent_events"] == report["event_level"]["total"]
    assert report["examples_changed_but_compatible"]
    assert report["examples_changed_and_incompatible"]
    assert report["exclusion_reasons"]

    usage_compatible = sum(1 for record in records if record["ground_truth_compatible"])
    assert report["usage_level"]["compatible"] == usage_compatible

    by_repository = report["by_repository"]
    for repository, bucket in by_repository.items():
        assert bucket["usages"] == sum(
            1 for record in records if record["repository"] == repository
        )

    by_type = report["by_evolution_type"]
    for evolution_type, bucket in by_type.items():
        assert bucket["usages"] == sum(
            1 for record in records if record["evolution_type"] == evolution_type
        )

    assert report["change_only_vs_janus_core"]["change_only_false_drops"] == sum(
        1 for record in records if record["api_changed"] and record["ground_truth_compatible"]
    )


def test_committed_report_documents_the_change_only_limitation_honestly():
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))

    # Every mined usage comes from a changed API, so a change-based filter drops
    # all of them. The report must state the counts rather than claim an
    # unverified accuracy advantage.
    disagreements = report["change_only_vs_janus_core"]
    assert disagreements["change_only_false_drops"] > 0
    assert "no accuracy advantage is claimed" in disagreements["note"]


def test_historical_human_audit_is_preserved_but_not_treated_as_new_ground_truth():
    queue = json.loads(AUDIT_QUEUE_PATH.read_text(encoding="utf-8"))
    results = json.loads(AUDIT_RESULTS_PATH.read_text(encoding="utf-8"))
    handoff = json.loads(V3_HANDOFF_PATH.read_text(encoding="utf-8"))
    items = queue["items"]
    event_ids = [item["upstream_provenance"]["evolution_event_id"] for item in items]
    case_ids = [item["upstream_provenance"]["case_id"] for item in items]

    assert len(items) == 100
    assert len(set(event_ids)) == len(items)
    assert len(set(case_ids)) == len(items)
    assert queue["selection"].endswith("JANUS-prediction quotas; one item per evolution event")
    assert results["frozen_evaluation_set"]["case_ids"] == case_ids
    assert handoff["frozen_evaluation_set"]["case_ids"] == case_ids
    assert handoff["retrieval_corpus_pool"]["total_mined_historical_usages"] == 2269
    assert handoff["retrieval_corpus_pool"]["decidable_candidate_usages"] == 2097
    assert handoff["retrieval_corpus_pool"]["non_human_audited_label_type"] == "JANUS V1 STATIC-ONLY pseudo-labels"


def test_historical_human_audit_finalizer_refuses_to_synthesize_human_labels():
    from experiments.mining.finalize_human_audit import finalize

    with pytest.raises(RuntimeError, match="HUMAN ANNOTATION REQUIRED"):
        finalize()


def test_repository_pins_cover_every_default_repository():
    assert set(DEFAULT_REPOSITORIES) == set(REPOSITORY_REVISIONS)
    assert all(len(revision) == 40 for revision in REPOSITORY_REVISIONS.values())
    for slug, url in DEFAULT_REPOSITORIES.items():
        assert url.endswith(".git")
        assert slug == slug.lower()
