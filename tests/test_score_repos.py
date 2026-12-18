"""Unit tests for scripts/score_repos.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import score_repos as sr  # noqa: E402


FIXED_NOW = datetime(2026, 12, 18, 0, 0, 0, tzinfo=timezone.utc)


class ScoreReposTests(unittest.TestCase):
    def test_composite_score_formula_exact(self) -> None:
        rec = {
            "repo_id": "acme/fast-index",
            "stars": 1000,
            "forks": 120,
            "open_issues": 25,
            "pushed_at": "2026-12-01T00:00:00Z",
            "license": "MIT",
            "has_readme": True,
            "archived": False,
            "relevance_score": 0.9,
        }
        scored = sr.score_record(rec, FIXED_NOW)
        expected = round(
            scored["relevance_score"] * 0.4
            + scored["quality_score"] * 0.35
            + scored["activity_score"] * 0.25,
            4,
        )
        self.assertEqual(scored["composite_score"], expected)
        self.assertGreater(scored["activity_score"], 0.85)
        self.assertGreater(scored["quality_score"], 0.75)

    def test_activity_recency_tiers(self) -> None:
        fresh = sr.score_record(
            {"repo_id": "a/fresh", "stars": 500, "open_issues": 5, "pushed_at": "2026-11-20T00:00:00Z"},
            FIXED_NOW,
        )
        mid = sr.score_record(
            {"repo_id": "a/mid", "stars": 500, "open_issues": 5, "pushed_at": "2026-08-01T00:00:00Z"},
            FIXED_NOW,
        )
        stale = sr.score_record(
            {"repo_id": "a/stale", "stars": 500, "open_issues": 5, "pushed_at": "2024-01-01T00:00:00Z"},
            FIXED_NOW,
        )
        self.assertGreater(fresh["activity_score"], mid["activity_score"])
        self.assertGreater(mid["activity_score"], stale["activity_score"])

    def test_deduplication_and_gh_cli_field_aliases(self) -> None:
        records = [
            {
                "nameWithOwner": "Org/RepoA",
                "stargazersCount": 100,
                "forksCount": 10,
                "openIssuesCount": 2,
                "pushedAt": "2026-12-10T00:00:00Z",
                "licenseInfo": {"spdx_id": "MIT"},
                "isArchived": False,
                "relevance": 0.4,
            },
            {
                "full_name": "org/repoa",
                "stargazers_count": 2500,
                "forks_count": 300,
                "open_issues_count": 10,
                "pushed_at": "2026-12-10T00:00:00Z",
                "license": {"key": "apache-2.0"},
                "has_readme": True,
                "archived": False,
                "relevance_score": 0.95,
            },
        ]
        ranked = sr.rank_repos(records, now=FIXED_NOW)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["stars"], 2500)
        self.assertEqual(ranked[0]["relevance_score"], 0.95)
        self.assertTrue(ranked[0]["has_license"])

    def test_filters_and_top_limit(self) -> None:
        records = [
            {
                "repo_id": "a/top",
                "stars": 5000,
                "forks": 400,
                "pushed_at": "2026-12-10T00:00:00Z",
                "license": "MIT",
                "has_readme": True,
                "relevance_score": 0.9,
            },
            {
                "repo_id": "a/archived",
                "stars": 9000,
                "forks": 900,
                "pushed_at": "2026-12-10T00:00:00Z",
                "license": "MIT",
                "has_readme": True,
                "archived": True,
                "relevance_score": 0.95,
            },
            {
                "repo_id": "a/tiny",
                "stars": 5,
                "forks": 0,
                "pushed_at": "2026-12-10T00:00:00Z",
                "relevance_score": 0.8,
            },
        ]
        ranked = sr.rank_repos(
            records,
            now=FIXED_NOW,
            exclude_archived=True,
            min_stars=50,
            top=5,
        )
        self.assertEqual([r["repo_id"] for r in ranked], ["a/top"])

    def test_load_records_jsonl_and_json_wrapper(self) -> None:
        jsonl = '{"repo_id": "a/one", "stars": 10}\n{"repo_id": "a/two", "stars": 20}\n'
        self.assertEqual(len(sr.load_records(jsonl)), 2)

        wrapper = json.dumps({"items": [{"full_name": "a/three", "stargazers_count": 30}]})
        self.assertEqual(len(sr.load_records(wrapper)), 1)

    def test_multi_file_merge_and_build_gh_query(self) -> None:
        q = sr.build_gh_query("crdt editor", language="rust", min_stars=50, topic="crdt")
        self.assertEqual(q, "crdt editor language:rust stars:>=50 topic:crdt")

        batch1 = [
            {
                "repo_id": "org/alpha",
                "stars": 800,
                "forks": 50,
                "pushed_at": "2026-12-01T00:00:00Z",
                "license": "MIT",
                "has_readme": True,
                "relevance_score": 0.6,
            }
        ]
        batch2 = [
            {
                "repo_id": "ORG/alpha",
                "stars": 850,
                "relevance_score": 0.9,
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            p1 = Path(tmpdir) / "b1.json"
            p2 = Path(tmpdir) / "b2.json"
            p1.write_text(json.dumps(batch1), encoding="utf-8")
            p2.write_text(json.dumps(batch2), encoding="utf-8")

            buf = StringIO()
            with redirect_stdout(buf):
                code = sr.main([str(p1), str(p2), "--now", "2026-12-18T00:00:00Z", "--format", "json"])
            self.assertEqual(code, 0)
            merged = json.loads(buf.getvalue())
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["stars"], 850)
            self.assertEqual(merged[0]["relevance_score"], 0.9)
            self.assertTrue(merged[0]["has_license"])

    def test_cli_markdown_and_jsonl_output(self) -> None:
        sample = [
            {
                "repo_id": "vercel-labs/skills",
                "stars": 2400,
                "forks": 180,
                "open_issues": 12,
                "pushed_at": "2026-12-12T00:00:00Z",
                "license": "MIT",
                "has_readme": True,
                "relevance_score": 0.9,
            },
            {
                "repo_id": "samber/cc-skills",
                "stars": 900,
                "forks": 75,
                "open_issues": 8,
                "pushed_at": "2026-12-05T00:00:00Z",
                "license": "MIT",
                "has_readme": True,
                "relevance_score": 0.85,
            },
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            inp = Path(tmpdir) / "repos.json"
            inp.write_text(json.dumps(sample), encoding="utf-8")

            buf = StringIO()
            with redirect_stdout(buf):
                code = sr.main([str(inp), "--now", "2026-12-18T00:00:00Z", "--format", "markdown"])
            self.assertEqual(code, 0)
            out = buf.getvalue()
            self.assertIn("| Rank | Repo | Composite |", out)
            self.assertIn("vercel-labs/skills", out)

            out_jsonl = Path(tmpdir) / "ranked.jsonl"
            code2 = sr.main(
                [
                    str(inp),
                    "--now",
                    "2026-12-18T00:00:00Z",
                    "--format",
                    "jsonl",
                    "-o",
                    str(out_jsonl),
                ]
            )
            self.assertEqual(code2, 0)
            lines = out_jsonl.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            first = json.loads(lines[0])
            self.assertEqual(first["repo_id"], "vercel-labs/skills")


if __name__ == "__main__":
    unittest.main()
