#!/usr/bin/env python3
"""check-exp: Lightweight experimental result diagnostics.

Reads CSV output from controlled experiments, runs data quality checks,
classifies divergence patterns, and produces a clear diagnostic report.

Usage:
  python3 check_exp.py results.csv
  python3 check_exp.py results.csv --json

As a library:
  from check_exp import diagnose_csv
  report = diagnose_csv("results.csv")
"""

import csv
import math
import sys
import json


def load_csv(path):
    """Return (headers, rows) where rows is a list of dicts."""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        if not headers:
            print(f"Error: {path} is empty or has no header", file=sys.stderr)
            sys.exit(1)
        rows = []
        for row in reader:
            cleaned = {}
            for k, v in row.items():
                try:
                    cleaned[k] = float(v)
                except (ValueError, TypeError):
                    cleaned[k] = v
            rows.append(cleaned)
        return headers, rows


def detect_format(rows):
    """Detect wide vs long format."""
    if not rows:
        return "unknown"
    headers = list(rows[0].keys())
    if "group" in headers and "value" in headers:
        return "long"
    return "wide"


def extract_groups(rows):
    """Extract per-group value lists regardless of format."""
    if not rows:
        return {}
    headers = list(rows[0].keys())
    fmt = detect_format(rows)

    if fmt == "long":
        groups = {}
        for r in rows:
            g = str(r["group"])
            v = r["value"] if isinstance(r.get("value"), (int, float)) else 0.0
            groups.setdefault(g, []).append(v)
        return groups

    skip_cols = {"day", "Day", "days", "date", "Date", "time", "Time"}
    groups = {}
    for h in headers:
        if h in skip_cols:
            continue
        vals = [r[h] for r in rows if isinstance(r.get(h), (int, float))]
        if vals:
            label = h.replace("_height_cm", "").replace("height_", "").replace("_", " ").strip().title()
            if not label:
                label = h
            groups[label] = vals
    return groups


def extract_timeseries(rows):
    """Extract per-column timeseries if a day column exists."""
    if not rows:
        return {}
    headers = list(rows[0].keys())
    day_col = None
    for candidate in ("day", "Day", "days", "date"):
        if candidate in headers:
            day_col = candidate
            break
    if day_col is None:
        return {}

    series = {}
    for h in headers:
        if h == day_col:
            continue
        pairs = []
        for r in rows:
            if isinstance(r.get(day_col), (int, float)) and isinstance(r.get(h), (int, float)):
                pairs.append((int(r[day_col]), r[h]))
        pairs.sort(key=lambda x: x[0])
        if pairs:
            label = h.replace("_height_cm", "").replace("_", " ").strip().title()
            if not label:
                label = h
            series[label] = pairs
    return series


def column_stats(values):
    """Compute basic statistics for a list of numbers."""
    n = len(values)
    if n == 0:
        return None
    total = sum(values)
    mean = total / n
    variance = sum((x - mean) ** 2 for x in values) / (n - 1) if n > 1 else 0.0
    std = math.sqrt(variance)
    return {
        "count": n, "mean": mean, "std": std,
        "min": min(values), "max": max(values),
        "first": values[0], "last": values[-1],
        "change": values[-1] - values[0],
    }


# ----- Data quality checks -----

def check_missing_values(rows, headers):
    """Check for missing or non-numeric values in numeric columns."""
    issues = []
    for i, row in enumerate(rows):
        for h in headers:
            v = row.get(h)
            if v is None or (isinstance(v, str) and v.strip() == ""):
                issues.append({"row": i, "column": h, "type": "missing"})
    return issues


def check_monotonic_increasing(series_dict):
    """Check if timeseries values are non-decreasing.
    Returns list of drops per series.
    """
    issues = []
    for name, pairs in series_dict.items():
        values = [p[1] for p in pairs]
        for i in range(1, len(values)):
            if values[i] < values[i - 1] - 1e-9:
                issues.append({
                    "series": name, "day": pairs[i][0],
                    "expected_at_least": round(values[i - 1], 4),
                    "got": round(values[i], 4),
                    "drop": round(values[i - 1] - values[i], 4)
                })
    return issues


def check_abnormal_jumps(series_dict, z_threshold=3.0):
    """Detect day-over-day changes exceeding z_threshold * std of changes."""
    issues = []
    for name, pairs in series_dict.items():
        values = [p[1] for p in pairs]
        if len(values) < 3:
            continue
        deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
        if len(deltas) < 2:
            continue
        mean_delta = sum(deltas) / len(deltas)
        var_delta = sum((d - mean_delta) ** 2 for d in deltas) / (len(deltas) - 1)
        std_delta = math.sqrt(var_delta) if var_delta > 0 else 0.001

        for i, d in enumerate(deltas):
            if abs(d - mean_delta) > z_threshold * std_delta:
                severity = "major" if abs(d - mean_delta) > 4 * std_delta else "minor"
                issues.append({
                    "series": name, "day": pairs[i + 1][0],
                    "change": round(d, 4),
                    "expected_range": round(mean_delta - z_threshold * std_delta, 4),
                    "severity": severity
                })
    return issues


def check_start_consistency(series_dict):
    """Check if all groups start from the same initial value."""
    starts = {}
    for name, pairs in series_dict.items():
        if pairs:
            starts[name] = pairs[0][1]
    if len(starts) < 2:
        return []

    issues = []
    ref_name = list(starts.keys())[0]
    ref_val = starts[ref_name]
    for name, val in starts.items():
        if name == ref_name:
            continue
        if abs(val - ref_val) > 1e-6:
            pct = ((val - ref_val) / ref_val * 100) if ref_val != 0 else 0
            issues.append({
                "reference": ref_name, "other": name,
                "ref_value": ref_val, "other_value": val,
                "diff_pct": round(pct, 2)
            })
    return issues


def run_quality_checks(rows, headers, series_dict):
    """Run all data quality checks, return structured results."""
    return {
        "missing_values": check_missing_values(rows, headers),
        "non_monotonic": check_monotonic_increasing(series_dict),
        "abnormal_jumps": check_abnormal_jumps(series_dict),
        "start_consistency": check_start_consistency(series_dict),
    }


# ----- Divergence classification -----

def identify_groups(groups_dict):
    """Identify control vs treatment by name heuristics."""
    names = list(groups_dict.keys())
    if len(names) < 2:
        return names[0] if names else None, None

    ctrl_idx, treat_idx = 0, 1
    for i, n in enumerate(names):
        nl = n.lower()
        if "control" in nl or "ctrl" in nl:
            ctrl_idx = i
        if "treatment" in nl or "treat" in nl or "experiment" in nl:
            treat_idx = i
    return names[ctrl_idx], names[treat_idx]


def classify_divergence(groups_dict):
    """Classify divergence nature between groups.

    Returns dict with diagnostic info: SNR, variance ratio,
    signal quality assessment, warnings, and recommendations.
    """
    result = {"flags": [], "details": {}, "recommendations": []}

    names = list(groups_dict.keys())
    if len(names) < 2:
        result["error"] = "Need at least 2 groups to compare"
        return result

    ctrl_name, treat_name = identify_groups(groups_dict)
    if ctrl_name is None or treat_name is None:
        ctrl_name, treat_name = names[0], names[1]

    ctrl = groups_dict[ctrl_name]
    treat = groups_dict[treat_name]

    ctrl_s = column_stats(ctrl)
    treat_s = column_stats(treat)
    if not ctrl_s or not treat_s:
        return result

    result["details"]["groups"] = {
        "control": {"name": ctrl_name, "count": ctrl_s["count"],
                     "mean": round(ctrl_s["mean"], 4), "std": round(ctrl_s["std"], 4),
                     "last": round(ctrl_s["last"], 4)},
        "treatment": {"name": treat_name, "count": treat_s["count"],
                       "mean": round(treat_s["mean"], 4), "std": round(treat_s["std"], 4),
                       "last": round(treat_s["last"], 4)}
    }

    effect = treat_s["last"] - ctrl_s["last"]
    effect_pct = (effect / ctrl_s["last"] * 100) if ctrl_s["last"] != 0 else 0
    result["details"]["effect_size"] = {
        "absolute": round(effect, 4), "percent": round(effect_pct, 2)
    }

    # Signal-to-noise ratio
    pooled_std = math.sqrt((ctrl_s["std"] ** 2 + treat_s["std"] ** 2) / 2)
    snr = abs(effect) / pooled_std if pooled_std > 1e-9 else 0
    result["details"]["snr"] = round(snr, 2)
    if snr > 3.0:
        result["details"]["signal_quality"] = "high"
    elif snr > 1.5:
        result["details"]["signal_quality"] = "moderate"
    else:
        result["details"]["signal_quality"] = "low"
        result["flags"].append("weak_signal")
        result["recommendations"].append(
            "Signal-to-noise ratio is low (%.2f). Results may not reproduce "
            "with a different random seed. Consider larger sample size "
            "or controlling additional variables." % snr
        )

    # Variance ratio
    vr = treat_s["std"] / ctrl_s["std"] if ctrl_s["std"] > 1e-9 else 99
    result["details"]["variance_ratio"] = round(vr, 2)
    if vr > 2.0:
        result["flags"].append("unequal_variance")
        result["recommendations"].append(
            "Treatment variance is %.2fx control variance. "
            "Uncontrolled factors may be affecting the treatment group." % vr
        )

    # Effect size context
    if abs(effect_pct) < 5:
        result["flags"].append("small_effect")
        result["recommendations"].append(
            "Effect size (%.1f%%) is small. Consider practical significance." % effect_pct
        )

    return result


# ----- Report formatting -----

def quality_summary(qc_result):
    """Human-readable summary of quality check results."""
    total_issues = sum(len(v) for v in qc_result.values())
    if total_issues == 0:
        return "All data quality checks passed. No issues detected."

    lines = []
    if qc_result["missing_values"]:
        lines.append("- %d missing values found" % len(qc_result["missing_values"]))
    if qc_result["non_monotonic"]:
        lines.append("- %d non-monotonic drops" % len(qc_result["non_monotonic"]))
    if qc_result["abnormal_jumps"]:
        major = sum(1 for j in qc_result["abnormal_jumps"] if j["severity"] == "major")
        minor = sum(1 for j in qc_result["abnormal_jumps"] if j["severity"] == "minor")
        lines.append("- %d abnormal jumps (%d major, %d minor)" % (len(qc_result["abnormal_jumps"]), major, minor))
    if qc_result["start_consistency"]:
        lines.append("- %d groups with inconsistent starting values" % len(qc_result["start_consistency"]))
    return chr(10).join(lines)



def diagnose_csv(path):
    """Run full diagnostics on experiment CSV. Returns structured dict."""
    headers, rows = load_csv(path)
    groups = extract_groups(rows)
    series = extract_timeseries(rows)
    quality = run_quality_checks(rows, headers, series)
    divergence = classify_divergence(groups) if len(groups) >= 2 else {}

    return {
        "file": str(path),
        "rows": len(rows),
        "format": detect_format(rows),
        "groups": {name: {"count": len(vals),
                          "mean": round(sum(vals)/len(vals), 4) if vals else 0}
                    for name, vals in groups.items()},
        "quality_checks": quality,
        "divergence_analysis": divergence,
    }


def format_report(report):
    """Format diagnostic report as readable text."""
    lines = []
    lines.append("=" * 55)
    lines.append("  check-exp -- Experiment Result Diagnostics")
    lines.append("=" * 55)
    lines.append("  File: %s" % report["file"])
    lines.append("  Rows: %d  |  Format: %s" % (report["rows"], report["format"]))
    if report["groups"]:
        glist = ["%s (n=%d)" % (k, v["count"]) for k, v in report["groups"].items()]
        lines.append("  Groups: %s" % ", ".join(glist))

    lines.append("")
    lines.append("-" * 55)
    lines.append("  Data Quality")
    lines.append("-" * 55)
    lines.append("  %s" % quality_summary(report["quality_checks"]))

    da = report.get("divergence_analysis", {})
    if da and da.get("details"):
        d = da["details"]
        lines.append("")
        lines.append("-" * 55)
        lines.append("  Divergence Analysis")
        lines.append("-" * 55)
        if "effect_size" in d:
            es = d["effect_size"]
            lines.append("  Effect: %s (%s%%)" % (es["absolute"], es["percent"]))
        if "snr" in d:
            lines.append("  Signal/Noise: %s (%s)" % (d["snr"], d.get("signal_quality", "?")))
        if "variance_ratio" in d:
            lines.append("  Variance ratio (treat/ctrl): %s" % d["variance_ratio"])

        if da.get("flags"):
            lines.append("  Flags: %s" % ", ".join(da["flags"]))
        if da.get("recommendations"):
            lines.append("")
            lines.append("  Recommendations:")
            for r in da["recommendations"]:
                lines.append("    - %s" % r)

    lines.append("")
    lines.append("=" * 55)
    return chr(10).join(lines)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 check_exp.py <results.csv> [--json]", file=sys.stderr)
        sys.exit(1)

    path = sys.argv[1]
    use_json = "--json" in sys.argv

    report = diagnose_csv(path)
    if use_json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))


if __name__ == "__main__":
    main()
