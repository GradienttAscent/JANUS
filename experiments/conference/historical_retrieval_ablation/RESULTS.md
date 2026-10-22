# Controlled Historical Retrieval Ablation

Synthetic controlled evidence only; not V3, a SOTA comparison, or real-world generalization.

| Method | Correct identity | Compatible retained | Incompatible retained | Abstained |
|---|---:|---:|---:|---:|
| A_RAW | 1/3 | 1/1 | 1/1 | 3/3 |
| B_STATIC | 1/3 | 1/1 | 1/1 | 3/3 |
| C_B2 | 0/3 | 1/1 | 1/1 | 3/3 |
| D_JANUS | 3/3 | 1/1 | 0/1 | 1/3 |

Reproduce: `PYTHONPATH=. py -m experiments.conference.historical_retrieval_ablation`
