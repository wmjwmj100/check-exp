# check-exp

A lightweight, zero-dependency Python tool for diagnosing quality and trustworthiness of controlled experiment results.

## What it does

After you run a controlled experiment and get results as a CSV file, `check-exp` helps you answer:

- **Data quality**: Are there missing values, abnormal jumps, or inconsistent starting points in my data?
- **Signal reliability**: Is the observed effect large enough relative to noise? Will it reproduce with a different random seed?
- **Variance balance**: Does one group have much more variability than the other? Is there an uncontrolled factor?
- **Actionable recommendations**: What should I do next — collect more data, control another variable, or run a different analysis?

## Quick start

```bash
# Run diagnostics on experiment results
python3 check_exp.py results.csv

# Get structured JSON output
python3 check_exp.py results.csv --json
```

## Example output

```
=======================================================
  check-exp -- Experiment Result Diagnostics
=======================================================
  File: results.csv
  Rows: 14  |  Format: wide
  Groups: Control (n=14), Treatment (n=14)

-------------------------------------------------------
  Data Quality
-------------------------------------------------------
  All data quality checks passed. No issues detected.

-------------------------------------------------------
  Divergence Analysis
-------------------------------------------------------
  Effect: 2.389 (19.01%)
  Signal/Noise: 0.65 (low)
  Variance ratio (treat/ctrl): 1.22
  Flags: weak_signal

  Recommendations:
    - Signal-to-noise ratio is low (0.65). Results may not reproduce
      with a different random seed. Consider larger sample size
      or controlling additional variables.

=======================================================
```

## Use as a library

```python
from check_exp import diagnose_csv

report = diagnose_csv("results.csv")
print(report["quality_checks"])
print(report["divergence_analysis"]["flags"])
print(report["divergence_analysis"]["recommendations"])
```

## Features

- **Pure Python standard library** — no NumPy, SciPy, or any external dependencies
- **Wide and long format** — works with both common CSV layouts
- **Timeseries aware** — when a day column is present, runs additional checks (monotonicity, abnormal jumps, start consistency)
- **Structured JSON output** — easy to integrate into automated pipelines
- **Human-readable report** — clear PASS/FAIL and actionable next steps

## Design principles

1. **Zero dependencies** — one file, Python stdlib only, ready to copy into any project
2. **Honest diagnostics** — flags low SNR instead of pretending every significant p-value is meaningful
3. **Actionable output** — tells you what to do next, not just what's wrong

## License

MIT
