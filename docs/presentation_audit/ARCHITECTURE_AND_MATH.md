# Architecture and Mathematical Formulation

```mermaid
flowchart LR
Q[Developer query q]-->B[BM25 candidate ranking]
B-->G[Git/source target identity]
G-->S[AST call extraction and signature binding]
S-->K[retain/drop/abstain evidence]
K-->C[retrieved context]
```

## Implemented formalization

Let repository state be `R_t`, historical candidate `c=(d_h,u_h)`, target definition `d_t`, and parsed call arguments `a`. `[IMPLEMENTED FORMALIZATION]` V1 returns `C_static(c,R_t)=1` iff no binding violation is appended by `validate_call()`.

For target positional parameters `P`, named non-positional-only parameters `N`, provided positional count `m`, keyword set `K`, and required set `Req`, violations are: `m>|P|` without vararg; a keyword duplicates a position-bound name; a positional-only parameter is named; `k notin N` without `**kwargs`; or `p in Req` is unbound and has no default. Starred call expansions return unsupported. This exactly mirrors `janus/analysis/compatibility.py:19-58`.

`[IMPLEMENTED FORMALIZATION]` BM25 is `r(q,c)=sum_{w in q} IDF(w) tf(w,c)(k1+1)/(tf(w,c)+k1(1-b+b|c|/avgdl))`, `k1=1.2,b=.75` (`retrieval/bm25.py:25-58`). Lineage evidence `L(c,R_t)` is an explicit Git rename or target-source forwarder/re-export edge; composition reports a decision only if identity and target source exist (`structural/composition.py:36-85`).

`[MEASURED METRIC]` compatibility coverage is `resolved/N`; it is not correctness. Recall@K, MRR, and nDCG are only as valid as labels/candidate pools.

`[PROPOSED RESEARCH EXTENSION]` A selective policy could minimize risk subject to coverage: choose `f(c)=abstain` where confidence is below tau; `Risk=errors/resolved`, `Coverage=resolved/N`. JANUS has explicit static unsupported/abstain states, but no learned calibrated selective threshold.

## Complexity

Parsing a definition/call is O(source AST size); binding is O(|P|+|K|). Mining is approximately O(commits × changed Python files + events × 600 scanned files), with Git/blob I/O dominant. BM25 scoring is O(sum candidate token counts) per query. Lineage source parsing is O(target source size) plus bounded import-chain recursion.

## Faithful pseudocode

```text
for historical candidate:
  target <- explicit Git/source lineage identity or abstain
  call <- exactly one matching AST call or unsupported
  signature <- parse target definition or abstain
  if call contains *args/**kwargs: unsupported
  return compatible iff Python-like parameter binding has no violations
```

No implemented call graph, interprocedural semantic analysis, behavior equivalence proof, or runtime sandbox exists.
