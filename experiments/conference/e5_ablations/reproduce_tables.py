from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from janus.structural.composition import analyze_composition, _filter_cases_by_event_type

class E5TableReproducer:
    """Reproduce and verify all E5 summary tables from frozen inputs."""

    def __init__(self):
        self.results_dir = Path("experiments/conference/e5_ablations")
        self.results_dir.mkdir(parents=True, exist_ok=True)

    def load_frozen_artifacts(self) -> Dict[str, Any]:
        """Load all frozen E0 inputs for table reproduction."""
        artifacts = {
            "real_cases": self._load_json(ROOT / "benchmark/structural/real_cases.json"),
            "lineage_static_composition": self._load_json(ROOT / "results/structural/lineage_static_composition.json"),
            "real_lineage_metrics": self._load_json(ROOT / "results/structural/real_lineage_metrics.json"),
            "runtime_validation": self._load_json(ROOT / "results/structural/runtime_validation_results.json"),
            "annotation_protocol": self._load_markdown(ROOT / "docs/ANNOTATION_PROTOCOL.md"),
            "publication_validation": self._load_markdown(ROOT / "docs/PUBLICATION_VALIDATION_PROTOCOL.md")
        }
        return artifacts

    def reproduce_all_tables(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce every summary table from frozen inputs."""
        print("Reproducing all E5 tables from frozen artifacts...\n")

        tables = {
            "baseline_table": self._reproduce_baseline_table(artifacts),
            "event_type_breakdown": self._reproduce_event_type_breakdown(artifacts),
            "repository_breakdown": self._reproduce_repository_breakdown(artifacts),
            "representative_cases": self._reproduce_representative_cases(artifacts),
            "case_status_summary": self._reproduce_case_status_summary(artifacts),
            "validation_results": self._reproduce_validation_results(artifacts)
        }

        # Save all reproduced tables
        self._save_tables(tables, artifacts)

        return {
            "tables_generated": len(tables),
            "verification_results": self._verify_tables(artifacts, tables),
            "timestamp": "2026-01-16",
            "baseline_commit": "de5c7c5586ae54894bcc88191ee19b84ee00a3f0"
        }

    def _reproduce_baseline_table(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce the main baseline summary table."""
        real_cases = artifacts["real_cases"]["cases"]
        results = analyze_composition(real_cases)
        existing = artifacts["lineage_static_composition"]["overall"]

        table = {
            "title": "E5 Baseline Reproduction Table",
            "date": "2026-01-16",
            "git_branch": "research/e5-ablations",
            "baseline_commit": "de5c7c5586ae54894bcc88191ee19b84ee00a3f0",
            "metrics": {
                "total_cases_N": {
                    "reproduced": results["overall"]["N"],
                    "existing": existing["N"],
                    "match": results["overall"]["N"] == existing["N"],
                    "status": self._get_status(results["overall"]["N"], existing["N"])
                },
                "direct_static_resolved": {
                    "reproduced": results["overall"]["direct_static_resolved"],
                    "existing": existing["direct_static_resolved"],
                    "match": results["overall"]["direct_static_resolved"] == existing["direct_static_resolved"],
                    "status": self._get_status(results["overall"]["direct_static_resolved"], existing["direct_static_resolved"])
                },
                "direct_static_abstained": {
                    "reproduced": results["overall"]["direct_static_abstained"],
                    "existing": existing["direct_static_abstained"],
                    "match": results["overall"]["direct_static_abstained"] == existing["direct_static_abstained"],
                    "status": self._get_status(results["overall"]["direct_static_abstained"], existing["direct_static_abstained"])
                },
                "lineage_mappings": {
                    "reproduced": results["overall"]["lineage_mappings"],
                    "existing": existing["lineage_mappings"],
                    "match": results["overall"]["lineage_mappings"] == existing["lineage_mappings"],
                    "status": self._get_status(results["overall"]["lineage_mappings"], existing["lineage_mappings"])
                },
                "mapped_target_definitions_recovered": {
                    "reproduced": results["overall"]["mapped_target_definitions_recovered"],
                    "existing": existing["mapped_target_definitions_recovered"],
                    "match": results["overall"]["mapped_target_definitions_recovered"] == existing["mapped_target_definitions_recovered"],
                    "status": self._get_status(results["overall"]["mapped_target_definitions_recovered"], existing["mapped_target_definitions_recovered"])
                },
                "mapped_static_resolved_on_direct_abstentions": {
                    "reproduced": results["overall"]["mapped_static_resolved_on_direct_abstentions"],
                    "existing": existing["mapped_static_resolved_on_direct_abstentions"],
                    "match": results["overall"]["mapped_static_resolved_on_direct_abstentions"] == existing["mapped_static_resolved_on_direct_abstentions"],
                    "status": self._get_status(results["overall"]["mapped_static_resolved_on_direct_abstentions"], existing["mapped_static_resolved_on_direct_abstentions"])
                },
                "lineage_static_resolved": {
                    "reproduced": results["overall"]["lineage_static_resolved"],
                    "existing": existing["lineage_static_resolved"],
                    "match": results["overall"]["lineage_static_resolved"] == existing["lineage_static_resolved"],
                    "status": self._get_status(results["overall"]["lineage_static_resolved"], existing["lineage_static_resolved"])
                },
                "lineage_static_compatible": {
                    "reproduced": results["overall"]["lineage_static_compatible"],
                    "existing": existing["lineage_static_compatible"],
                    "match": results["overall"]["lineage_static_compatible"] == existing["lineage_static_compatible"],
                    "status": self._get_status(results["overall"]["lineage_static_compatible"], existing["lineage_static_compatible"])
                },
                "lineage_static_incompatible": {
                    "reproduced": results["overall"]["lineage_static_incompatible"],
                    "existing": existing["lineage_static_incompatible"],
                    "match": results["overall"]["lineage_static_incompatible"] == existing["lineage_static_incompatible"],
                    "status": self._get_status(results["overall"]["lineage_static_incompatible"], existing["lineage_static_incompatible"])
                },
                "lineage_static_abstained": {
                    "reproduced": results["overall"]["lineage_static_abstained"],
                    "existing": existing["lineage_static_abstained"],
                    "match": results["overall"]["lineage_static_abstained"] == existing["lineage_static_abstained"],
                    "status": self._get_status(results["overall"]["lineage_static_abstained"], existing["lineage_static_abstained"])
                },
                "lineage_static_unsupported": {
                    "reproduced": results["overall"]["lineage_static_unsupported"],
                    "existing": existing["lineage_static_unsupported"],
                    "match": results["overall"]["lineage_static_unsupported"] == existing["lineage_static_unsupported"],
                    "status": self._get_status(results["overall"]["lineage_static_unsupported"], existing["lineage_static_unsupported"])
                },
                "direct_resolution_coverage": {
                    "reproduced": results["overall"]["direct_resolution_coverage"],
                    "existing": existing["direct_resolution_coverage"],
                    "match": abs(results["overall"]["direct_resolution_coverage"] - existing["direct_resolution_coverage"]) < 0.0001,
                    "status": self._get_float_status(results["overall"]["direct_resolution_coverage"], existing["direct_resolution_coverage"])
                },
                "lineage_static_resolution_coverage": {
                    "reproduced": results["overall"]["lineage_static_resolution_coverage"],
                    "existing": existing["lineage_static_resolution_coverage"],
                    "match": abs(results["overall"]["lineage_static_resolution_coverage"] - existing["lineage_static_resolution_coverage"]) < 0.0001,
                    "status": self._get_float_status(results["overall"]["lineage_static_resolution_coverage"], existing["lineage_static_resolution_coverage"])
                },
                "absolute_coverage_increase": {
                    "reproduced": results["overall"]["absolute_coverage_increase"],
                    "existing": existing["absolute_coverage_increase"],
                    "match": abs(results["overall"]["absolute_coverage_increase"] - existing["absolute_coverage_increase"]) < 0.0001,
                    "status": self._get_float_status(results["overall"]["absolute_coverage_increase"], existing["absolute_coverage_increase"])
                }
            },
            "reproduction_summary": {
                "direct_static": {
                    "expected": 13,
                    "actual": results["overall"]["direct_static_resolved"],
                    "status": "PASS" if results["overall"]["direct_static_resolved"] == 13 else "FAIL"
                },
                "lineage_static": {
                    "expected": 1260,
                    "actual": results["overall"]["lineage_static_resolved"],
                    "status": "PASS" if results["overall"]["lineage_static_resolved"] == 1260 else "FAIL"
                },
                "coverage_increase": {
                    "expected": 0.9411320754716981,
                    "actual": results["overall"]["absolute_coverage_increase"],
                    "difference": abs(results["overall"]["absolute_coverage_increase"] - 0.9411320754716981),
                    "status": "PASS" if abs(results["overall"]["absolute_coverage_increase"] - 0.9411320754716981) < 0.0001 else "FAIL"
                }
            }
        }

        return table

    def _reproduce_event_type_breakdown(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce event type breakdown table."""
        real_cases = artifacts["real_cases"]["cases"]
        results = analyze_composition(real_cases)

        breakdown = {
            "title": "Event Type Breakdown",
            "date": "2026-01-16",
            "metrics_by_event_type": {}
        }

        for event_type, event_data in results["by_structural_event_type"].items():
            breakdown["metrics_by_event_type"][event_type] = {
                "N": event_data["N"],
                "direct_static_resolved": event_data["direct_static_resolved"],
                "direct_static_abstained": event_data["direct_static_abstained"],
                "lineage_mappings": event_data["lineage_mappings"],
                "mapped_target_definitions_recovered": event_data["mapped_target_definitions_recovered"],
                "mapped_static_resolved_on_direct_abstentions": event_data["mapped_static_resolved_on_direct_abstentions"],
                "lineage_static_resolved": event_data["lineage_static_resolved"],
                "lineage_static_compatible": event_data["lineage_static_compatible"],
                "lineage_static_incompatible": event_data["lineage_static_incompatible"],
                "lineage_static_abstained": event_data["lineage_static_abstained"],
                "lineage_static_unsupported": event_data["lineage_static_unsupported"],
                "direct_resolution_coverage": event_data["direct_resolution_coverage"],
                "lineage_static_resolution_coverage": event_data["lineage_static_resolution_coverage"],
                "absolute_coverage_increase": event_data["absolute_coverage_increase"]
            }

        return breakdown

    def _reproduce_repository_breakdown(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce repository breakdown table."""
        real_cases = artifacts["real_cases"]["cases"]
        results = analyze_composition(real_cases)

        breakdown = {
            "title": "Repository Breakdown",
            "date": "2026-01-16",
            "metrics_by_repository": {}
        }

        for repo, repo_data in results["by_repository"].items():
            breakdown["metrics_by_repository"][repo] = {
                "N": repo_data["N"],
                "direct_static_resolved": repo_data["direct_static_resolved"],
                "direct_static_abstained": repo_data["direct_static_abstained"],
                "lineage_mappings": repo_data["lineage_mappings"],
                "mapped_target_definitions_recovered": repo_data["mapped_target_definitions_recovered"],
                "mapped_static_resolved_on_direct_abstentions": repo_data["mapped_static_resolved_on_direct_abstentions"],
                "lineage_static_resolved": repo_data["lineage_static_resolved"],
                "lineage_static_compatible": repo_data["lineage_static_compatible"],
                "lineage_static_incompatible": repo_data["lineage_static_incompatible"],
                "lineage_static_abstained": repo_data["lineage_static_abstained"],
                "lineage_static_unsupported": repo_data["lineage_static_unsupported"],
                "direct_resolution_coverage": repo_data["direct_resolution_coverage"],
                "lineage_static_resolution_coverage": repo_data["lineage_static_resolution_coverage"],
                "absolute_coverage_increase": repo_data["absolute_coverage_increase"]
            }

        return breakdown

    def _reproduce_representative_cases(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce representative cases table."""
        real_cases = artifacts["real_cases"]["cases"]
        results = analyze_composition(real_cases)

        return {
            "title": "Representative Cases",
            "date": "2026-01-16",
            "representative_cases": results["representative_cases"],
            "total_represented": len(results["representative_cases"])
        }

    def _reproduce_case_status_summary(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce case status summary table."""
        real_cases = artifacts["real_cases"]["cases"]
        results = analyze_composition(real_cases)

        # Extract status counts from composition
        status_counts = {
            "direct_static": {
                "compatible": results["overall"]["direct_static_resolved"],
                "incompatible": 0,  # Need to extract from existing
                "abstain": results["overall"]["direct_static_abstained"]
            },
            "lineage_static": {
                "compatible": results["overall"]["lineage_static_compatible"],
                "incompatible": results["overall"]["lineage_static_incompatible"],
                "abstain": results["overall"]["lineage_static_abstained"],
                "unsupported": results["overall"]["lineage_static_unsupported"]
            }
        }

        return {
            "title": "Case Status Summary",
            "date": "2026-01-16",
            "status_counts": status_counts,
            "eligible_population": results["overall"]["N"],
            "coverage_metrics": {
                "direct_resolution_coverage": results["overall"]["direct_resolution_coverage"],
                "lineage_static_resolution_coverage": results["overall"]["lineage_static_resolution_coverage"],
                "absolute_coverage_increase": results["overall"]["absolute_coverage_increase"]
            }
        }

    def _reproduce_validation_results(self, artifacts: Dict[str, Any]) -> Dict[str, Any]:
        """Reproduce validation results table."""
        return {
            "title": "Validation Results",
            "date": "2026-01-16",
            "real_lineage_metrics": artifacts["real_lineage_metrics"],
            "runtime_validation": artifacts["runtime_validation"],
            "validation_summary": {
                "runtime_confirmed_cases": artifacts["real_lineage_metrics"]["runtime_confirmed_cases"],
                "reference_label_note": artifacts["real_lineage_metrics"]["reference_label_note"],
                "exclusions_summary": self._summarize_exclusions(artifacts["real_lineage_metrics"]["exclusions"])
            }
        }

    def _summarize_exclusions(self, exclusions: Dict[str, Any]) -> Dict[str, Any]:
        """Summarize exclusions by type."""
        summary = {
            "total_exclusions": 0,
            "by_type": {},
            "by_repository": {}
        }

        for repo, repo_exclusions in exclusions.items():
            repo_total = sum(repo_exclusions.values())
            summary["total_exclusions"] += repo_total
            summary["by_repository"][repo] = repo_total

            for exclusion_type, count in repo_exclusions.items():
                if exclusion_type not in summary["by_type"]:
                    summary["by_type"][exclusion_type] = 0
                summary["by_type"][exclusion_type] += count

        return summary

    def _verify_tables(self, artifacts: Dict[str, Any], tables: Dict[str, Any]) -> Dict[str, Any]:
        """Verify reproduced tables against existing baseline."""
        verification = {
            "baseline_reproduction": tables["baseline_table"]["reproduction_summary"]["direct_static"]["status"],
            "lineage_reproduction": tables["baseline_table"]["reproduction_summary"]["lineage_static"]["status"],
            "coverage_reproduction": tables["baseline_table"]["reproduction_summary"]["coverage_increase"]["status"],
            "overall_verification": "PASS" if all([
                tables["baseline_table"]["reproduction_summary"]["direct_static"]["status"] == "PASS",
                tables["baseline_table"]["reproduction_summary"]["lineage_static"]["status"] == "PASS",
                tables["baseline_table"]["reproduction_summary"]["coverage_increase"]["status"] == "PASS"
            ]) else "FAIL",
            "metrics_matched": self._count_matched_metrics(tables["baseline_table"]),
            "total_metrics": self._count_total_metrics(tables["baseline_table"])
        }

        return verification

    def _count_matched_metrics(self, baseline_table: Dict[str, Any]) -> int:
        """Count how many metrics matched between reproduced and existing."""
        count = 0
        for metric_name, metric_data in baseline_table["metrics"].items():
            if metric_data.get("match", False):
                count += 1
        return count

    def _count_total_metrics(self, baseline_table: Dict[str, Any]) -> int:
        """Count total metrics being compared."""
        return len(baseline_table["metrics"])

    def _get_status(self, reproduced: int, existing: int) -> str:
        """Get status for integer comparison."""
        return "MATCH" if reproduced == existing else "MISMATCH"

    def _get_float_status(self, reproduced: float, existing: float) -> str:
        """Get status for float comparison."""
        return "MATCH" if abs(reproduced - existing) < 0.0001 else "MISMATCH"

    def _load_json(self, path: Any) -> Dict[str, Any]:
        """Load JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_markdown(self, path: Any) -> Dict[str, Any]:
        """Load markdown file (basic version)."""
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        return {
            "filename": Path(path).name,
            "content": content[:1000] + "..." if len(content) > 1000 else content,
            "word_count": len(content.split()),
            "line_count": len(content.splitlines())
        }

    def _save_tables(self, tables: Dict[str, Any], artifacts: Dict[str, Any]) -> None:
        """Save reproduced tables to file."""
        tables_path = self.results_dir / "reproduced_tables.json"
        with open(tables_path, "w") as f:
            json.dump({
                "timestamp": "2026-01-16",
                "baseline_date": "2025-08-24",
                "git_branch": "research/e5-ablations",
                "baseline_commit": "de5c7c5586ae54894bcc88191ee19b84ee00a3f0",
                "tables": tables,
                "artifact_sources": {
                    "real_cases": "benchmark/structural/real_cases.json",
                    "lineage_static_composition": "results/structural/lineage_static_composition.json",
                    "real_lineage_metrics": "results/structural/real_lineage_metrics.json",
                    "runtime_validation": "results/structural/runtime_validation_results.json"
                }
            }, f, indent=2)

        print(f"Saved reproduced tables: {tables_path}")

if __name__ == "__main__":
    print("E5 Table Reproduction Tool")
    print("=" * 50)

    reproducer = E5TableReproducer()

    # Load frozen artifacts
    print("Loading frozen E0 inputs...")
    artifacts = reproducer.load_frozen_artifacts()

    print(f"Loaded artifacts:")
    print(f"  - real_cases: {len(artifacts['real_cases']['cases'])} cases")
    print(f"  - lineage_static_composition: [OK]")
    print(f"  - real_lineage_metrics: [OK]")
    print(f"  - runtime_validation: [OK]")

    # Reproduce all tables
    print("\nReproducing all tables from frozen inputs...")
    results = reproducer.reproduce_all_tables(artifacts)

    # Print summary
    print("\n" + "=" * 50)
    print("TABLE REPRODUCTION SUMMARY")
    print("=" * 50)
    print(f"Tables generated: {results['tables_generated']}")
    print(f"Verification results: {results['verification_results']}")
    print(f"Overall status: {results['verification_results']['overall_verification']}")
    print(f"Metrics matched: {results['verification_results']['metrics_matched']}/{results['verification_results']['total_metrics']}")
    print("\nTables saved to: experiments/conference/e5_ablations/reproduced_tables.json")
    print("=" * 50)
