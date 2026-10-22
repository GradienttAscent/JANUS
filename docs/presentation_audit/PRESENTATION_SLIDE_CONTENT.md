# JANUS Presentation: 25-Slide Script

Each slide is evidence-first. `VERIFIED` means executable/artifact backed; `LIMITED` means scope-constrained; `PROPOSED` must be visually labelled.

1. **JANUS: Compatibility-Aware Historical Retrieval** [VERIFIED] Thesis: relevance is not valid invocation; Git/source lineage plus static binding. Figure: pipeline. Notes: present as a systems-analysis project. Ref: `FULL_TECHNICAL_AUDIT.md`. Q: semantic guarantee? A: no, syntactic binding only.
2. **Motivation: Relevant Code Can Be Broken** [VERIFIED] API evolves; historical call persists; recency/change alone fails. Diagram: old call -> new signature. Ref: `analysis/compatibility.py`. Q: why static? A: cheap conservative gate.
3. **Literature Boundary** [LIMITED] MemStrata-inspired framing only; no local bibliography/matched comparison; no superiority claim. Figure: conceptual overlap. Ref: `LITERATURE_COMPARISON.md`. Q: novelty? A: implemented lineage+binding combination, novelty unproven.
4. **Research Journey** [VERIFIED] V1 binding; V2 mining; V3 retrieval; V4 partial generation; V5 lineage; audits; controlled ML. Figure: Git timeline. Ref: `RESEARCH_JOURNEY.md`. Q: chronology? A: commit-backed.
5. **System Architecture** [VERIFIED] query -> BM25 -> target identity -> AST binding -> retain/drop/abstain. Mermaid: `ARCHITECTURE_AND_MATH.md`. Q: where model? A: experimental controlled extension.
6. **V1 Call Extraction** [VERIFIED] one matching syntactic call; Name/Attribute only; parse failure/ambiguity unsupported. Figure: AST. Ref: `analysis/calls.py:21-42`. Q: aliases? A: not V1.
7. **Binding Mathematics** [VERIFIED] arity, keywords, defaults, positional-only. Equation: `C_static=1 iff violations=empty`. Ref: `compatibility.py:19-58`. Q: `*args`? A: unsupported.
8. **Git Mining** [VERIFIED/LIMITED] nine pinned repos; changed APIs/usages; caps 600 files/eight usages. Figure: commit diff schema. Ref: `git_miner.py`. Q: labels? A: pseudo-labels, not ground truth.
9. **Mining Scale and Bias** [LIMITED] 15,387 commits, 1,764 events, 2,269 usages; heuristic attribution/caps. Table: `MASTER_RESULTS_MATRIX.md`. Q: prevalence? A: not reportable.
10. **Structural Lineage** [VERIFIED] Git rename + explicit wrapper/alias/re-export; source identity before rebinding. Figure: lineage edge. Ref: `git_lineage.py`. Q: ambiguous rename? A: abstain.
11. **Coverage, Not Accuracy** [VERIFIED/LIMITED] 13 -> 1,260/1,325 resolved; 19 abstain/46 unsupported. Equation: coverage=resolved/N. Ref: composition JSON. Q: correctness? A: unmeasured.
12. **BM25 Retrieval and Gate** [VERIFIED] k1=1.2,b=.75; lexical chunks; static gate. Equation: BM25. Ref: `retrieval/bm25.py`. Q: dense? A: seeded lexical projection.
13. **V3 Evaluation Boundary** [INVALIDATED] exact target candidate pool; invalid audit labels; non-target labels absent. Figure: warning box. Ref: protocol. Q: can cite R@5? A: operational only, not correctness.
14. **Generation Integration** [PARTIAL] prompts/evaluator implemented; model stub/mock pilot; no pass-rate artifact. Diagram: retrieval context -> prompt. Ref: `generation/`. Q: end-to-end? A: not validated.
15. **ML Feature Engineering** [VERIFIED/LIMITED] 16 AST/signature/lineage features; forbidden-label checks; train-only scaling. Table: feature groups. Ref: `ml_extension/features.py`. Q: leakage? A: fields rejected, but synthetic archetype repetition remains.
16. **ML Architecture** [VERIFIED] MLP `d->16->ReLU->Dropout(.1)->1`; two-branch `16/3 -> 24 ->12 ->1`. Equation: sigmoid logit. Ref: `ML_DEEP_DIVE.md`. Q: inputs? A: d varies 16/18/19 by runner.
17. **Optimization** [VERIFIED] BCE, AdamW; controlled two-branch has hinge ranking. Equation: BCE and AdamW. Ref: `controlled_study/run.py`. Q: hardware? A: CPU PyTorch.
18. **Controlled ML Result** [LIMITED] N=72 binary; static=ML F1=1.000; no-structural=.561. Table: confusion matrices. Ref: controlled metrics. Q: gain? A: none.
19. **JANUS-Hard Result** [LIMITED] synthetic N=110; static F1=.500 coverage=.636; MLP/logistic=.918; hybrid=.707. Figure: error mechanisms. Ref: hard metrics. Q: generalization? A: repeated mechanisms, no.
20. **Compatibility Reranking** [LIMITED/NEGATIVE] BM25 harmful 20/30; static 14/30; neural/logistic 0/30 but tie and saturated. Table: K=3. Ref: retrieval metrics. Q: neural benefit? A: not established.
21. **Failure Analysis** [VERIFIED] wrapper public signature can mask callee token; dynamic/incomplete lineage abstain; ML false positives on missing lineage. Figure: wrapper code. Ref: `PRESENTATION_EVIDENCE.md`. Q: fix? A: independent data first.
22. **Developer Tool Workflow** [PROPOSED PRODUCT, VERIFIED BACKEND] IDE -> cache -> BM25 -> lineage/binding -> evidence panel. Figure: service architecture. Ref: `DEVELOPER_TOOL_DEMO.md`. Q: safety? A: preserve abstentions; sandbox execution.
23. **Established Contributions** [VERIFIED] static binding; provenance mining; lineage resolution; reproducibility/audit discipline. Table: claim ledger. Ref: `CLAIM_LEDGER.md`. Q: strongest? A: system implementation plus coverage.
24. **Research Gaps and Roadmap** [PROPOSED] blinded labels; repo/event split; matched baselines; executable two-class behavior; actual IDE study. Figure: evidence ladder. Ref: protocol. Q: next experiment? A: frozen human-adjudicated corpus.
25. **Conclusion** [VERIFIED/LIMITED] JANUS is a conservative compatibility-aware retrieval backend; claims end at evidence boundary. Figure: “retrieve, verify, abstain.” Ref: audit package. Q: one takeaway? A: relevant history must be checked against current API.
