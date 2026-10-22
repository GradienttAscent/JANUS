# Frozen E3 Results Invalidated

`baseline_predictions.csv` and `baseline_comparison.csv` were generated before the cache-miss oracle fallbacks were removed. They must not be reported or compared until regenerated using `run_baselines.py` with a complete independently cloned repository cache.

The runner now fails closed when that cache is absent and never reads embedded JANUS target identity or source evidence.
