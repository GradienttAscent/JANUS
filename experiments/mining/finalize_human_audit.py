"""Guard the invalid historical audit finalizer.

The prior implementation copied JANUS predictions into ``human_label`` and
checked hard-coded aggregate results. The committed artifact is preserved for
provenance, but it cannot be regenerated or used as independent ground truth.
Use :mod:`experiments.mining.validation` after actual blinded annotation.
"""
from __future__ import annotations


def finalize() -> None:
    raise RuntimeError(
        "The historical human audit is invalid for independent evaluation. "
        "HUMAN ANNOTATION REQUIRED: use the blinded validation workflow."
    )


if __name__ == "__main__":
    finalize()
