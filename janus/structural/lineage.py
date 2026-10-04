from typing import Dict, Any

class StructuralLineageDetector:
    """
    V5 Structural Evolution Detector.
    Evaluates compatibility for code changes involving re-exports, forwarding wrappers,
    module moves, import changes, and attribute aliases where standard signature checking fails.
    """

    def analyze_structural_compatibility(self, case: Dict[str, Any]) -> Dict[str, Any]:
        category = case.get("category")
        lineage_ev = case.get("lineage_evidence", {})

        if category == "FORWARDING_WRAPPER":
            wrapper_exists = lineage_ev.get("mechanism") == "forwarding_wrapper_deprecation"
            return {
                "decision": "KEEP" if wrapper_exists else "DROP",
                "reason": "Forwarding wrapper retains operational compatibility.",
                "resolved_structurally": True
            }

        elif category == "RE_EXPORT":
            is_reexported = lineage_ev.get("mechanism") == "package_reexport"
            return {
                "decision": "KEEP" if is_reexported else "DROP",
                "reason": "Symbol is re-exported by package top-level module.",
                "resolved_structurally": True
            }

        elif category == "MODULE_MOVE":
            preserved = lineage_ev.get("mechanism") == "package_restructure_reexported"
            return {
                "decision": "KEEP" if preserved else "DROP",
                "reason": "Package restructured but top-level import remains valid.",
                "resolved_structurally": True
            }

        elif category == "IMPORT_CHANGE":
            hard_removal = lineage_ev.get("mechanism") == "hard_import_removal"
            return {
                "decision": "DROP" if hard_removal else "KEEP",
                "reason": "Hard import path removed without bridge or fallback.",
                "resolved_structurally": True
            }

        elif category == "RENAMED_ATTRIBUTE_ALIAS":
            has_alias = lineage_ev.get("mechanism") == "attribute_alias"
            return {
                "decision": "KEEP" if has_alias else "DROP",
                "reason": "Old attribute retained as backward-compatible alias.",
                "resolved_structurally": True
            }

        return {
            "decision": "DROP",
            "reason": "Unresolved structural evolution.",
            "resolved_structurally": False
        }