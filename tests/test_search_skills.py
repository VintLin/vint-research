"""Unit tests for scripts/search_skills.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from urllib import parse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import search_skills as ss  # noqa: E402


class SearchSkillsTests(unittest.TestCase):
    def test_term_drop_fallback_ranking(self) -> None:
        responses = {
            "next bundle analyzer": [
                {"id": "bundle-exact", "name": "bundle-exact", "source": "vercel-labs/skills", "installs": 1200},
            ],
            "bundle analyzer": [
                {"id": "bundle-exact", "name": "bundle-exact", "source": "vercel-labs/skills", "installs": 1200},
                {"id": "next-perf", "name": "next-perf", "source": "vercel-labs/agent-skills", "installs": 90000},
            ],
            "next analyzer": [
                {"id": "next-perf", "name": "next-perf", "source": "vercel-labs/agent-skills", "installs": 90000},
                {"id": "next-lint", "name": "next-lint", "source": "community/next-tools", "installs": 500},
            ],
            "next bundle": [
                {"id": "webpack-stats", "name": "webpack-stats", "source": "community/webpack", "installs": 3000},
            ],
        }

        def fake_get(url: str, timeout: float) -> dict:
            qs = parse.parse_qs(parse.urlsplit(url).query)
            q = qs["q"][0]
            return {"skills": responses.get(q, [])}

        skills, exact_count = ss.search_ranked_skills("next bundle analyzer", http_get=fake_get)
        self.assertEqual(exact_count, 1)
        self.assertEqual(skills[0]["slug"], "bundle-exact")
        self.assertEqual(skills[0]["match_type"], "exact")
        # next-perf matched 2 fallback subqueries so it ranks first among fallback results
        self.assertEqual(skills[1]["slug"], "next-perf")
        self.assertEqual(skills[1]["match_type"], "fallback")

    def test_partner_audit_and_four_gate_grading(self) -> None:
        skills = [
            {"name": "react-best-practices", "slug": "react-best-practices", "source": "vercel-labs/agent-skills", "installs": 185000},
            {"name": "sketchy-skill", "slug": "sketchy-skill", "source": "unknown/repo", "installs": 40},
        ]

        def fake_audit_get(url: str, timeout: float) -> dict:
            qs = parse.parse_qs(parse.urlsplit(url).query)
            src = qs["source"][0]
            if src == "vercel-labs/agent-skills":
                return {"react-best-practices": {"ath": {"risk": "safe"}, "socket": {"risk": "safe", "alerts": 0}}}
            return {"sketchy-skill": {"snyk": {"risk": "high", "status": "fail", "alerts": 2}}}

        audits = ss.fetch_partner_audits(skills, http_get=fake_audit_get)

        good = ss.evaluate_gates(
            skills[0],
            audit=audits[("vercel-labs/agent-skills", "react-best-practices")],
            gh_info={"stars": 8500, "archived": False},
        )
        self.assertEqual(good["verdict"], "RECOMMEND")
        self.assertEqual(good["gates"]["adoption"], "PASS")
        self.assertEqual(good["gates"]["reputation"], "TRUSTED")
        self.assertEqual(good["gates"]["security_audit"], "CLEAN")

        bad = ss.evaluate_gates(
            skills[1],
            audit=audits[("unknown/repo", "sketchy-skill")],
            gh_info={"stars": 12, "archived": False},
        )
        self.assertEqual(bad["verdict"], "HOLD")
        self.assertTrue(bad["gates"]["security_audit"].startswith("FLAGGED"))

    def test_offline_input_cli_markdown_and_json(self) -> None:
        sample = {
            "skills": [
                {"name": "research", "slug": "research", "source": "mattpocock/skills", "installs": 925000},
                {"name": "deep-research", "slug": "deep-research", "source": "samber/cc-skills", "installs": 5900},
            ]
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            inp = Path(tmpdir) / "skills.json"
            inp.write_text(json.dumps(sample), encoding="utf-8")

            buf = StringIO()
            with redirect_stdout(buf):
                code = ss.main(["--input", str(inp), "--format", "markdown"])
            self.assertEqual(code, 0)
            out = buf.getvalue()
            self.assertIn("mattpocock/skills", out)
            self.assertIn("925K", out)
            self.assertIn("RECOMMEND", out)

            jbuf = StringIO()
            with redirect_stdout(jbuf):
                code2 = ss.main(["--input", str(inp), "--format", "json"])
            self.assertEqual(code2, 0)
            parsed = json.loads(jbuf.getvalue())
            self.assertEqual(len(parsed["skills"]), 2)

    def test_prefixed_id_stripped_for_canonical_url(self) -> None:
        def fake_get(url: str, timeout: float) -> dict:
            return {
                "skills": [
                    {
                        "id": "vercel-labs/agent-skills/vercel-react-best-practices",
                        "name": "vercel-react-best-practices",
                        "source": "vercel-labs/agent-skills",
                        "installs": 1000000,
                    }
                ]
            }

        matches = ss.fetch_search_matches("react", http_get=fake_get)
        self.assertEqual(matches[0]["slug"], "vercel-react-best-practices")
        vetted = ss.evaluate_gates(matches[0])
        self.assertEqual(
            vetted["skills_sh_url"],
            "https://skills.sh/vercel-labs/agent-skills/vercel-react-best-practices",
        )

    def test_invalid_owner_rejected(self) -> None:
        with self.assertRaises(ValueError):
            ss.normalize_owner("../bad owner!")


if __name__ == "__main__":
    unittest.main()
