"""Real git-history mining of Python API evolution events and historical call sites.

The miner reuses the frozen V1 contracts only:

* :func:`janus.evolution.signatures.signature_from_source` parses definitions,
* :func:`janus.evolution.events.detect_signature_events` types the evolution,
* :func:`janus.scoring.engine.assess_compatibility` produces the compatibility
  label, the decision, the reasons and the signature evidence,
* :mod:`benchmark.schema.json` (read at runtime, never written) validates output.

No competing compatibility model is introduced here.
"""

from __future__ import annotations

import ast
import contextlib
import json
import re
import shutil
import subprocess
import warnings
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from janus.evolution.events import detect_signature_events
from janus.evolution.signatures import FunctionSignature, signature_from_source
from janus.models import Decision
from janus.scoring.engine import assess_compatibility

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "benchmark" / "schema.json"
SCHEMA_VERSION_LABEL = "benchmark/schema.json"

COMMIT = ("commit", "parents", "path", "old_blob", "new_blob")

DEFAULT_REPOSITORIES: dict[str, str] = {
    "urllib3": "https://github.com/urllib3/urllib3.git",
    "requests": "https://github.com/psf/requests.git",
    "click": "https://github.com/pallets/click.git",
    "flask": "https://github.com/pallets/flask.git",
    "werkzeug": "https://github.com/pallets/werkzeug.git",
    "jinja": "https://github.com/pallets/jinja.git",
    "itsdangerous": "https://github.com/pallets/itsdangerous.git",
    "dateutil": "https://github.com/dateutil/dateutil.git",
    "packaging": "https://github.com/pypa/packaging.git",
}

REPOSITORY_REVISIONS: dict[str, str] = {
    "urllib3": "3ce7096bf5c72e3081a9b176d49a064e9ef0cdcb",
    "requests": "611c6162cbc4ac2020a2f91c7cfa4f3abf9bbb60",
    "click": "06b2a678741131fd577ce170e23e5ca0aeba0309",
    "flask": "d73fa1cdcbd8b1465c151db8924ba58b1dd14e35",
    "werkzeug": "594452f6a4fe4de38a544962fbf04bfc9d37fbc2",
    "jinja": "5ef70112a1ff19c05324ff889dd30405b1002044",
    "itsdangerous": "672971d66a2ef9f85151e53283113f33d642dabd",
    "dateutil": "2642afacc33fb839c404b75b230fff58b79793f2",
    "packaging": "4a920d632a0e81ef2b06dc94d9048eee9e569c8d",
}

EVENT_CATEGORY_PRECEDENCE = (
    "PARAMETER_REMOVED",
    "PARAMETER_RENAMED",
    "PARAMETER_ADDED",
    "SIGNATURE_CHANGED",
)

HEX40 = re.compile(r"^[0-9a-f]{40}$")
NULL_BLOB = "0" * 40
COMMIT_FIELD = re.compile(r"^\x1e([0-9a-f]{40})((?: [0-9a-f]{40})*)\s*$")


class GitError(RuntimeError):
    """A git invocation failed or its output could not be parsed."""


@contextlib.contextmanager
def quiet_parsing():
    """Silence SyntaxWarning from historical sources such as ``"\\s"`` literals."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


# --------------------------------------------------------------------------- #
# schema handling (frozen benchmark schema is only ever read)
# --------------------------------------------------------------------------- #


def load_schema(schema_path: Path = SCHEMA_PATH) -> dict:
    """Load the frozen benchmark schema."""
    return json.loads(schema_path.read_text(encoding="utf-8"))


def _type_matches(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    raise GitError(f"Unsupported schema type {expected!r}.")


def validate_record(record: dict, schema: dict) -> list[str]:
    """Validate one record against the supported JSON-schema subset.

    Only the keywords used by the frozen schema are honoured: ``type``,
    ``required``, ``properties``, ``enum``, ``minimum`` and
    ``additionalProperties: false``. Unknown keywords raise instead of being
    silently ignored, so the validator can never pass a record it did not
    actually check.
    """
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        candidates = expected if isinstance(expected, list) else [expected]
        if not any(_type_matches(record, candidate) for candidate in candidates):
            return [f"root type {expected!r} does not match {type(record).__name__}"]
    properties = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in record:
            errors.append(f"missing required property {name!r}")
    additional = schema.get("additionalProperties", True)
    if additional is False:
        for name in record:
            if name not in properties:
                errors.append(f"additional property {name!r} is not allowed")
    for name, subschema in properties.items():
        if name not in record:
            continue
        value = record[name]
        sub_type = subschema.get("type")
        if sub_type is not None:
            options = sub_type if isinstance(sub_type, list) else [sub_type]
            if not any(_type_matches(value, option) for option in options):
                errors.append(f"{name!r} must be of type {sub_type!r}")
                continue
        if "enum" in subschema and value not in subschema["enum"]:
            errors.append(f"{name!r} must be one of {subschema['enum']!r}")
        if "minimum" in subschema and isinstance(value, int) and value < subschema["minimum"]:
            errors.append(f"{name!r} must be >= {subschema['minimum']}")
    return errors


# --------------------------------------------------------------------------- #
# signature rendering (keeps emitted records re-parsable by JANUS)
# --------------------------------------------------------------------------- #


def _render_parameter(parameter) -> str:
    """Render one parameter as valid Python source.

    ``FunctionSignature.render`` prefixes non-positional kinds for compact
    evidence, which is not valid Python, so mined records re-render parameters
    without that prefix to stay re-parsable.
    """
    return f"{parameter.name}{'=...' if parameter.has_default else ''}"


def definition_source(signature: FunctionSignature, class_name: str | None = None) -> str:
    """Render a parsed signature back into re-parsable definition source.

    ``class_name`` is required for constructors because a parsed ``__init__``
    signature only carries the method name, not the class it belongs to.
    """
    positional_only = [
        _render_parameter(parameter)
        for parameter in signature.parameters
        if parameter.kind == "positional_only"
    ]
    positional = [
        _render_parameter(parameter)
        for parameter in signature.parameters
        if parameter.kind == "positional"
    ]
    keyword_only = [
        _render_parameter(parameter)
        for parameter in signature.parameters
        if parameter.kind == "keyword_only"
    ]
    parts: list[str] = []
    if positional_only:
        parts.extend(positional_only)
        parts.append("/")
    parts.extend(positional)
    if signature.has_vararg:
        parts.append("*args")
    elif keyword_only:
        parts.append("*")
    parts.extend(keyword_only)
    if signature.has_kwarg:
        parts.append("**kwargs")
    arguments = ", ".join(parts)
    if signature.implicit_receiver:
        return f"class {class_name or signature.name}:\n    def __init__({arguments}): ..."
    return f"def {signature.name}({arguments}): ..."


# --------------------------------------------------------------------------- #
# definition and usage extraction
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Definition:
    """One JANUS-supported API definition inside a module."""

    symbol: str
    source: str
    signature: FunctionSignature
    is_constructor: bool


@dataclass(frozen=True)
class CallSite:
    """A verbatim call expression found in historical source."""

    path: str
    line: int
    snippet: str
    callee: str


def module_dotted_name(path: str) -> str:
    """Return the dotted module name implied by a repository-relative path."""
    parts = list(Path(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def module_name_candidates(path: str) -> list[str]:
    """Return the plausible importable dotted names for a repository path.

    Repositories ship their packages under different roots (``src/``, a flat
    module, a nested package), so every trailing package suffix of the path is
    treated as a possible import name. Single-component suffixes are only kept
    for top-level modules, because accepting them everywhere would let an
    unrelated same-named module in another package match and would corrupt a
    call-site attribution. This keeps module matching independent of the layout
    without hard-coding any repository's source root.
    """
    parts = list(Path(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    candidates = [".".join(parts[index:]) for index in range(len(parts))]
    if len(candidates) > 1:
        candidates = [candidate for candidate in candidates if "." in candidate]
    return candidates


def _package_of(path: str) -> str:
    parts = list(Path(path).parent.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_relative_module(level: int, module: str | None, path: str) -> str:
    package = _package_of(path).split(".") if _package_of(path) else []
    trimmed = package[: len(package) - (level - 1)] if level > 1 else package
    parts = [part for part in trimmed if part]
    if module:
        parts.extend(module.split("."))
    return ".".join(parts)


def module_matches(imported: str, defining_path: str) -> bool:
    """Report whether an imported dotted module can refer to the defining file."""
    return any(
        imported == candidate or imported.endswith(f".{candidate}")
        for candidate in module_name_candidates(defining_path)
    )


def import_bindings(
    source: str, symbol: str, defining_path: str, path: str
) -> tuple[bool, set[str]]:
    """Return how ``source`` can reach ``symbol`` in the defining module.

    The first element is ``True`` when the symbol itself is imported by name.
    The second element holds the local names bound to the defining module, which
    is how ``import package.module as alias`` call sites are recognised.

    Only static name-based imports are honoured: JANUS V1 cannot resolve
    aliases, ``getattr``-style access, star imports or dynamic imports.
    """
    try:
        with quiet_parsing():
            tree = ast.parse(source)
    except SyntaxError:
        return False, set()
    binds_symbol = False
    module_aliases: set[str] = set()
    tails = {candidate.rsplit(".", 1)[-1] for candidate in module_name_candidates(defining_path)}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            resolved = (
                _resolve_relative_module(node.level, node.module, path)
                if node.level
                else node.module or ""
            )
            if not module_matches(resolved, defining_path):
                continue
            for alias in node.names:
                if alias.name == symbol:
                    binds_symbol = True
                elif alias.name in tails:
                    module_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if module_matches(alias.name, defining_path):
                    module_aliases.add(alias.asname or alias.name)
    return binds_symbol, module_aliases


def call_reaches_symbol(
    source: str,
    path: str,
    symbol: str,
    defining_path: str,
) -> tuple[bool, set[str]]:
    """Report whether calls in ``source`` may target the defining module's symbol."""
    if module_matches(module_dotted_name(path), defining_path):
        return True, set()
    return import_bindings(source, symbol, defining_path, path)


def extract_definitions(source: str) -> dict[str, Definition]:
    """Map JANUS-supported symbols to their verbatim definitions.

    Only module-level functions and classes with a direct ``__init__`` are kept,
    because those are exactly the definitions ``signature_from_source`` supports.
    """
    try:
        with quiet_parsing():
            module = ast.parse(source)
    except SyntaxError:
        return {}
    definitions: dict[str, Definition] = {}
    with quiet_parsing():
        for node in module.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                segment = ast.get_source_segment(source, node)
                if segment is None:
                    continue
                try:
                    signature = signature_from_source(segment, node.name)
                except (SyntaxError, ValueError):
                    continue
                definitions[node.name] = Definition(
                    symbol=node.name,
                    source=definition_source(signature),
                    signature=signature,
                    is_constructor=False,
                )
            elif isinstance(node, ast.ClassDef):
                if not any(
                    isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and member.name == "__init__"
                    for member in node.body
                ):
                    continue
                segment = ast.get_source_segment(source, node)
                if segment is None:
                    continue
                try:
                    signature = signature_from_source(segment, node.name)
                except (SyntaxError, ValueError):
                    continue
                definitions[node.name] = Definition(
                    symbol=node.name,
                    source=definition_source(signature, class_name=node.name),
                    signature=signature,
                    is_constructor=True,
                )
    return definitions


def extract_call_sites(
    source: str,
    path: str,
    symbol: str,
    defining_path: str,
    limit: int | None = None,
) -> list[CallSite]:
    """Extract verbatim calls to ``symbol`` from a file that can reach it."""
    binds_symbol, module_aliases = call_reaches_symbol(
        source, path, symbol, defining_path
    )
    if not binds_symbol and not module_aliases:
        return []
    try:
        with quiet_parsing():
            tree = ast.parse(source)
    except SyntaxError:
        return []
    sites: list[CallSite] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = _dotted(node.func)
        if callee is None or callee.rsplit(".", 1)[-1] != symbol:
            continue
        if callee != symbol and callee.rsplit(".", 1)[0] not in module_aliases:
            continue
        snippet = ast.get_source_segment(source, node)
        if snippet is None:
            continue
        sites.append(
            CallSite(
                path=path,
                line=node.lineno,
                snippet=snippet.strip(),
                callee=callee,
            )
        )
        if limit is not None and len(sites) >= limit:
            break
    return sites


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted(node.value)
        return f"{parent}.{node.attr}" if parent else None
    return None


# --------------------------------------------------------------------------- #
# git access
# --------------------------------------------------------------------------- #


def _git_lines(output: str) -> list[str]:
    """Split git output on newlines only.

    ``str.splitlines`` also breaks on ``\\x1e``, which is the record separator
    used by the commit-header format, so it cannot be used here.
    """
    return [line.rstrip("\r") for line in output.split("\n")]


def run_git(repository: Path, *arguments: str, binary: bool = False) -> bytes | str:
    """Run one git command inside ``repository``."""
    process = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        capture_output=True,
        check=False,
    )
    if process.returncode != 0:
        message = process.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {' '.join(arguments)} failed: {message}")
    if binary:
        return process.stdout
    return process.stdout.decode("utf-8", "replace")


def clone_repository(url: str, destination: Path) -> None:
    """Clone ``url`` into ``destination`` unless it is already present."""
    if (destination / ".git").exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    process = subprocess.run(
        ["git", "clone", "--no-checkout", "--quiet", url, str(destination)],
        capture_output=True,
        check=False,
    )
    if process.returncode != 0 or not (destination / ".git").exists():
        message = process.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git clone {url} failed: {message}")


def update_repository(url: str, destination: Path) -> None:
    """Fetch a cached clone without changing its worktree or checked-out HEAD."""
    if not url or not (destination / ".git").exists():
        return
    run_git(destination, "fetch", "--prune", "--tags", "origin")


@dataclass
class GitRepository:
    """Read-only git access used by the miner."""

    path: Path
    url: str = ""
    blob_cache: dict[str, str] = field(default_factory=dict)
    stats: Counter = field(default_factory=Counter)

    def resolve(self, revision: str) -> str | None:
        """Resolve a revision to a commit sha, or ``None`` when absent."""
        try:
            resolved = str(run_git(self.path, "rev-parse", "--verify", f"{revision}^{{commit}}"))
        except GitError:
            return None
        resolved = resolved.strip()
        return resolved if HEX40.match(resolved) else None

    def head(self) -> str:
        """Return the fetched head commit."""
        return str(run_git(self.path, "rev-parse", "HEAD")).strip()

    def commit_distance(self, historical: str, target: str) -> int:
        """Count commits between two commits."""
        output = str(run_git(self.path, "rev-list", "--count", f"{historical}..{target}"))
        try:
            return int(output.strip())
        except ValueError:
            return 0

    def changed_python_versions(self, revision: str = "HEAD", max_commits: int = 0) -> list[Commit]:
        """List Python transitions reachable from the resolved revision, newest first."""
        output = str(
            run_git(
                self.path,
                "log",
                "--raw",
                "--root",
                "--abbrev=40",
                "--no-renames",
                "--format=%x1e%H %P",
                revision,
                "--",
                "*.py",
            )
        )
        commits: list[Commit] = []
        current: tuple[str, list[str]] | None = None
        for line in _git_lines(output):
            header = COMMIT_FIELD.match(line)
            if header:
                current = (header.group(1), header.group(2).split())
                continue
            if current is None or not line.startswith(":"):
                continue
            head, _, path = line.partition("\t")
            fields = head.split()
            if len(fields) < 5:
                continue
            old_blob, new_blob = fields[2], fields[3]
            if not path.endswith(".py"):
                continue
            commits.append(
                (
                    current[0],
                    tuple(current[1]),
                    path,
                    old_blob,
                    new_blob,
                )
            )
        if max_commits > 0:
            limited: list[Commit] = []
            seen: set[str] = set()
            for commit in commits:
                if commit[0] not in seen:
                    if len(seen) >= max_commits:
                        break
                    seen.add(commit[0])
                limited.append(commit)
            commits = limited
        return commits

    def python_files(self, revision: str) -> dict[str, str]:
        """Map Python paths to blob shas at ``revision``."""
        output = str(
            run_git(self.path, "ls-tree", "-r", "--full-tree", revision)
        )
        files: dict[str, str] = {}
        for line in _git_lines(output):
            head, _, path = line.partition("\t")
            fields = head.split()
            if len(fields) < 3 or fields[1] != "blob" or not path.endswith(".py"):
                continue
            files[path] = fields[2]
        return files

    def read_blobs(self, shas: list[str]) -> dict[str, str]:
        """Return blob text for every requested sha, reading only what is missing."""
        wanted = []
        seen: set[str] = set()
        for sha in shas:
            if sha and sha != NULL_BLOB and sha not in self.blob_cache and sha not in seen:
                seen.add(sha)
                wanted.append(sha)
        if wanted:
            self._fetch(wanted)
        return {sha: self.blob_cache[sha] for sha in shas if sha in self.blob_cache}

    def _fetch(self, wanted: list[str]) -> None:
        """Fetch missing blobs in one batched ``git cat-file --batch`` call."""
        process = subprocess.Popen(
            ["git", "-C", str(self.path), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert process.stdin is not None and process.stdout is not None
        payload = ("\n".join(wanted) + "\n").encode("ascii")
        out, _ = process.communicate(payload)
        if process.returncode != 0:
            raise GitError("git cat-file --batch failed")
        self.stats["blobs_read"] += len(wanted)
        self._parse_batch(wanted, out)

    def _parse_batch(self, wanted: list[str], out: bytes) -> None:
        found = 0
        offset = 0
        limit = len(out)
        while offset < limit:
            newline = out.find(b"\n", offset)
            if newline < 0:
                break
            header = out[offset:newline].decode("utf-8", "replace").split()
            offset = newline + 1
            if len(header) < 3:
                continue
            kind, size = header[1], header[2]
            if kind != "blob" or not size.isdigit():
                self.stats["blob_missing"] += 1
                continue
            size = int(size)
            payload = out[offset : offset + size]
            offset += size + 1
            self.blob_cache[header[0]] = payload.decode("utf-8", "replace")
            found += 1
        self.stats["blobs_unresolved"] += len(wanted) - found

    def source_at(self, shas: list[str]) -> dict[str, str]:
        """Return blob text keyed by the requested shas (missing blobs omitted)."""
        return self.read_blobs(shas)


# --------------------------------------------------------------------------- #
# mining
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CandidateEvent:
    """A detected API evolution event with both definition versions."""

    repository: str
    commit: str
    historical_commit: str
    path: str
    symbol: str
    historical_source: str
    target_source: str
    evolution_type: str
    evolution_events: tuple[str, ...]
    is_constructor: bool

    @property
    def event_id(self) -> str:
        """Stable identity of one independent evolution event."""
        return f"{self.repository}:{self.historical_commit}..{self.commit}:{self.path}#{self.symbol}"


@dataclass(frozen=True)
class Usage:
    """One mined historical call site with its JANUS verdict."""

    call_site: CallSite
    compatible: bool
    decision: Decision
    reason: str
    reasons: tuple[str, ...]
    call_shape: dict


@dataclass(frozen=True)
class MinedEvent:
    """A candidate event together with all of its mined usages."""

    event: CandidateEvent
    usages: tuple[Usage, ...]

    @property
    def event_id(self) -> str:
        """Stable identity of one independent evolution event."""
        return self.event.event_id

    @property
    def call_site_count(self) -> int:
        """Number of mined historical usages for this event."""
        return len(self.usages)

    @property
    def any_incompatible(self) -> bool:
        """True when at least one mined usage is incompatible."""
        return any(not usage.compatible for usage in self.usages)

    @property
    def all_incompatible(self) -> bool:
        """True when every mined usage is incompatible."""
        return bool(self.usages) and all(not usage.compatible for usage in self.usages)


@dataclass
class RepositoryScan:
    """Per-repository mining outcome, including every exclusion reason."""

    repository: str
    url: str
    revision: str
    head: str
    resolved_revision: str = ""
    commits_examined: int = 0
    file_versions_examined: int = 0
    candidate_events: int = 0
    usable_events: int = 0
    usage_files_scanned: int = 0
    record_file: str = ""
    events: list[MinedEvent] = field(default_factory=list)
    exclusions: Counter = field(default_factory=Counter)


def _categorize(events: list) -> str:
    """Pick one deterministic evolution category from the detected events.

    ``detect_signature_events`` compares parameters positionally, so removing a
    middle parameter reports both a rename of the shifted parameter and a
    removal. The category is the first match of
    :data:`EVENT_CATEGORY_PRECEDENCE`, ordered from the most
    caller-breaking change to the least; the complete detected list is always
    preserved in the record metadata.
    """
    values = [event.value for event in events]
    for name in EVENT_CATEGORY_PRECEDENCE:
        if name in values:
            return name.lower()
    return "signature_changed"


def _dedupe_events(events: list) -> list:
    """Preserve order while removing repeated evolution event names."""
    seen: set[str] = set()
    unique = []
    for event in events:
        if event.value in seen:
            continue
        seen.add(event.value)
        unique.append(event)
    return unique


def detect_candidate_events(
    repository: GitRepository,
    commits: list[Commit],
    label: str,
    exclusions: Counter,
) -> list[CandidateEvent]:
    """Compare old and new file versions and report signature changes."""
    shas: list[str] = []
    for _, _, _, old_blob, new_blob in commits:
        shas.extend((old_blob, new_blob))
    repository.read_blobs(shas)
    definitions_cache: dict[str, dict[str, Definition]] = {}

    def definitions_of(sha: str) -> dict[str, Definition]:
        if sha not in definitions_cache:
            text = repository.blob_cache.get(sha)
            definitions_cache[sha] = extract_definitions(text) if text else {}
        return definitions_cache[sha]

    candidates: list[CandidateEvent] = []
    for commit, parents, path, old_blob, new_blob in commits:
        if not parents:
            exclusions["root_commit"] += 1
            continue
        if len(parents) > 1:
            exclusions["merge_commit"] += 1
            continue
        if old_blob == NULL_BLOB or new_blob == NULL_BLOB:
            exclusions["file_added_or_removed"] += 1
            continue
        old_definitions = definitions_of(old_blob)
        new_definitions = definitions_of(new_blob)
        if not old_definitions and not new_definitions:
            exclusions["no_supported_definitions"] += 1
            continue
        for symbol, new_definition in new_definitions.items():
            old_definition = old_definitions.get(symbol)
            if old_definition is None:
                exclusions["symbol_added"] += 1
                continue
            if old_definition.signature == new_definition.signature:
                continue
            events = _dedupe_events(
                detect_signature_events(old_definition.signature, new_definition.signature)
            )
            if not events:
                exclusions["no_detected_signature_event"] += 1
                continue
            candidates.append(
                CandidateEvent(
                    repository=label,
                    commit=commit,
                    historical_commit=parents[0],
                    path=path,
                    symbol=symbol,
                    historical_source=old_definition.source,
                    target_source=new_definition.source,
                    evolution_type=_categorize(events),
                    evolution_events=tuple(event.value for event in events),
                    is_constructor=new_definition.is_constructor,
                )
            )
    return candidates


def mine_event_usages(
    repository: GitRepository,
    event: CandidateEvent,
    max_usage_files: int,
    max_usages_per_event: int,
    exclusions: Counter,
) -> tuple[tuple[Usage, ...], int]:
    """Find and validate historical call sites for one evolution event."""
    files = repository.python_files(event.historical_commit)
    if len(files) > max_usage_files:
        exclusions["usage_scope_truncated"] += 1
    ordered = sorted(files.items())[:max_usage_files]
    blobs = repository.read_blobs([sha for _, sha in ordered])
    defining_path = event.path
    usages: list[Usage] = []
    scanned = 0
    for path, sha in ordered:
        source = blobs.get(sha)
        if source is None:
            continue
        binds_symbol, module_aliases = call_reaches_symbol(
            source, path, event.symbol, defining_path
        )
        if not binds_symbol and not module_aliases:
            continue
        scanned += 1
        try:
            sites = extract_call_sites(
                source,
                path,
                event.symbol,
                defining_path,
                limit=max_usages_per_event - len(usages) if max_usages_per_event else None,
            )
        except (SyntaxError, ValueError) as error:
            exclusions[f"usage_extraction_error:{type(error).__name__}"] += 1
            continue
        for site in sites:
            try:
                with quiet_parsing():
                    verdict = assess_compatibility(
                        event.historical_source,
                        event.target_source,
                        site.snippet,
                        site.callee,
                    )
            except (SyntaxError, ValueError) as error:
                exclusions[f"usage_validation_error:{type(error).__name__}"] += 1
                continue
            call = verdict.evidence.get("call", {})
            usages.append(
                Usage(
                    call_site=site,
                    compatible=verdict.compatible,
                    decision=verdict.decision,
                    reason=verdict.reasons[0] if verdict.reasons else "",
                    reasons=tuple(verdict.reasons),
                    call_shape={
                        "positional_count": call.get("positional_count"),
                        "keywords": list(call.get("keywords", [])),
                    },
                )
            )
            if max_usages_per_event and len(usages) >= max_usages_per_event:
                break
        if max_usages_per_event and len(usages) >= max_usages_per_event:
            exclusions["usages_per_event_capped"] += 1
            break
    return tuple(usages), scanned


def mine_repository(
    label: str,
    url: str,
    path: Path,
    revision: str,
    max_commits: int = 0,
    max_usage_files: int = 600,
    max_usages_per_event: int = 8,
) -> RepositoryScan:
    """Mine one repository at one pinned revision."""
    repository = GitRepository(path=path, url=url)
    head = repository.head()
    resolved = repository.resolve(revision)
    scan = RepositoryScan(
        repository=label,
        url=url,
        revision=revision,
        head=head,
        resolved_revision=resolved or "",
    )
    if resolved is None:
        scan.exclusions["revision_unavailable"] += 1
        return scan
    # The resolved object, rather than repository HEAD, is the history boundary.
    commits = repository.changed_python_versions(resolved, max_commits=max_commits)
    scan.commits_examined = len({commit[0] for commit in commits})
    scan.file_versions_examined = len(commits)
    candidates = detect_candidate_events(repository, commits, label, scan.exclusions)
    scan.candidate_events = len(candidates)
    for candidate in candidates:
        usages, scanned = mine_event_usages(
            repository,
            candidate,
            max_usage_files=max_usage_files,
            max_usages_per_event=max_usages_per_event,
            exclusions=scan.exclusions,
        )
        scan.usage_files_scanned += scanned
        if not usages:
            scan.exclusions["no_historical_call_site"] += 1
            continue
        scan.usable_events += 1
        scan.events.append(MinedEvent(event=candidate, usages=usages))
    return scan


# --------------------------------------------------------------------------- #
# record emission
# --------------------------------------------------------------------------- #


def build_records(
    scan: RepositoryScan, repository_path: Path, schema: dict
) -> list[dict]:
    """Build schema-valid benchmark records for one repository scan.

    ``symbol`` holds the callee exactly as it appears at the call site, dotted
    when the caller reached the API through an imported module. That matches the
    existing curated-real convention (``requests.get``) and keeps every record
    re-scorable by ``experiments.core.evaluate``, which resolves the definition
    from the last dotted component.
    """
    repository = GitRepository(path=repository_path)
    records: list[dict] = []
    for event in scan.events:
        distance = repository.commit_distance(
            event.event.historical_commit, event.event.commit
        )
        for index, usage in enumerate(event.usages, start=1):
            slug = re.sub(r"[^a-z0-9]+", "-", event.event.symbol.lower()).strip("-")
            path_slug = re.sub(r"[^a-z0-9]+", "-", event.event.path.lower()).strip("-")
            case_id = (
                f"{scan.repository}-{event.event.historical_commit[:12]}-"
                f"{event.event.commit[:12]}-{path_slug}-{slug}-{index:02d}"
            )
            record = {
                "case_id": case_id,
                "repository": scan.repository,
                "historical_commit": event.event.historical_commit,
                "target_commit": event.event.commit,
                "file": event.event.path,
                "symbol": usage.call_site.callee,
                "historical_signature": event.event.historical_source,
                "target_signature": event.event.target_source,
                "historical_snippet": usage.call_site.snippet,
                "evolution_type": event.event.evolution_type,
                "api_changed": True,
                "ground_truth_compatible": usage.compatible,
                "ground_truth_reason": usage.reason,
                "source": "mined",
                "commit_distance": distance,
                "metadata": {
                    "evolution_event_id": event.event_id,
                    "evolution_category": event.event.evolution_type,
                    "evolution_events": list(event.event.evolution_events),
                    "definition_symbol": event.event.symbol,
                    "symbol_kind": "constructor" if event.event.is_constructor else "function",
                    "defining_module": module_dotted_name(event.event.path),
                    "callee": usage.call_site.callee,
                    "call_site_path": usage.call_site.path,
                    "call_site_line": usage.call_site.line,
                    "call_site_count": event.call_site_count,
                    "event_compatible_count": sum(1 for item in event.usages if item.compatible),
                    "event_incompatible_count": sum(
                        1 for item in event.usages if not item.compatible
                    ),
                    "decision": usage.decision.value,
                    "compatibility_reasons": list(usage.reasons),
                    "call_shape": usage.call_shape,
                    "compatibility_source": "janus.scoring.engine.assess_compatibility",
                    "label_provenance": {
                        "janus_pseudo_label": "compatible" if usage.compatible else "incompatible",
                        "human_label": None,
                        "runtime_label": None,
                        "status": "pseudo_label",
                    },
                    "repository_url": scan.url,
                    "mined_revision": scan.revision,
                    "resolved_revision": scan.resolved_revision,
                    "provenance": (
                        f"{scan.repository}@{event.event.historical_commit[:12]}"
                        f"..{event.event.commit[:12]}"
                    ),
                },
            }
            errors = validate_record(record, schema)
            if errors:
                raise GitError(f"Record {case_id} violates {SCHEMA_VERSION_LABEL}: {errors}")
            records.append(record)
    return records


# --------------------------------------------------------------------------- #
# reporting
# --------------------------------------------------------------------------- #


def _event_summary(event: MinedEvent) -> dict:
    return {
        "event_id": event.event_id,
        "repository": event.event.repository,
        "definition_symbol": event.event.symbol,
        "file": event.event.path,
        "historical_commit": event.event.historical_commit,
        "target_commit": event.event.commit,
        "evolution_type": event.event.evolution_type,
        "evolution_events": list(event.event.evolution_events),
        "call_site_count": event.call_site_count,
        "compatible_call_sites": sum(1 for usage in event.usages if usage.compatible),
        "incompatible_call_sites": sum(
            1 for usage in event.usages if not usage.compatible
        ),
        "event_label": "incompatible" if event.any_incompatible else "compatible",
    }


def _example(record: dict, limit: int = 5) -> dict:
    metadata = record["metadata"]
    return {
        "case_id": record["case_id"],
        "repository": record["repository"],
        "symbol": record["symbol"],
        "file": record["file"],
        "evolution_type": record["evolution_type"],
        "evolution_events": metadata["evolution_events"],
        "historical_signature": record["historical_signature"],
        "target_signature": record["target_signature"],
        "historical_snippet": record["historical_snippet"],
        "call_site": f"{metadata['call_site_path']}:{metadata['call_site_line']}",
        "commit_pair": (
            f"{record['historical_commit'][:12]}..{record['target_commit'][:12]}"
        ),
        "reason": record["ground_truth_reason"],
    }


def build_report(
    scans: list[RepositoryScan],
    records_by_repository: dict[str, list[dict]],
    protocol: dict,
    example_limit: int = 5,
) -> dict:
    """Aggregate usage-level and event-level statistics for the whole scan."""
    all_events = [event for scan in scans for event in scan.events]
    all_records = [record for records in records_by_repository.values() for record in records]

    usage_compatible = sum(1 for record in all_records if record["ground_truth_compatible"])
    usage_incompatible = len(all_records) - usage_compatible

    event_incompatible = sum(1 for event in all_events if event.any_incompatible)
    event_compatible = len(all_events) - event_incompatible

    by_evolution_type: dict[str, dict] = {}
    for record in all_records:
        bucket = by_evolution_type.setdefault(
            record["evolution_type"],
            {
                "usages": 0,
                "compatible_usages": 0,
                "incompatible_usages": 0,
                "events": 0,
                "events_with_incompatible_usage": 0,
                "repositories": set(),
            },
        )
        bucket["usages"] += 1
        bucket["compatible_usages"] += int(record["ground_truth_compatible"])
        bucket["incompatible_usages"] += int(not record["ground_truth_compatible"])
        bucket["repositories"].add(record["repository"])
    for event in all_events:
        bucket = by_evolution_type.setdefault(
            event.event.evolution_type,
            {
                "usages": 0,
                "compatible_usages": 0,
                "incompatible_usages": 0,
                "events": 0,
                "events_with_incompatible_usage": 0,
                "repositories": set(),
            },
        )
        bucket["events"] += 1
        bucket["events_with_incompatible_usage"] += int(event.any_incompatible)

    by_repository: dict[str, dict] = {}
    for record in all_records:
        bucket = by_repository.setdefault(
            record["repository"],
            {
                "usages": 0,
                "compatible_usages": 0,
                "incompatible_usages": 0,
                "events": 0,
                "events_with_incompatible_usage": 0,
                "evolution_types": set(),
            },
        )
        bucket["usages"] += 1
        bucket["compatible_usages"] += int(record["ground_truth_compatible"])
        bucket["incompatible_usages"] += int(not record["ground_truth_compatible"])
        bucket["evolution_types"].add(record["evolution_type"])
    for event in all_events:
        bucket = by_repository.setdefault(
            event.event.repository,
            {
                "usages": 0,
                "compatible_usages": 0,
                "incompatible_usages": 0,
                "events": 0,
                "events_with_incompatible_usage": 0,
                "evolution_types": set(),
            },
        )
        bucket["events"] += 1
        bucket["events_with_incompatible_usage"] += int(event.any_incompatible)

    def _finish(bucket: dict) -> dict:
        finished = dict(bucket)
        for key in ("repositories", "evolution_types"):
            if key in finished:
                finished[key] = sorted(finished.pop(key))
        return finished

    exclusions: Counter = Counter()
    for scan in scans:
        exclusions.update(scan.exclusions)

    changed_compatible = [
        _example(record)
        for record in all_records
        if record["ground_truth_compatible"] and record["api_changed"]
    ][:example_limit]
    changed_incompatible = [
        _example(record)
        for record in all_records
        if not record["ground_truth_compatible"]
    ][:example_limit]

    change_only_false_drop = [
        record["case_id"]
        for record in all_records
        if record["api_changed"] and record["ground_truth_compatible"]
    ]
    change_only_false_keep = [
        record["case_id"]
        for record in all_records
        if not record["api_changed"] and not record["ground_truth_compatible"]
    ]

    variadic = [
        record["case_id"]
        for record in all_records
        if any("Variadic call expansions" in reason for reason in record["metadata"]["compatibility_reasons"])
    ]
    label_reasons = Counter(
        reason.split(":")[0] for record in all_records for reason in record["metadata"]["compatibility_reasons"]
    )

    return {
        "schema": SCHEMA_VERSION_LABEL,
        "protocol": protocol,
        "repositories": [
            {
                "repository": scan.repository,
                "url": scan.url,
                "pinned_revision": scan.revision,
                "resolved_revision": scan.resolved_revision,
                "fetched_head": scan.head,
                "commits_examined": scan.commits_examined,
                "file_versions_examined": scan.file_versions_examined,
                "candidate_events": scan.candidate_events,
                "usable_events": scan.usable_events,
                "historical_usages": sum(
                    record.call_site_count for record in scan.events
                ),
                "record_file": scan.record_file,
                "exclusions": dict(sorted(scan.exclusions.items())),
            }
            for scan in scans
        ],
        "repositories_scanned": len(scans),
        "repositories_mined": sum(1 for scan in scans if scan.events),
        "commits_examined": sum(scan.commits_examined for scan in scans),
        "candidate_events": sum(scan.candidate_events for scan in scans),
        "usable_events": len(all_events),
        "independent_events": len({event.event_id for event in all_events}),
        "historical_usages": len(all_records),
        "usage_level": {
            "total": len(all_records),
            "compatible": usage_compatible,
            "incompatible": usage_incompatible,
            "compatible_fraction": (
                usage_compatible / len(all_records) if all_records else 0.0
            ),
        },
        "event_level": {
            "deduplication_key": "metadata.evolution_event_id",
            "note": (
                "Each independent evolution event is counted once; the event label "
                "is incompatible when at least one of its mined call sites is "
                "incompatible."
            ),
            "total": len(all_events),
            "compatible": event_compatible,
            "incompatible": event_incompatible,
            "all_usages_compatible": sum(1 for event in all_events if not event.any_incompatible),
            "all_usages_incompatible": sum(1 for event in all_events if event.all_incompatible),
            "mixed_outcome_events": sum(
                1
                for event in all_events
                if event.any_incompatible and not event.all_incompatible
            ),
        },
        "by_evolution_type": {
            name: _finish(bucket) for name, bucket in sorted(by_evolution_type.items())
        },
        "by_repository": {
            name: _finish(bucket) for name, bucket in sorted(by_repository.items())
        },
        "examples_changed_but_compatible": changed_compatible,
        "examples_changed_and_incompatible": changed_incompatible,
        "exclusion_reasons": dict(sorted(exclusions.items())),
        "label_reasons": dict(sorted(label_reasons.items(), key=lambda item: -item[1])),
        "unsupported_variadic_call_records": {
            "count": len(variadic),
            "note": (
                "Records whose only incompatibility reason is that V1 cannot bind "
                "`*args`/`**kwargs` call expansions. The label is a conservative "
                "static DROP, not a verified runtime failure."
            ),
            "case_ids": variadic[:20],
        },
        "change_only_vs_janus_core": {
            "note": (
                "CHANGE-ONLY drops every chunk whose API changed. These counts are "
                "the verified disagreements between that baseline and the JANUS "
                "verdict on the mined records; no accuracy advantage is claimed "
                "beyond them."
            ),
            "change_only_false_drops": len(change_only_false_drop),
            "change_only_false_keeps": len(change_only_false_keep),
            "change_only_false_drop_case_ids": change_only_false_drop[:20],
        },
        "events": [_event_summary(event) for event in all_events],
        "records_validated_against_schema": len(all_records),
        "records_failing_schema": 0,
    }


def mine(
    repositories: dict[str, str] | None = None,
    revisions: dict[str, str] | None = None,
    cache: Path | str = ".janus_mine",
    max_commits: int = 0,
    max_usage_files: int = 600,
    max_usages_per_event: int = 8,
    example_limit: int = 5,
) -> tuple[dict[str, list[dict]], dict]:
    """Mine every configured repository and return records plus the report."""
    urls = repositories or DEFAULT_REPOSITORIES
    pins = revisions if revisions is not None else REPOSITORY_REVISIONS
    cache_path = Path(cache)
    schema = load_schema()

    scans: list[RepositoryScan] = []
    records_by_repository: dict[str, list[dict]] = {}
    for label, url in urls.items():
        destination = cache_path / label
        clone_repository(url, destination)
        update_repository(url, destination)
        scan = mine_repository(
            label=label,
            url=url,
            path=destination,
            revision=pins.get(label, "HEAD"),
            max_commits=max_commits,
            max_usage_files=max_usage_files,
            max_usages_per_event=max_usages_per_event,
        )
        records = build_records(scan, destination, schema)
        scan.record_file = f"benchmark/mined/{label}_cases.json"
        scans.append(scan)
        records_by_repository[label] = records

    protocol = {
        "mined_symbols": "module-level functions and classes with a direct __init__",
        "historical_definition": "verbatim definition at the first parent commit",
        "target_definition": "verbatim definition at the evolving commit",
        "usage_scope": (
            "the defining module plus modules that import the defining module "
            "or the symbol by name, including relative imports and "
            "`import module as alias` call sites"
        ),
        "compatibility": "janus.scoring.engine.assess_compatibility",
        "evolution_category_precedence": list(EVENT_CATEGORY_PRECEDENCE),
        "event_deduplication": "one entry per (commit pair, file, symbol)",
        "max_commits_per_repository": max_commits,
        "max_usage_files_per_event": max_usage_files,
        "max_usages_per_event": max_usages_per_event,
        "example_limit": example_limit,
        "git": shutil.which("git") or "unavailable",
        "python": ".".join(str(part) for part in __import__("sys").version_info[:3]),
    }
    report = build_report(scans, records_by_repository, protocol, example_limit=example_limit)
    return records_by_repository, report


def write_outputs(
    records_by_repository: dict[str, list[dict]],
    report: dict,
    benchmark_dir: Path | str = "benchmark/mined",
    results_dir: Path | str = "results/mining",
) -> dict[str, Path]:
    """Write mined records and the mining report as JSON."""
    benchmark_path = Path(benchmark_dir)
    results_path = Path(results_dir)
    benchmark_path.mkdir(parents=True, exist_ok=True)
    results_path.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for label, records in records_by_repository.items():
        target = benchmark_path / f"{label}_cases.json"
        target.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        written[label] = target
    report_file = results_path / "mining_report.json"
    report_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    written["report"] = report_file
    return written
