"""Tests for scripts/check_pr_body_runtime.py (GMA-760, strake --section copy).

Covers the local --section extension ("## Evidence") plus the copied
agent-bootstrap behavior: default section, missing lines, >25% regression,
and HTML comment masking on the heading line. No network.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch


def _repo_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "scripts" / "check_pr_body_runtime.py").is_file():
        return cwd
    return Path(__file__).resolve().parents[2]


ROOT = _repo_root()


def _load_checker():
    if sys.path[:1] != [str(ROOT)]:
        sys.path.insert(0, str(ROOT))
    from scripts import check_pr_body_runtime

    return check_pr_body_runtime


module = _load_checker()

EVIDENCE = "## Evidence"
DEFAULT_SECTION = "## Verification evidence"
BUDGET_FILE = ROOT / "docs" / "policy" / "runtime-budget.json"
TEMPLATE = ROOT / ".github" / "pull_request_template.md"
FIXTURE = ROOT / "scripts" / "tests" / "fixtures" / "pr-body" / "complete.md"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"

EVIDENCE_MISSING_TEST = "Missing `Local test runtime:` line in ## Evidence (GMA-760)"
EVIDENCE_MISSING_BUILD = "Missing `Local build runtime:` line in ## Evidence (GMA-760)"
DEFAULT_MISSING_TEST = "Missing `Local test runtime:` line in ## Verification evidence (GMA-760)"
DEFAULT_MISSING_BUILD = "Missing `Local build runtime:` line in ## Verification evidence (GMA-760)"


def section_body(heading: str, *lines: str) -> str:
    return heading + "\n\n" + "\n".join(lines) + "\n"


def evidence_body(*lines: str) -> str:
    return section_body(EVIDENCE, *lines)


PASS_LINES = (
    "- Local test runtime: 12.4s (baseline 11.6s on main 56c89d7)",
    "- Local build runtime: 45.2s (baseline 44.1s on main 56c89d7)",
)


def run_main(body: str, argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with patch.dict(os.environ, {"PR_BODY": body}), contextlib.redirect_stdout(buf):
        code = module.main(argv)
    return code, buf.getvalue()


class EvidenceSectionTests(unittest.TestCase):
    def test_evidence_section_pass_lines_pass(self) -> None:
        body = evidence_body(*PASS_LINES)
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_heading_match_is_case_insensitive_after_strip(self) -> None:
        body = section_body("  ## evidence  ", *PASS_LINES)
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_missing_lines_report_the_section_name(self) -> None:
        body = evidence_body("unittest exit 0")
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )

    def test_missing_section_reports_both_lines(self) -> None:
        self.assertEqual(
            module.check_body("## Summary\n\ntext\n", repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )
        self.assertEqual(
            module.check_body("", repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )

    def test_default_section_does_not_read_evidence_lines(self) -> None:
        body = evidence_body(*PASS_LINES)
        self.assertEqual(module.check_body(body), [DEFAULT_MISSING_TEST, DEFAULT_MISSING_BUILD])

    def test_lines_after_next_heading_do_not_count(self) -> None:
        body = evidence_body("unittest exit 0") + "\n## Notes\n\n" + "\n".join(PASS_LINES) + "\n"
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )

    def test_html_comment_on_heading_line_hides_runtime_lines(self) -> None:
        body = (
            "## Evidence <!--\n"
            "- Local test runtime: 12.4s (baseline 11.6s on main 56c89d7)\n"
            "- Local build runtime: 45.2s (baseline 44.1s on main 56c89d7)\n"
        )
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )

    def test_closed_comment_on_heading_line_keeps_section_visible(self) -> None:
        body = section_body("## Evidence <!-- note -->", *PASS_LINES)
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_commented_runtime_lines_do_not_count(self) -> None:
        body = evidence_body(
            "<!-- Local test runtime: 12.4s (baseline 11.6s on main 56c89d7) -->",
            "<!--\nLocal build runtime: 45.2s (baseline 44.1s on main 56c89d7)\n-->",
        )
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )

    def test_fenced_runtime_lines_do_not_count(self) -> None:
        body = evidence_body("```", *PASS_LINES, "```")
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [EVIDENCE_MISSING_TEST, EVIDENCE_MISSING_BUILD],
        )


class DefaultSectionTests(unittest.TestCase):
    def test_default_section_pass(self) -> None:
        body = section_body(DEFAULT_SECTION, *PASS_LINES)
        self.assertEqual(module.check_body(body), [])

    def test_default_section_missing_lines_use_default_name(self) -> None:
        body = section_body(DEFAULT_SECTION, "commands ran")
        self.assertEqual(module.check_body(body), [DEFAULT_MISSING_TEST, DEFAULT_MISSING_BUILD])

    def test_default_section_comment_on_heading_line_hides_lines(self) -> None:
        body = "## Verification evidence <!--\n" + "\n".join(PASS_LINES) + "\n"
        self.assertEqual(module.check_body(body), [DEFAULT_MISSING_TEST, DEFAULT_MISSING_BUILD])


class RegressionTests(unittest.TestCase):
    def test_regression_over_25_percent_fails(self) -> None:
        body = evidence_body(
            "- Local test runtime: 15.2s (baseline 11.6s on main 56c89d7)",
            "- Local build runtime: N/A (no build step)",
        )
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            ["Local test runtime regression: 15.2s is 31% over baseline 11.6s (limit 25%)"],
        )

    def test_exactly_25_percent_over_passes(self) -> None:
        body = evidence_body(
            "- Local test runtime: 12.5s (baseline 10s on main 56c89d7)",
            "- Local build runtime: N/A (no build step)",
        )
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_missing_baseline_fails_with_format_message(self) -> None:
        body = evidence_body(
            "- Local test runtime: 12.4s",
            "- Local build runtime: N/A (no build step)",
        )
        findings = module.check_body(body, repo="strake", section=EVIDENCE)
        self.assertEqual(len(findings), 1)
        self.assertIn("must be seconds with a baseline", findings[0])

    def test_na_values_pass_and_skip_regression(self) -> None:
        body = evidence_body(
            "- Local test runtime: N/A (docs-only)",
            "- Local build runtime: N/A (docs-only)",
        )
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_null_budget_means_regression_rule_only(self) -> None:
        body = evidence_body(
            "- Local test runtime: 1000s (baseline 1000s on main 56c89d7)",
            "- Local build runtime: N/A (no build step)",
        )
        policy = json.loads(BUDGET_FILE.read_text(encoding="utf-8"))
        self.assertEqual(module.check_body(body, policy=policy, repo="strake", section=EVIDENCE), [])


class MainCliTests(unittest.TestCase):
    def test_main_evidence_section_returns_0(self) -> None:
        body = evidence_body(*PASS_LINES)
        code, out = run_main(body, ["--repo", "strake", "--section", EVIDENCE])
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)

    def test_main_default_section_returns_0(self) -> None:
        body = section_body(DEFAULT_SECTION, *PASS_LINES)
        code, out = run_main(body, ["--repo", "strake"])
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)

    def test_main_findings_return_1_with_error_lines(self) -> None:
        code, out = run_main(evidence_body("unittest exit 0"), ["--repo", "strake", "--section", EVIDENCE])
        self.assertEqual(code, 1)
        self.assertIn(f"::error title=PR body runtime::{EVIDENCE_MISSING_TEST}", out)
        self.assertIn(f"::error title=PR body runtime::{EVIDENCE_MISSING_BUILD}", out)

    def test_unreadable_budget_file_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no-such-budget.json"
            code, out = run_main(evidence_body(*PASS_LINES), ["--budget-file", str(missing)])
        self.assertEqual(code, 2)
        self.assertIn("::error title=PR body runtime::", out)

    def test_invalid_budget_json_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            code, out = run_main(evidence_body(*PASS_LINES), ["--budget-file", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("::error title=PR body runtime::", out)

    def test_custom_budget_file_is_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            path.write_text(
                json.dumps({"default": {"regression_pct": 25, "test_budget_s": 5}}),
                encoding="utf-8",
            )
            body = evidence_body(
                "- Local test runtime: 10s (baseline 9s on main 56c89d7)",
                "- Local build runtime: N/A (no build step)",
            )
            code, out = run_main(body, ["--budget-file", str(path), "--repo", "strake", "--section", EVIDENCE])
        self.assertEqual(code, 1)
        self.assertIn("is over the strake budget 5s", out)


class BodySourceTests(unittest.TestCase):
    def test_pr_body_env_wins_over_stdin(self) -> None:
        fake_stdin = io.StringIO("stdin body")
        with patch.dict(os.environ, {"PR_BODY": "env body"}), patch.object(module.sys, "stdin", fake_stdin):
            self.assertEqual(module._read_body(), "env body")
            self.assertEqual(fake_stdin.read(), "stdin body")

    def test_empty_pr_body_reads_piped_stdin(self) -> None:
        with patch.dict(os.environ, {"PR_BODY": ""}), patch.object(module.sys, "stdin", io.StringIO("stdin body")):
            self.assertEqual(module._read_body(), "stdin body")

    def test_empty_pr_body_with_tty_stdin_stays_empty(self) -> None:
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        with patch.dict(os.environ, {"PR_BODY": ""}), patch.object(module.sys, "stdin", fake_stdin):
            self.assertEqual(module._read_body(), "")
        fake_stdin.read.assert_not_called()


class ExemptRepoTests(unittest.TestCase):
    def test_main_exempt_repo_returns_0_with_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            path.write_text(json.dumps({"exempt_repos": ["strake"]}), encoding="utf-8")
            code, out = run_main(evidence_body(*PASS_LINES), ["--budget-file", str(path), "--repo", "strake"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "PR body runtime: strake is exempt (runtime-budget.json)\n")


class RepoArtifactTests(unittest.TestCase):
    def test_budget_file_matches_plan(self) -> None:
        policy = json.loads(BUDGET_FILE.read_text(encoding="utf-8"))
        self.assertEqual(
            policy,
            {
                "version": 1,
                "default": {"regression_pct": 25, "test_budget_s": None, "build_budget_s": None},
                "repos": {"strake": {"test_budget_s": None, "build_budget_s": None}},
            },
        )
        self.assertEqual(module.DEFAULT_BUDGET_FILE, BUDGET_FILE)

    def test_complete_fixture_passes_with_evidence_section(self) -> None:
        body = FIXTURE.read_text(encoding="utf-8")
        self.assertEqual(module.check_body(body, repo="strake", section=EVIDENCE), [])

    def test_unfilled_template_fails_both_lines(self) -> None:
        # Placeholder values keep both lines present, so each one fails the format rule.
        body = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("Local test runtime:", body)
        self.assertIn("Local build runtime:", body)
        self.assertEqual(
            module.check_body(body, repo="strake", section=EVIDENCE),
            [module.format_error("Local test runtime"), module.format_error("Local build runtime")],
        )
        code, out = run_main(body, ["--repo", "strake", "--section", EVIDENCE])
        self.assertEqual(code, 1)
        self.assertIn(f"::error title=PR body runtime::{module.format_error('Local test runtime')}", out)
        self.assertIn(f"::error title=PR body runtime::{module.format_error('Local build runtime')}", out)

    def test_workflow_wires_runtime_step_into_pr_body_job(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        check = "- name: Check pull request body"
        runtime = "- name: PR body runtime (GMA-760)"
        self.assertIn(check, text)
        self.assertIn(runtime, text)
        self.assertLess(text.index(check), text.index(runtime))
        block = text[text.index(runtime) : text.index(runtime) + 400]
        self.assertIn("PR_BODY: ${{ github.event.pull_request.body }}", block)
        command = (
            "python3 scripts/check_pr_body_runtime.py --budget-file docs/policy/runtime-budget.json "
            '--repo strake --section "## Evidence"'
        )
        self.assertIn(command, block)


if __name__ == "__main__":
    unittest.main()
