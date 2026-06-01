"""Tests for check-exp experimental diagnostics."""

import csv
import json
import os
import sys
import tempfile
import unittest

# Add parent dir to path so we can import check_exp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_exp import (
    load_csv, detect_format, extract_groups, extract_timeseries,
    column_stats, check_missing_values, check_monotonic_increasing,
    check_abnormal_jumps, check_start_consistency, run_quality_checks,
    classify_divergence, diagnose_csv, format_report, quality_summary
)


class TestLoadCSV(unittest.TestCase):
    def test_loads_wide_format(self):
        """Load a standard wide-format CSV."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("day,control,treatment\n")
            f.write("0,2.0,2.0\n")
            f.write("1,2.5,3.0\n")
            path = f.name
        try:
            headers, rows = load_csv(path)
            self.assertEqual(headers, ["day", "control", "treatment"])
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["control"], 2.0)
        finally:
            os.unlink(path)

    def test_exits_on_empty_file(self):
        """Exit on truly empty file (no headers)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("")
            path = f.name
        try:
            with self.assertRaises(SystemExit):
                load_csv(path)
        finally:
            os.unlink(path)

    def test_header_only_returns_empty(self):
        """Header-only CSV returns no rows (not an error)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("a,b\n")
            path = f.name
        try:
            headers, rows = load_csv(path)
            self.assertEqual(headers, ["a", "b"])
            self.assertEqual(len(rows), 0)
        finally:
            os.unlink(path)


class TestDetectFormat(unittest.TestCase):
    def test_wide_format(self):
        rows = [{"day": 0, "control": 2.0, "treatment": 2.0}]
        self.assertEqual(detect_format(rows), "wide")

    def test_long_format(self):
        rows = [{"group": "control", "value": 2.0}, {"group": "treatment", "value": 3.0}]
        self.assertEqual(detect_format(rows), "long")


class TestExtractGroups(unittest.TestCase):
    def test_wide_extraction(self):
        rows = [{"day": 0, "control": 2.0, "treatment": 2.0},
                {"day": 1, "control": 2.5, "treatment": 3.0}]
        groups = extract_groups(rows)
        self.assertIn("Control", groups)
        self.assertIn("Treatment", groups)
        self.assertEqual(groups["Control"], [2.0, 2.5])
        self.assertEqual(groups["Treatment"], [2.0, 3.0])

    def test_long_extraction(self):
        rows = [{"group": "ctrl", "value": 2.0}, {"group": "ctrl", "value": 2.5},
                {"group": "treat", "value": 2.0}, {"group": "treat", "value": 3.0}]
        groups = extract_groups(rows)
        self.assertIn("ctrl", groups)
        self.assertIn("treat", groups)
        self.assertEqual(groups["ctrl"], [2.0, 2.5])


class TestColumnStats(unittest.TestCase):
    def test_basic_stats(self):
        vals = [1.0, 2.0, 3.0, 4.0, 5.0]
        stats = column_stats(vals)
        self.assertEqual(stats["count"], 5)
        self.assertEqual(stats["mean"], 3.0)
        self.assertEqual(stats["min"], 1.0)
        self.assertEqual(stats["max"], 5.0)
        self.assertEqual(stats["first"], 1.0)
        self.assertEqual(stats["last"], 5.0)

    def test_empty(self):
        self.assertIsNone(column_stats([]))

    def test_single_value(self):
        stats = column_stats([42.0])
        self.assertEqual(stats["count"], 1)
        self.assertEqual(stats["mean"], 42.0)
        self.assertEqual(stats["std"], 0.0)


class TestQualityChecks(unittest.TestCase):
    def test_missing_values_none(self):
        rows = [{"a": 1.0, "b": 2.0}]
        issues = check_missing_values(rows, ["a", "b"])
        self.assertEqual(len(issues), 0)

    def test_missing_values_found(self):
        rows = [{"a": 1.0, "b": None}, {"a": None, "b": ""}]
        issues = check_missing_values(rows, ["a", "b"])
        self.assertEqual(len(issues), 3)

    def test_monotonic_ok(self):
        series = {"A": [(0, 1.0), (1, 2.0), (2, 3.0)]}
        self.assertEqual(len(check_monotonic_increasing(series)), 0)

    def test_monotonic_drop(self):
        series = {"A": [(0, 3.0), (1, 2.0), (2, 4.0)]}
        issues = check_monotonic_increasing(series)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["day"], 1)

    def test_jumps_none(self):
        series = {"A": [(i, float(i)) for i in range(10)]}
        self.assertEqual(len(check_abnormal_jumps(series)), 0)

    def test_start_consistency_ok(self):
        series = {"A": [(0, 2.0)], "B": [(0, 2.0)]}
        self.assertEqual(len(check_start_consistency(series)), 0)

    def test_start_consistency_diff(self):
        series = {"A": [(0, 2.0)], "B": [(0, 2.5)]}
        issues = check_start_consistency(series)
        self.assertEqual(len(issues), 1)


class TestDivergence(unittest.TestCase):
    def test_single_group(self):
        result = classify_divergence({"A": [1, 2, 3]})
        self.assertIn("error", result)

    def test_divergence_basic(self):
        groups = {"control": [1.0, 1.5, 2.0], "treatment": [2.0, 3.0, 4.0]}
        result = classify_divergence(groups)
        self.assertIn("details", result)
        self.assertIn("effect_size", result["details"])
        self.assertIn("snr", result["details"])
        self.assertIn("variance_ratio", result["details"])


class TestDiagnoseCSV(unittest.TestCase):
    def test_full_diagnosis(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("day,control,treatment\n")
            for i in range(5):
                f.write(f"{i},{2.0+i*0.5},{2.0+i*0.8}\n")
            path = f.name
        try:
            report = diagnose_csv(path)
            self.assertEqual(report["rows"], 5)
            self.assertEqual(report["format"], "wide")
            self.assertIn("quality_checks", report)
            self.assertIn("divergence_analysis", report)
        finally:
            os.unlink(path)


class TestReportFormat(unittest.TestCase):
    def test_format_clean_data(self):
        rows = [{"day": 0, "control": 2.0}, {"day": 1, "control": 3.0}]
        headers = ["day", "control"]
        series = {"Control": [(0, 2.0), (1, 3.0)]}
        qc = run_quality_checks(rows, headers, series)
        summary = quality_summary(qc)
        self.assertIn("All data quality checks passed", summary)


if __name__ == "__main__":
    unittest.main()
