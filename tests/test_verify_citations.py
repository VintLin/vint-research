"""Unit tests for scripts/verify_citations.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import verify_citations as vc  # noqa: E402


VALID_REPORT = """# Command Menu Latency & Architecture Decision

> **Scope & Assumptions:** Domain=ui-and-product · Depth=Standard · Date=2026-12-18

## Recommendation

Adopt an instant-open command menu (0ms enter transition) backed by a local pre-indexed trie rather than a remote search round-trip. Keep list virtualization enabled past 200 items based on [cmdk source](https://github.com/pacocoursey/cmdk) (`read-in-source`).

## Key Findings & Evidence

Keyboard-invoked overlays feel sluggish when delayed by entry animations; [WAI-ARIA Combobox APG](https://www.w3.org/WAI/ARIA/apg/patterns/combobox/) (`documented`) specifies immediate focus transfer to the input, and [cmdk source](https://github.com/pacocoursey/cmdk) (`read-in-source`) renders results synchronously in under 8ms (`measured`).

```text
Example code block: 99% latency 120ms without citations should be ignored.
```

## Skip

- **Spring-animated modal entrance (220ms)** — Looks smooth on marketing pages, but adds friction for a surface opened 50 times per day.

## Couldn't Check

- **Raycast macOS private binary internals** — Closed-source desktop app; relied on public changelog notes (`documented`).

## Sources

- [cmdk repository](https://github.com/pacocoursey/cmdk) — Tier: Primary · Provenance: `read-in-source`
- [WAI-ARIA Combobox Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/combobox/) — Tier: Primary · Provenance: `documented`
"""


class VerifyCitationsTests(unittest.TestCase):
    def test_valid_report_passes_zero_errors_zero_warnings(self) -> None:
        result = vc.audit_markdown(VALID_REPORT)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.stats["unique_urls"], 2)
        self.assertGreaterEqual(result.stats["provenance_tag_mentions"], 3)

    def test_zh_headings_supported(self) -> None:
        zh_report = """# 决策报告

## 推荐方案

采用轻量级本地索引，参考 [官方文档](https://docs.python.org/3/) (`documented`)。

## 放弃

- **方案 B** — 运维成本过高。

## 盲区

- **闭源竞品压测数据** — 无法直接复现。

## 信息源

- [Python 官方文档](https://docs.python.org/3/)
"""
        result = vc.audit_markdown(zh_report)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.warnings, [])

    def test_missing_required_sections_flagged(self) -> None:
        minimal = """# Report

## Findings

See [Docs](https://docs.python.org/3/) (`documented`).
"""
        result = vc.audit_markdown(minimal)
        codes = {issue.code for issue in result.errors}
        self.assertIn("missing_recommendation", codes)
        self.assertIn("missing_skip", codes)
        self.assertIn("missing_couldnt_check", codes)
        self.assertIn("missing_sources", codes)

    def test_allow_no_gaps_relaxes_couldnt_check(self) -> None:
        no_gaps = VALID_REPORT.replace(
            "## Couldn't Check\n\n- **Raycast macOS private binary internals** — Closed-source desktop app; relied on public changelog notes (`documented`).\n\n",
            "",
        )
        strict_res = vc.audit_markdown(no_gaps, allow_no_gaps=False)
        self.assertIn("missing_couldnt_check", {i.code for i in strict_res.errors})

        relaxed_res = vc.audit_markdown(no_gaps, allow_no_gaps=True)
        self.assertTrue(relaxed_res.ok, relaxed_res.errors)

    def test_duplicate_url_in_sources_is_error(self) -> None:
        dup_report = VALID_REPORT + "- [Duplicate cmdk](https://github.com/pacocoursey/cmdk/)\n"
        result = vc.audit_markdown(dup_report)
        self.assertIn("duplicate_source_url", {i.code for i in result.errors})

    def test_placeholder_and_malformed_urls_rejected(self) -> None:
        bad_report = VALID_REPORT.replace(
            "https://github.com/pacocoursey/cmdk",
            "https://example.com/fake-link",
        )
        result = vc.audit_markdown(bad_report)
        self.assertIn("invalid_url", {i.code for i in result.errors})

        template_report = VALID_REPORT.replace(
            "https://github.com/pacocoursey/cmdk",
            "https://github.com/org/...",
        )
        result2 = vc.audit_markdown(template_report)
        self.assertIn("invalid_url", {i.code for i in result2.errors})

    def test_unsourced_quantitative_claim_warns(self) -> None:
        unsourced = VALID_REPORT.replace(
            "## Skip",
            "Benchmarks showed a 42% latency reduction across 15,000 requests in production.\n\n## Skip",
        )
        result = vc.audit_markdown(unsourced)
        self.assertTrue(result.ok)
        self.assertIn("unsourced_claim", {i.code for i in result.warnings})

    def test_check_urls_with_mocked_checker(self) -> None:
        def fake_checker(url: str, timeout: float) -> tuple[bool, str]:
            if "w3.org" in url:
                return False, "HTTP 404"
            return True, "HTTP 200"

        result = vc.audit_markdown(
            VALID_REPORT,
            check_urls=True,
            url_checker=fake_checker,
        )
        self.assertFalse(result.ok)
        dead_errors = [i for i in result.errors if i.code == "dead_url"]
        self.assertEqual(len(dead_errors), 1)
        self.assertIn("HTTP 404", dead_errors[0].message)
        self.assertEqual(result.stats["checked_urls"], 2)
        self.assertEqual(result.stats["failed_urls"], 1)

    def test_doi_check_and_suspicious_academic_title(self) -> None:
        doi_report = (
            VALID_REPORT
            + "- Smith (2025). \"A Comprehensive Review of Widget Engines\".\n"
            + "- [Real Paper](https://doi.org/10.1145/1234567.1234568)\n"
        )

        def fake_url(url: str, timeout: float) -> tuple[bool, str]:
            return True, "HTTP 200"

        def fake_doi(doi: str, timeout: float) -> tuple[bool, str]:
            return False, "DOI HTTP 404"

        result = vc.audit_markdown(
            doi_report,
            check_urls=True,
            url_checker=fake_url,
            doi_checker=fake_doi,
        )
        self.assertIn("invalid_doi", {i.code for i in result.errors})
        self.assertIn("suspicious_citation", {i.code for i in result.warnings})
        self.assertEqual(result.stats["checked_dois"], 1)
        self.assertEqual(result.stats["failed_dois"], 1)

    def test_handoff_valid_and_invalid_cases(self) -> None:
        good_handoff = """# Build Keyboard Palette

We need a fast Cmd+K menu for power users.

## What we decided
- Instant open (0ms enter transition), backed by [WAI-ARIA APG](https://www.w3.org/WAI/ARIA/apg/patterns/combobox/) (`documented`).

## Up to you
- Pick the fuzzy scorer and spacing tokens.
"""
        ok_res = vc.audit_handoff(good_handoff)
        self.assertTrue(ok_res.ok, ok_res.errors)
        self.assertEqual(ok_res.warnings, [])
        self.assertLess(ok_res.stats["word_count"], 500)

        # Too long + missing Up to you + conversational backref
        bad_handoff = (
            "# Handoff\n\nAs discussed, pick option 2.\n\n## What we decided\n"
            + ("word " * 510)
            + "\nSee [Docs](https://docs.python.org/3/).\n"
        )
        bad_res = vc.audit_handoff(bad_handoff)
        err_codes = {i.code for i in bad_res.errors}
        warn_codes = {i.code for i in bad_res.warnings}
        self.assertIn("handoff_too_long", err_codes)
        self.assertIn("missing_up_to_you", err_codes)
        self.assertIn("conversational_backref", warn_codes)

        with tempfile.TemporaryDirectory() as tmpdir:
            hp = Path(tmpdir) / "handoff.md"
            hp.write_text(good_handoff, encoding="utf-8")
            buf = StringIO()
            with redirect_stdout(buf):
                code = vc.main([str(hp), "--handoff", "--strict"])
            self.assertEqual(code, 0)
            self.assertIn("Handoff Audit:", buf.getvalue())

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = Path(tmpdir) / "report.md"
            report_path.write_text(VALID_REPORT, encoding="utf-8")

            buf = StringIO()
            with redirect_stdout(buf):
                code = vc.main([str(report_path), "--json", "--strict"])
            self.assertEqual(code, 0)
            data = json.loads(buf.getvalue())
            self.assertTrue(data["ok"])
            self.assertEqual(data["errors"], [])


if __name__ == "__main__":
    unittest.main()
