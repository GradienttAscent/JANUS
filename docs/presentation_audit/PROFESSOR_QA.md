# Professor Q&A

1. **What is the core contribution?** Implemented Git/source lineage plus conservative Python call binding, not semantic compatibility.
2. **Why not use V2 labels for ML?** They are JANUS static outputs, creating circular training/evaluation.
3. **Does 1,260/1,325 mean 95% accuracy?** No; it is decision coverage.
4. **Why abstain?** Dynamic calls, missing identity/source, and unsupported constructs cannot be safely bound.
5. **Does runtime validate the classifier?** Only four compatible calls executed; no incompatible class was evaluable.
6. **Why BM25?** Deterministic dependency-free lexical baseline; dense is seeded lexical projection, not an LLM embedder.
7. **Does JANUS beat static-only?** V1 gate is identical to static-only; no claim is justified.
8. **Why did ML score 1.0?** Repeated simple synthetic mechanisms saturated the task; it proves no superiority.
9. **Why does JANUS-Hard favor ML?** Controlled feature archetypes repeat across splits; it is mechanism evidence only.
10. **Why is hybrid worse?** Fixed preservation of static wrapper decisions retained false negatives.
11. **What are feature dimensions?** 16 base; 18 JANUS-Hard; 19 fusion; two-branch has 16+3.
12. **Loss?** BCE; controlled two-branch additionally has .5-weight within-query hinge.
13. **Optimizer?** AdamW, documented per runner.
14. **What is unsupported?** Call-site `*args`/`**kwargs`, ambiguous identity, missing target, many dynamic semantics.
15. **Can it reason about types?** Only narrow literal/annotation checks in structural lineage.
16. **How are moves found?** Git rename evidence at 20% plus source identity checks.
17. **Wrappers?** Only one-expression return-call wrappers are recognized.
18. **Aliases?** Only simple module assignments.
19. **Re-exports?** Explicit import chains; wildcard/cycles abstain.
20. **What makes retrieval evaluation weak?** Exact-target candidate pools and invalid/preliminary labels.
21. **Does it generate code?** Prompt/evaluator plumbing exists; validated generation outcome does not.
22. **Security?** Evaluator subprocess is not an OS sandbox.
23. **External validity?** Not established.
24. **Strongest real artifact?** 1,325-case lineage resolution coverage, not correctness.
25. **Strongest two-class artifact?** Controlled synthetic fixtures only.
26. **Can it support an IDE?** Backend components can; extension/service is proposed.
27. **What is mathematical guarantee?** Deterministic syntactic binding under its parser assumptions, not behavior.
28. **What would make ML credible?** Prediction-blind labels and repository/event-disjoint frozen evaluation.
29. **What about MemStrata?** No direct implementation/comparison.
30. **What should be published?** Conservative systems/analysis report after independent adjudication, not performance claims.
