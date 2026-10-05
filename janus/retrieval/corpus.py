"""Repository-scale retrieval corpora constructed from mined git history."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from janus.retrieval.chunker import CodeChunk


ROOT_DIR = Path(__file__).resolve().parents[2]
MINED_BENCHMARK_DIR = ROOT_DIR / "benchmark" / "mined"
HANDOFF_PATH = ROOT_DIR / "results" / "mining" / "v3_handoff.json"
AUDIT_PATH = ROOT_DIR / "results" / "mining" / "human_audit_results.json"


@dataclass(frozen=True)
class RepositoryChunk(CodeChunk):
    """A retrievable historical code chunk retaining full repository provenance.

    Retains:
    - repo: repository identifier (e.g. click, urllib3)
    - source_commit: the historical commit where usage occurred
    - file_path: the file path within the repository
    - symbol: target/callee symbol name
    - evolution_event: category of evolution (e.g. parameter_added, parameter_renamed)
    - chunk_text: full textual content for indexing/retrieval
    - provenance: upstream repository and commit range provenance
    """

    repo: str = ""
    file_path: str = ""
    symbol: str = ""
    evolution_event: str = ""
    provenance: str = ""
    target_commit: str = ""
    target_signature: str = ""
    ground_truth_compatible: bool | None = None
    is_human_audited: bool = False
    audit_id: str | None = None
    is_decidable: bool = True
    is_variadic: bool = False


@dataclass
class RepositoryCorpus:
    """Manages repository-scale corpora partitioned by repository and unified."""

    chunks: list[RepositoryChunk] = field(default_factory=list)
    chunks_by_repo: dict[str, list[RepositoryChunk]] = field(default_factory=dict)
    chunks_by_id: dict[str, RepositoryChunk] = field(default_factory=dict)
    human_audit_chunks: list[RepositoryChunk] = field(default_factory=list)
    decidable_chunks: list[RepositoryChunk] = field(default_factory=list)
    variadic_chunks: list[RepositoryChunk] = field(default_factory=list)

    @classmethod
    def load_from_mined(
        cls,
        benchmark_dir: Path | str | None = None,
        handoff_path: Path | str | None = None,
        audit_path: Path | str | None = None,
    ) -> RepositoryCorpus:
        """Construct the repository corpora from mined historical artifacts."""
        bench_dir = Path(benchmark_dir) if benchmark_dir else MINED_BENCHMARK_DIR
        h_path = Path(handoff_path) if handoff_path else HANDOFF_PATH
        a_path = Path(audit_path) if audit_path else AUDIT_PATH

        if not bench_dir.is_dir():
            raise ValueError(f"Mined benchmark directory does not exist: {bench_dir}")
        if not h_path.is_file():
            raise ValueError(f"V3 handoff does not exist: {h_path}")
        if not a_path.is_file():
            raise ValueError(f"Human audit does not exist: {a_path}")

        with open(h_path, encoding="utf-8") as fp:
            handoff_data = json.load(fp)

        audit_map: dict[str, dict[str, Any]] = {}
        if a_path.exists():
            with open(a_path, encoding="utf-8") as fp:
                audit_data = json.load(fp)
            for item in audit_data.get("frozen_evaluation_set", {}).get("items", []):
                case_id = item.get("upstream_provenance", {}).get("case_id")
                if case_id:
                    audit_map[case_id] = item

        cases: list[dict[str, Any]] = []
        case_files = sorted(bench_dir.glob("*_cases.json"))
        if not case_files:
            raise ValueError(f"No mined case files found in: {bench_dir}")
        for file in case_files:
            with open(file, encoding="utf-8") as fp:
                cases.extend(json.load(fp))

        chunks: list[RepositoryChunk] = []
        chunks_by_repo: dict[str, list[RepositoryChunk]] = {}
        chunks_by_id: dict[str, RepositoryChunk] = {}
        human_audit_chunks: list[RepositoryChunk] = []
        decidable_chunks: list[RepositoryChunk] = []
        variadic_chunks: list[RepositoryChunk] = []

        for c in cases:
            if not isinstance(c, dict) or not c.get("case_id"):
                raise ValueError("Mined case is missing a non-empty case_id")
            case_id = str(c["case_id"])
            if case_id in chunks_by_id:
                raise ValueError(f"Duplicate mined case_id: {case_id}")
            repo = str(c.get("repository", ""))
            hist_commit = str(c.get("historical_commit", ""))
            tgt_commit = str(c.get("target_commit", ""))
            file_path = str(c.get("file", ""))
            symbol = str(c.get("symbol", ""))
            hist_sig = str(c.get("historical_signature", ""))
            tgt_sig = str(c.get("target_signature", ""))
            hist_snippet = str(c.get("historical_snippet", ""))
            evo_type = str(c.get("evolution_type", ""))
            meta = c.get("metadata", {}) or {}
            provenance = str(meta.get("provenance", f"{repo}@{hist_commit[:12]}..{tgt_commit[:12]}"))

            reasons = meta.get("compatibility_reasons", []) or []
            gt_reason = str(c.get("ground_truth_reason", ""))
            is_variadic = any("variadic" in r.lower() for r in reasons) or "variadic" in gt_reason.lower()
            is_decidable = not is_variadic

            audit_item = audit_map.get(case_id)
            is_human_audited = audit_item is not None
            audit_id = audit_item.get("audit_id") if audit_item else None
            if is_human_audited and audit_item is not None:
                gt_comp = audit_item.get("human_label") == "compatible"
            else:
                gt_comp = bool(c.get("ground_truth_compatible", True))

            # Chunk text preserves definition and usage snippet
            chunk_text = f"# {file_path} ({symbol})\n{hist_sig}\n{hist_snippet}"

            chunk_meta = {
                "repo": repo,
                "file": file_path,
                "symbol": symbol,
                "evolution_type": evo_type,
                "provenance": provenance,
                "target_commit": tgt_commit,
                "target_signature": tgt_sig,
                "audit_id": audit_id or "",
                "ground_truth_compatible": str(gt_comp),
            }

            chunk = RepositoryChunk(
                chunk_id=case_id,
                text=chunk_text,
                historical_source=hist_sig,
                historical_usage=hist_snippet,
                source_commit=hist_commit,
                is_historical=True,
                metadata=chunk_meta,
                repo=repo,
                file_path=file_path,
                symbol=symbol,
                evolution_event=evo_type,
                provenance=provenance,
                target_commit=tgt_commit,
                target_signature=tgt_sig,
                ground_truth_compatible=gt_comp,
                is_human_audited=is_human_audited,
                audit_id=audit_id,
                is_decidable=is_decidable,
                is_variadic=is_variadic,
            )

            chunks.append(chunk)
            chunks_by_id[case_id] = chunk
            chunks_by_repo.setdefault(repo, []).append(chunk)

            if is_human_audited:
                human_audit_chunks.append(chunk)
            if is_decidable:
                decidable_chunks.append(chunk)
            if is_variadic:
                variadic_chunks.append(chunk)

        expected_pool = handoff_data.get("retrieval_corpus_pool", {})
        expected_total = expected_pool.get("total_mined_historical_usages")
        expected_decidable = expected_pool.get("decidable_candidate_usages")
        expected_variadic = expected_pool.get("unsupported_uncertain_variadic_cases")
        if expected_total != len(chunks) or expected_decidable != len(decidable_chunks) or expected_variadic != len(variadic_chunks):
            raise ValueError("Mined corpus does not match the V3 handoff partition")

        return cls(
            chunks=chunks,
            chunks_by_repo=chunks_by_repo,
            chunks_by_id=chunks_by_id,
            human_audit_chunks=human_audit_chunks,
            decidable_chunks=decidable_chunks,
            variadic_chunks=variadic_chunks,
        )

    def get_repo_chunks(self, repo: str) -> list[RepositoryChunk]:
        """Return all historical chunks for a given repository."""
        return self.chunks_by_repo.get(repo, [])

    def get_chunk(self, case_id: str) -> RepositoryChunk | None:
        """Lookup a chunk by unique case_id."""
        return self.chunks_by_id.get(case_id)

    def summary(self) -> dict[str, Any]:
        """Return a statistical summary of the loaded corpus."""
        return {
            "total_chunks": len(self.chunks),
            "repositories": {repo: len(chs) for repo, chs in self.chunks_by_repo.items()},
            "decidable_chunks": len(self.decidable_chunks),
            "unsupported_variadic_chunks": len(self.variadic_chunks),
            "human_audited_chunks": len(self.human_audit_chunks),
        }
